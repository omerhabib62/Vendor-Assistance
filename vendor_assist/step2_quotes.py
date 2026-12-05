"""Step 2: supplier quote text -> validated :class:`Quote` with RFQ matches."""

from __future__ import annotations

from pathlib import Path

from . import pdf_text
from .llm import LLMClient
from .prompts import QUOTE_SYSTEM_PROMPT
from .schemas import (
    Quote,
    QuoteExtractionError,
    QuoteInput,
    QuoteLine,
    QuoteLLMOutput,
    QuoteLineLLMOutput,
    RFQ,
    is_unknown_currency,
    normalise_currency,
    to_decimal,
)
from .review import unresolved_rfq_fields


_ALLOWED_MATCH_STATUS = {"matched", "unmatched", "needs_review"}


def _ensure_rfq_ready(rfq: RFQ, allow_unresolved: bool) -> None:
    if allow_unresolved:
        return
    unresolved = unresolved_rfq_fields(rfq)
    if unresolved:
        raise ValueError(
            "RFQ has unresolved needs_review fields required for matching: "
            + ", ".join(unresolved)
            + ". Fix them with review.apply_corrections(...) or pass "
            "allow_unresolved=True."
        )


def _format_rfq(rfq: RFQ) -> str:
    lines = ["RFQ CONTEXT"]
    if rfq.required_by is not None:
        lines.append(f"Required by: {rfq.required_by.isoformat()}")
    if rfq.delivery_location:
        lines.append(f"Delivery location: {rfq.delivery_location}")
    lines.append("RFQ items:")
    for item in rfq.items:
        parts = [item.item_id, item.description]
        parts.append(f"qty={item.quantity if item.quantity is not None else 'unknown'}")
        if item.unit:
            parts.append(f"unit={item.unit}")
        if item.specs:
            parts.append(f"specs={item.specs}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _normalise_currency_field(
    raw: str | None, needs_review: list[str]
) -> str | None:
    if raw is None:
        return None
    normalised = normalise_currency(raw)
    if is_unknown_currency(raw, normalised) and "currency" not in needs_review:
        needs_review.append("currency")
    return normalised


def _convert_line(
    output: QuoteLineLLMOutput,
    line_no: int,
    valid_item_ids: set[str],
) -> QuoteLine:
    needs_review = list(output.needs_review)

    matched_item_id = output.matched_item_id
    match_status = output.match_status
    if match_status not in _ALLOWED_MATCH_STATUS:
        match_status = "needs_review"
        if "match_status" not in needs_review:
            needs_review.append("match_status")

    if matched_item_id is not None and matched_item_id not in valid_item_ids:
        matched_item_id = None
        match_status = "needs_review"
        if "matched_item_id" not in needs_review:
            needs_review.append("matched_item_id")

    if matched_item_id is None and match_status == "matched":
        match_status = "needs_review"
        if "matched_item_id" not in needs_review:
            needs_review.append("matched_item_id")
    if matched_item_id is not None and match_status == "unmatched":
        match_status = "needs_review"
        if "match_status" not in needs_review:
            needs_review.append("match_status")

    return QuoteLine(
        line_no=line_no,
        description=output.description,
        quantity=to_decimal(output.quantity),
        unit_price=to_decimal(output.unit_price),
        stated_line_total=to_decimal(output.stated_line_total),
        currency=_normalise_currency_field(output.currency, needs_review),
        matched_item_id=matched_item_id,
        match_status=match_status or "needs_review",
        match_reason=output.match_reason,
        needs_review=needs_review,
    )


def _flag_duplicate_matches(lines: list[QuoteLine]) -> None:
    by_item: dict[str, list[QuoteLine]] = {}
    for line in lines:
        if line.matched_item_id is not None:
            by_item.setdefault(line.matched_item_id, []).append(line)
    for duplicates in by_item.values():
        if len(duplicates) < 2:
            continue
        for line in duplicates:
            if "matched_item_id" not in line.needs_review:
                line.needs_review.append("matched_item_id")


def extract_quote(
    text: str,
    rfq: RFQ,
    source: str,
    llm: LLMClient,
    allow_unresolved: bool = False,
) -> Quote:
    """Extract one quote and map every line to an RFQ item or ``unmatched``."""
    if not text or not text.strip():
        raise ValueError("Quote text is empty")
    _ensure_rfq_ready(rfq, allow_unresolved)

    user_text = f"{_format_rfq(rfq)}\n\nSUPPLIER QUOTE\n{text}"
    raw = llm.extract(QUOTE_SYSTEM_PROMPT, user_text, QuoteLLMOutput)
    output = raw if isinstance(raw, QuoteLLMOutput) else QuoteLLMOutput.model_validate(raw)

    valid_item_ids = {item.item_id for item in rfq.items}
    lines = [
        _convert_line(line, index, valid_item_ids)
        for index, line in enumerate(output.lines, start=1)
    ]

    quote_needs_review = list(output.needs_review)
    quote = Quote(
        supplier_name=output.supplier_name,
        source=source,
        currency=_normalise_currency_field(output.currency, quote_needs_review),
        lines=lines,
        stated_total=to_decimal(output.stated_total),
        payment_terms=output.payment_terms,
        delivery_time=output.delivery_time,
        validity=output.validity,
        needs_review=quote_needs_review,
    )
    _flag_duplicate_matches(quote.lines)
    return quote


def _resolve_text(item: QuoteInput) -> str:
    if item.text is not None:
        return item.text
    if item.path is None:
        raise ValueError("QuoteInput needs either text or path")
    path = Path(item.path)
    if item.source == "pdf":
        return pdf_text.extract(path)
    return path.read_text(encoding="utf-8")


def extract_quotes(
    inputs: list[QuoteInput],
    rfq: RFQ,
    llm: LLMClient,
    allow_unresolved: bool = False,
) -> list[Quote | QuoteExtractionError]:
    """Extract all quotes in input order.

    A failure on one quote becomes a :class:`QuoteExtractionError` entry and
    does not stop the remaining quotes.
    """
    _ensure_rfq_ready(rfq, allow_unresolved)

    results: list[Quote | QuoteExtractionError] = []
    for index, raw_input in enumerate(inputs):
        item = (
            raw_input
            if isinstance(raw_input, QuoteInput)
            else QuoteInput.model_validate(raw_input)
        )
        try:
            text = _resolve_text(item)
            quote = extract_quote(
                text,
                rfq,
                item.source,
                llm,
                allow_unresolved=allow_unresolved,
            )
            if item.supplier_name is not None and quote.supplier_name is None:
                quote.supplier_name = item.supplier_name
                quote.needs_review = [
                    field for field in quote.needs_review if field != "supplier_name"
                ]
            results.append(quote)
        except Exception as exc:
            results.append(
                QuoteExtractionError(
                    error=str(exc),
                    source=item.source,
                    supplier_name=item.supplier_name,
                    input_index=index,
                )
            )
    return results


__all__ = ["extract_quote", "extract_quotes"]
