"""Comparison engine. Pure Python, deterministic, no model calls.

Rules (keep in sync with docs/SPEC.md):
- amount per cell = unit_price x RFQ quantity (normalises quantity differences)
- recomputed_total = sum of amounts for items quoted
- blocking flags (exclude from award): MISSING_ITEM, CURRENCY_CONFLICT, MISSING_PRICE
- warnings (shown, still eligible): TOTAL_MISMATCH, LINE_TOTAL_MISMATCH, QUANTITY_MISMATCH,
  MISSING_PAYMENT_TERMS, MISSING_DELIVERY_TERMS, UNMATCHED_LINE
- award: whole lot to the eligible supplier with the lowest recomputed_total
"""
from __future__ import annotations

from app.models import (Cell, ComparisonResult, DraftPO, Flag, POLine, QuoteExtraction, Rfq,
                        Row, SupplierSummary)

TOLERANCE = 1.0  # PKR; differences at or below this are rounding, not errors

BLOCKING = {"MISSING_ITEM", "CURRENCY_CONFLICT", "MISSING_PRICE"}


def _flag(supplier, code, message, item_no=None, field=None) -> Flag:
    return Flag(supplier=supplier, code=code, severity="blocking" if code in BLOCKING else "warning",
                item_no=item_no, field=field, message=message)


def _fmt(n: float) -> str:
    return f"{n:,.0f}"


def compare(rfq: Rfq, quotes: list[QuoteExtraction]) -> ComparisonResult:
    flags: list[Flag] = []
    rows = {it.item_no: Row(item_no=it.item_no, description=it.description, unit=it.unit,
                            quantity=it.quantity, cells={}) for it in rfq.items}
    summaries: list[SupplierSummary] = []

    for q in quotes:
        s = q.supplier_name
        by_item = {}
        for line in q.line_items:
            if line.rfq_item_no is None or line.rfq_item_no not in rows:
                flags.append(_flag(s, "UNMATCHED_LINE", f"Line {line.line_no} '{line.description}' "
                                   "does not match any RFQ item"))
                continue
            by_item[line.rfq_item_no] = line

        if q.currency and q.currency.upper() != rfq.currency.upper():
            flags.append(_flag(s, "CURRENCY_CONFLICT", f"Quoted in {q.currency}, RFQ asks for {rfq.currency}",
                               field="currency"))

        total = 0.0
        quoted = 0
        for item_no, row in rows.items():
            line = by_item.get(item_no)
            if line is None:
                flags.append(_flag(s, "MISSING_ITEM", f"Item {item_no} ({row.description}) not quoted",
                                   item_no=item_no))
                row.cells[s] = Cell(unit_price=None, quoted_qty=None, amount=None)
                continue
            if line.unit_price is None:
                flags.append(_flag(s, "MISSING_PRICE", f"Item {item_no} has no unit price", item_no=item_no))
                row.cells[s] = Cell(unit_price=None, quoted_qty=line.quantity, amount=None)
                continue
            if line.quantity is not None and abs(line.quantity - row.quantity) > 1e-9:
                flags.append(_flag(s, "QUANTITY_MISMATCH", f"Item {item_no}: quoted qty {line.quantity:g}, "
                                   f"RFQ qty {row.quantity:g}; priced at RFQ qty", item_no=item_no))
            if line.line_total is not None and line.quantity is not None:
                expected = line.unit_price * line.quantity
                if abs(expected - line.line_total) > TOLERANCE:
                    flags.append(_flag(s, "LINE_TOTAL_MISMATCH", f"Item {item_no}: {line.quantity:g} x "
                                       f"{_fmt(line.unit_price)} = {_fmt(expected)}, quote says "
                                       f"{_fmt(line.line_total)}", item_no=item_no))
            amount = line.unit_price * row.quantity
            row.cells[s] = Cell(unit_price=line.unit_price, quoted_qty=line.quantity, amount=amount)
            total += amount
            quoted += 1

        if q.stated_total is not None:
            # Compare against what the supplier actually quoted (their qty), not the normalised total.
            own = sum((l.unit_price or 0) * (l.quantity or 0) for l in by_item.values())
            if abs(own - q.stated_total) > TOLERANCE:
                flags.append(_flag(s, "TOTAL_MISMATCH", f"Lines add up to {_fmt(own)}, quote says "
                                   f"{_fmt(q.stated_total)} (difference {_fmt(q.stated_total - own)})",
                                   field="total"))
        if not q.payment_terms:
            flags.append(_flag(s, "MISSING_PAYMENT_TERMS", "No payment terms stated", field="payment_terms"))
        if not q.delivery_terms:
            flags.append(_flag(s, "MISSING_DELIVERY_TERMS", "No delivery terms stated", field="delivery_terms"))

        eligible = not any(f.supplier == s and f.severity == "blocking" for f in flags)
        summaries.append(SupplierSummary(
            supplier=s, recomputed_total=total, stated_total=q.stated_total, items_quoted=quoted,
            eligible=eligible, rank=None, payment_terms=q.payment_terms,
            delivery_terms=q.delivery_terms, validity=q.validity))

    # lowest unit price per item (across all suppliers, for highlighting)
    for row in rows.values():
        prices = [c.unit_price for c in row.cells.values() if c.unit_price is not None]
        if prices:
            low = min(prices)
            for c in row.cells.values():
                c.is_lowest = c.unit_price == low

    # rank eligible suppliers by recomputed total; ties broken by name for determinism
    ranked = sorted((x for x in summaries if x.eligible), key=lambda x: (x.recomputed_total, x.supplier))
    for i, x in enumerate(ranked, start=1):
        x.rank = i

    draft_po = None
    if ranked:
        win = ranked[0]
        lines = [POLine(item_no=r.item_no, description=r.description, unit=r.unit, quantity=r.quantity,
                        unit_price=r.cells[win.supplier].unit_price,
                        amount=r.cells[win.supplier].amount) for r in rows.values()]
        draft_po = DraftPO(rfq_ref=rfq.rfq_ref, buyer=rfq.buyer, supplier=win.supplier,
                           currency=rfq.currency, lines=lines, total=sum(l.amount for l in lines),
                           payment_terms=win.payment_terms, delivery_terms=win.delivery_terms)

    return ComparisonResult(rfq_ref=rfq.rfq_ref, currency=rfq.currency, rows=list(rows.values()),
                            suppliers=summaries, flags=flags, draft_po=draft_po)
