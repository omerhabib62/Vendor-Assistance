import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { compare } from "../src/engine/compare.ts";
import {
  QuoteExtractionSchema,
  RfqSchema,
  type ComparisonResult,
  type QuoteExtraction,
  type Rfq,
} from "../src/models.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXP = path.resolve(__dirname, "..", "data", "expected");

function loadJson(name: string): unknown {
  return JSON.parse(fs.readFileSync(path.join(EXP, name), "utf-8"));
}

function getFixtures(): { rfq: Rfq; quotes: QuoteExtraction[] } {
  const rfq = RfqSchema.parse(loadJson("rfq.json"));
  const quotes = ["01_alnoor.json", "02_medline.json", "03_crescent.json"].map(
    (n) => QuoteExtractionSchema.parse(loadJson(n)),
  );
  return { rfq, quotes };
}

function codes(result: ComparisonResult, supplier: string): Set<string> {
  return new Set(
    result.flags.filter((f) => f.supplier === supplier).map((f) => f.code),
  );
}

test("test_recomputed_totals", () => {
  const { rfq, quotes } = getFixtures();
  const r = compare(rfq, quotes);
  const t = Object.fromEntries(
    r.suppliers.map((s) => [s.supplier, s.recomputed_total]),
  );
  assert.equal(t["Al-Noor Medical Traders"], 1_085_100);
  assert.equal(t["MedLine Surgical Supplies"], 1_071_200);
  assert.equal(t["Crescent Pharma Distributors"], 1_013_200);
});

test("test_clean_quotes_have_no_flags", () => {
  const { rfq, quotes } = getFixtures();
  const r = compare(rfq, quotes);
  assert.deepEqual(codes(r, "Al-Noor Medical Traders"), new Set());
  assert.deepEqual(codes(r, "MedLine Surgical Supplies"), new Set());
});

test("test_crescent_errors_flagged", () => {
  const { rfq, quotes } = getFixtures();
  const r = compare(rfq, quotes);
  assert.deepEqual(
    codes(r, "Crescent Pharma Distributors"),
    new Set(["MISSING_ITEM", "TOTAL_MISMATCH", "MISSING_PAYMENT_TERMS"]),
  );
  const missing = r.flags.filter((f) => f.code === "MISSING_ITEM");
  assert.equal(missing[0].item_no, 5);
  const mismatch = r.flags.find((f) => f.code === "TOTAL_MISMATCH");
  assert.ok(mismatch);
  assert.ok(
    mismatch.message.includes("1,013,200") &&
      mismatch.message.includes("1,031,200"),
  );
});

test("test_ranking_excludes_incomplete_quote", () => {
  const { rfq, quotes } = getFixtures();
  const r = compare(rfq, quotes);
  const by = Object.fromEntries(r.suppliers.map((s) => [s.supplier, s]));
  assert.equal(by["MedLine Surgical Supplies"].rank, 1);
  assert.equal(by["Al-Noor Medical Traders"].rank, 2);
  assert.equal(by["Crescent Pharma Distributors"].eligible, false);
  assert.equal(by["Crescent Pharma Distributors"].rank, null);
});

test("test_lowest_price_per_item", () => {
  const { rfq, quotes } = getFixtures();
  const r = compare(rfq, quotes);
  const lowest = Object.fromEntries(
    r.rows.map((row) => [
      row.item_no,
      Object.entries(row.cells)
        .filter(([, c]) => c.is_lowest)
        .map(([s]) => s),
    ]),
  );
  assert.deepEqual(lowest[1], ["Crescent Pharma Distributors"]);
  assert.deepEqual(lowest[3], ["MedLine Surgical Supplies"]);
  assert.deepEqual(lowest[5], ["MedLine Surgical Supplies"]);
});

test("test_draft_po", () => {
  const { rfq, quotes } = getFixtures();
  const po = compare(rfq, quotes).draft_po;
  assert.ok(po);
  assert.equal(po.status, "DRAFT");
  assert.equal(po.supplier, "MedLine Surgical Supplies");
  assert.equal(po.total, 1_071_200);
  assert.equal(po.lines.length, 5);
});

test("test_currency_conflict_blocks", () => {
  const { rfq, quotes } = getFixtures();
  const q: QuoteExtraction = { ...quotes[1], currency: "USD" };
  const r = compare(rfq, [quotes[0], q]);
  assert.ok(codes(r, "MedLine Surgical Supplies").has("CURRENCY_CONFLICT"));
  assert.ok(r.draft_po);
  assert.equal(r.draft_po.supplier, "Al-Noor Medical Traders");
});

test("test_quantity_mismatch_is_warning_and_normalised", () => {
  const { rfq, quotes } = getFixtures();
  const q = quotes[0];
  const lines = q.line_items.map((l) =>
    l.rfq_item_no === 1
      ? {
          ...l,
          quantity: 100,
          line_total: 100 * (l.unit_price ?? 0),
        }
      : l,
  );
  const stated = lines.reduce(
    (sum, l) => sum + (l.quantity ?? 0) * (l.unit_price ?? 0),
    0,
  );
  const q2: QuoteExtraction = {
    ...q,
    line_items: lines,
    stated_total: stated,
  };
  const r = compare(rfq, [q2]);
  assert.deepEqual(
    codes(r, "Al-Noor Medical Traders"),
    new Set(["QUANTITY_MISMATCH"]),
  );
  assert.equal(r.suppliers[0].recomputed_total, 1_085_100);
  assert.equal(r.suppliers[0].eligible, true);
});

test("test_no_eligible_supplier_gives_no_po", () => {
  const { rfq, quotes } = getFixtures();
  const r = compare(rfq, [quotes[2]]);
  assert.equal(r.draft_po, null);
});
