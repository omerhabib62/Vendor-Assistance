import { z } from "zod";

// ---------- RFQ ----------
export const RfqItemSchema = z
  .object({
    item_no: z.number().int(),
    description: z.string(),
    unit: z.string(),
    quantity: z.number(),
  })
  .strict();

export type RfqItem = z.infer<typeof RfqItemSchema>;

export const RfqSchema = z
  .object({
    rfq_ref: z.string(),
    buyer: z.string(),
    rfq_date: z.string().nullable().optional().default(null),
    currency: z.string(),
    items: z.array(RfqItemSchema),
  })
  .strict();

export type Rfq = z.infer<typeof RfqSchema>;

// ---------- Model output ----------
export const QuoteLineSchema = z
  .object({
    line_no: z.number().int(),
    description: z.string(),
    rfq_item_no: z.number().int().nullable().optional().default(null),
    quantity: z.number().nullable().optional().default(null),
    unit: z.string().nullable().optional().default(null),
    unit_price: z.number().nullable().optional().default(null),
    line_total: z.number().nullable().optional().default(null),
  })
  .strict();

export type QuoteLine = z.infer<typeof QuoteLineSchema>;

export const QuoteExtractionSchema = z
  .object({
    supplier_name: z.string(),
    supplier_email: z.string().nullable().optional().default(null),
    quote_ref: z.string().nullable().optional().default(null),
    quote_date: z.string().nullable().optional().default(null),
    rfq_ref: z.string().nullable().optional().default(null),
    currency: z.string().nullable().optional().default(null),
    line_items: z.array(QuoteLineSchema),
    stated_total: z.number().nullable().optional().default(null),
    tax_inclusive: z.boolean().nullable().optional().default(null),
    payment_terms: z.string().nullable().optional().default(null),
    delivery_terms: z.string().nullable().optional().default(null),
    validity: z.string().nullable().optional().default(null),
  })
  .strict();

export type QuoteExtraction = z.infer<typeof QuoteExtractionSchema>;

// ---------- Engine output ----------
export type FlagCode =
  | "MISSING_ITEM"
  | "TOTAL_MISMATCH"
  | "LINE_TOTAL_MISMATCH"
  | "QUANTITY_MISMATCH"
  | "MISSING_PAYMENT_TERMS"
  | "MISSING_DELIVERY_TERMS"
  | "CURRENCY_CONFLICT"
  | "UNMATCHED_LINE"
  | "MISSING_PRICE";

export interface Flag {
  supplier: string;
  code: FlagCode;
  severity: "blocking" | "warning";
  item_no: number | null;
  field: string | null;
  message: string;
}

export interface Cell {
  unit_price: number | null;
  quoted_qty: number | null;
  amount: number | null;
  is_lowest: boolean;
}

export interface Row {
  item_no: number;
  description: string;
  unit: string;
  quantity: number;
  cells: Record<string, Cell>;
}

export interface SupplierSummary {
  supplier: string;
  recomputed_total: number;
  stated_total: number | null;
  items_quoted: number;
  eligible: boolean;
  rank: number | null;
  payment_terms: string | null;
  delivery_terms: string | null;
  validity: string | null;
}

export interface POLine {
  item_no: number;
  description: string;
  unit: string;
  quantity: number;
  unit_price: number;
  amount: number;
}

export interface DraftPO {
  status: "DRAFT" | "APPROVED";
  rfq_ref: string;
  buyer: string;
  supplier: string;
  currency: string;
  lines: POLine[];
  total: number;
  payment_terms: string | null;
  delivery_terms: string | null;
  approved_at: string | null;
}

export interface ComparisonResult {
  rfq_ref: string;
  currency: string;
  rows: Row[];
  suppliers: SupplierSummary[];
  flags: Flag[];
  draft_po: DraftPO | null;
}

export interface RunSourceRecord {
  file: string;
  sha256: string;
  supplier: string;
  extraction: QuoteExtraction;
  log: Record<string, unknown>[];
}

export interface RunRecord {
  run_id: string;
  created_at: string;
  rfq: {
    file: string;
    sha256: string;
    parsed: Rfq;
    log: Record<string, unknown>[];
  };
  sources: RunSourceRecord[];
  result: ComparisonResult;
  approval: {
    by: string;
    at: string;
    note: string;
  } | null;
}
