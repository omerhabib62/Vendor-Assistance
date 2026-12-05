/**
 * Comparison engine. Pure TypeScript, deterministic, no model calls.
 *
 * Rules (keep in sync with docs/SPEC.md):
 * - amount per cell = unit_price x RFQ quantity (normalises quantity differences)
 * - recomputed_total = sum of amounts for items quoted
 * - blocking flags (exclude from award): MISSING_ITEM, CURRENCY_CONFLICT, MISSING_PRICE
 * - warnings (shown, still eligible): TOTAL_MISMATCH, LINE_TOTAL_MISMATCH, QUANTITY_MISMATCH,
 *   MISSING_PAYMENT_TERMS, MISSING_DELIVERY_TERMS, UNMATCHED_LINE
 * - award: whole lot to the eligible supplier with the lowest recomputed_total
 */
import type {
  Cell,
  ComparisonResult,
  DraftPO,
  Flag,
  FlagCode,
  POLine,
  QuoteExtraction,
  QuoteLine,
  Rfq,
  Row,
  SupplierSummary,
} from "../models.ts";

export const TOLERANCE = 1.0; // PKR; differences at or below this are rounding, not errors

export const BLOCKING = new Set<FlagCode>([
  "MISSING_ITEM",
  "CURRENCY_CONFLICT",
  "MISSING_PRICE",
]);

function makeFlag(
  supplier: string,
  code: FlagCode,
  message: string,
  item_no: number | null = null,
  field: string | null = null,
): Flag {
  return {
    supplier,
    code,
    severity: BLOCKING.has(code) ? "blocking" : "warning",
    item_no,
    field,
    message,
  };
}

function fmt(n: number): string {
  return n.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

export function compare(rfq: Rfq, quotes: QuoteExtraction[]): ComparisonResult {
  const flags: Flag[] = [];
  const rows = new Map<number, Row>();
  for (const it of rfq.items) {
    rows.set(it.item_no, {
      item_no: it.item_no,
      description: it.description,
      unit: it.unit,
      quantity: it.quantity,
      cells: {},
    });
  }

  const summaries: SupplierSummary[] = [];

  for (const q of quotes) {
    const s = q.supplier_name;
    const byItem = new Map<number, QuoteLine>();

    for (const line of q.line_items) {
      if (line.rfq_item_no == null || !rows.has(line.rfq_item_no)) {
        flags.push(
          makeFlag(
            s,
            "UNMATCHED_LINE",
            `Line ${line.line_no} '${line.description}' does not match any RFQ item`,
          ),
        );
        continue;
      }
      byItem.set(line.rfq_item_no, line);
    }

    if (q.currency && q.currency.toUpperCase() !== rfq.currency.toUpperCase()) {
      flags.push(
        makeFlag(
          s,
          "CURRENCY_CONFLICT",
          `Quoted in ${q.currency}, RFQ asks for ${rfq.currency}`,
          null,
          "currency",
        ),
      );
    }

    let total = 0.0;
    let quoted = 0;

    for (const [itemNo, row] of rows.entries()) {
      const line = byItem.get(itemNo);
      if (!line) {
        flags.push(
          makeFlag(
            s,
            "MISSING_ITEM",
            `Item ${itemNo} (${row.description}) not quoted`,
            itemNo,
          ),
        );
        row.cells[s] = {
          unit_price: null,
          quoted_qty: null,
          amount: null,
          is_lowest: false,
        };
        continue;
      }
      if (line.unit_price == null) {
        flags.push(
          makeFlag(
            s,
            "MISSING_PRICE",
            `Item ${itemNo} has no unit price`,
            itemNo,
          ),
        );
        row.cells[s] = {
          unit_price: null,
          quoted_qty: line.quantity ?? null,
          amount: null,
          is_lowest: false,
        };
        continue;
      }
      if (line.quantity != null && Math.abs(line.quantity - row.quantity) > 1e-9) {
        flags.push(
          makeFlag(
            s,
            "QUANTITY_MISMATCH",
            `Item ${itemNo}: quoted qty ${line.quantity}, RFQ qty ${row.quantity}; priced at RFQ qty`,
            itemNo,
          ),
        );
      }
      if (line.line_total != null && line.quantity != null) {
        const expected = line.unit_price * line.quantity;
        if (Math.abs(expected - line.line_total) > TOLERANCE) {
          flags.push(
            makeFlag(
              s,
              "LINE_TOTAL_MISMATCH",
              `Item ${itemNo}: ${line.quantity} x ${fmt(line.unit_price)} = ${fmt(expected)}, quote says ${fmt(line.line_total)}`,
              itemNo,
            ),
          );
        }
      }
      const amount = line.unit_price * row.quantity;
      row.cells[s] = {
        unit_price: line.unit_price,
        quoted_qty: line.quantity ?? null,
        amount,
        is_lowest: false,
      };
      total += amount;
      quoted += 1;
    }

    if (q.stated_total != null) {
      let own = 0;
      for (const l of byItem.values()) {
        own += (l.unit_price ?? 0) * (l.quantity ?? 0);
      }
      if (Math.abs(own - q.stated_total) > TOLERANCE) {
        flags.push(
          makeFlag(
            s,
            "TOTAL_MISMATCH",
            `Lines add up to ${fmt(own)}, quote says ${fmt(q.stated_total)} (difference ${fmt(q.stated_total - own)})`,
            null,
            "total",
          ),
        );
      }
    }

    if (!q.payment_terms) {
      flags.push(
        makeFlag(
          s,
          "MISSING_PAYMENT_TERMS",
          "No payment terms stated",
          null,
          "payment_terms",
        ),
      );
    }
    if (!q.delivery_terms) {
      flags.push(
        makeFlag(
          s,
          "MISSING_DELIVERY_TERMS",
          "No delivery terms stated",
          null,
          "delivery_terms",
        ),
      );
    }

    const eligible = !flags.some(
      (f) => f.supplier === s && f.severity === "blocking",
    );
    summaries.push({
      supplier: s,
      recomputed_total: total,
      stated_total: q.stated_total ?? null,
      items_quoted: quoted,
      eligible,
      rank: null,
      payment_terms: q.payment_terms ?? null,
      delivery_terms: q.delivery_terms ?? null,
      validity: q.validity ?? null,
    });
  }

  // lowest unit price per item (across all suppliers, for highlighting)
  for (const row of rows.values()) {
    const prices = Object.values(row.cells)
      .map((c) => c.unit_price)
      .filter((p): p is number => p != null);
    if (prices.length > 0) {
      const low = Math.min(...prices);
      for (const c of Object.values(row.cells)) {
        c.is_lowest = c.unit_price === low;
      }
    }
  }

  // rank eligible suppliers by recomputed total; ties broken by name for determinism
  const ranked = summaries
    .filter((x) => x.eligible)
    .sort((a, b) => {
      if (a.recomputed_total !== b.recomputed_total) {
        return a.recomputed_total - b.recomputed_total;
      }
      return a.supplier < b.supplier ? -1 : a.supplier > b.supplier ? 1 : 0;
    });

  ranked.forEach((x, idx) => {
    x.rank = idx + 1;
  });

  let draftPo: DraftPO | null = null;
  if (ranked.length > 0) {
    const win = ranked[0];
    const lines: POLine[] = Array.from(rows.values()).map((r) => {
      const cell: Cell = r.cells[win.supplier];
      return {
        item_no: r.item_no,
        description: r.description,
        unit: r.unit,
        quantity: r.quantity,
        unit_price: cell.unit_price as number,
        amount: cell.amount as number,
      };
    });
    draftPo = {
      status: "DRAFT",
      rfq_ref: rfq.rfq_ref,
      buyer: rfq.buyer,
      supplier: win.supplier,
      currency: rfq.currency,
      lines,
      total: lines.reduce((acc, l) => acc + l.amount, 0),
      payment_terms: win.payment_terms,
      delivery_terms: win.delivery_terms,
      approved_at: null,
    };
  }

  return {
    rfq_ref: rfq.rfq_ref,
    currency: rfq.currency,
    rows: Array.from(rows.values()),
    suppliers: summaries,
    flags,
    draft_po: draftPo,
  };
}
