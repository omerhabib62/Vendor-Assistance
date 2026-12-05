# Vendor Assistance — demo spec (1 page)

**One line:** forward an RFQ and supplier quotes; get a ranked comparative statement, error flags and a draft PO. No supplier portal, no ERP, runs on the customer's machine with an open-weights model.

## Flow
```
inbox/folder ──> read_text (pdfplumber for PDFs) ──> local model (Ollama, Gemma 3 4B)
   ──> strict JSON, pydantic-validated, 1 retry with errors fed back
   ──> compare(rfq, quotes)  [pure Python]  ──> statement + flags + draft PO
   ──> web screen ──> officer clicks Approve ──> recorded in runs/<id>.json. Nothing is sent.
```

## Status chain
`REQUEST_RECEIVED -> RFQ_DRAFTED -> RFQ_SENT -> QUOTES_RECEIVED -> COMPARED -> PO_APPROVED`
One record per purchase request in the mock database (`app/mock_db.py`, `data/mock_db.json`, seeded from
`data/mock_db.example.json`). No step can be skipped. RFQ_SENT means a person confirmed they sent it.

| Step | Endpoint |
|---|---|
| draft / edit RFQ | `POST` / `PUT /api/flow/{pr}/draft` |
| mark sent | `POST /api/flow/{pr}/sent` |
| collect quotes | `POST /api/flow/{pr}/collect?source=sample` or `imap` |
| compare | `POST /api/flow/{pr}/compare` |
| approve | `POST /api/runs/{id}/approve` |
| Excel statement | `GET /api/runs/{id}/export.xlsx` |

## Hard rules
1. The model only **reads**. It never calculates, ranks or decides. All arithmetic is in `app/engine/compare.py`.
2. Model output must validate against `schemas/quote.schema.json` (generated from `app/models.py`). Invalid → one retry → error shown.
3. Nothing is emailed. Approve only changes status and writes the audit record.
4. Every run keeps: source file SHA-256, raw model output, parsed data, result, approval (who/when).

## Interfaces
| Module | Function | Contract |
|---|---|---|
| `app/extract/extractor.py` | `extract_rfq(path, log) -> Rfq` | `EXTRACTION_MODE=llm` (default) or `fixture` |
| | `extract_quote(path, rfq, log) -> QuoteExtraction` | RFQ item list goes into the prompt so the model fills `rfq_item_no` |
| `app/engine/compare.py` | `compare(rfq, quotes) -> ComparisonResult` | deterministic, no I/O |
| `app/intake/imap_reader.py` | `fetch_unread(dir) -> list[Path]` | stretch goal |
| `app/api.py` | `POST /api/runs/sample`, `POST /api/runs/upload`, `POST /api/runs/imap`, `GET /api/runs/{id}`, `POST /api/runs/{id}/approve` | file named `rfq*` = the RFQ |

## Engine rules
- Cell amount = quoted unit price × **RFQ** quantity (so quantity differences don't distort ranking).
- Recomputed total = sum of cell amounts. The quoted total is only checked, never used for ranking.
- Tolerance for mismatches: PKR 1.

| Flag | Severity | Trigger |
|---|---|---|
| MISSING_ITEM | blocking | RFQ item not in quote |
| CURRENCY_CONFLICT | blocking | quote currency ≠ RFQ currency |
| MISSING_PRICE | blocking | line has no unit price |
| TOTAL_MISMATCH | warning | Σ(rate × quoted qty) ≠ quoted total |
| LINE_TOTAL_MISMATCH | warning | rate × qty ≠ line amount |
| QUANTITY_MISMATCH | warning | quoted qty ≠ RFQ qty |
| MISSING_PAYMENT_TERMS / MISSING_DELIVERY_TERMS | warning | field null |
| UNMATCHED_LINE | warning | line maps to no RFQ item |

- Eligible = no blocking flags. Rank eligible suppliers by recomputed total (ties by name).
- Award: whole lot to rank 1. (Item-wise split award = roadmap.)
- Lowest rate per item is highlighted across **all** suppliers, including ineligible ones — the cheapest-looking quote is often the incomplete one, which is the point of the demo.

## Sample data (synthetic, fictional organisations)
| File | Format | Recomputed total (PKR) | Planted errors |
|---|---|---|---|
| `data/rfq/rfq_email.txt` | email | — | — |
| `01_alnoor_email.txt` | email text | 1,085,100 | none |
| `02_medline_quote.pdf` | typed PDF | 1,071,200 | none → **rank 1, gets PO** |
| `03_crescent_quote.pdf` | typed PDF | 1,013,200 | no item 5, quoted total 1,031,200 (digits swapped), no payment terms |

Ground truth for every file: `data/expected/*.json`. Tests: `tests/test_compare.py` (9 cases).

## Out of scope
Auth, roles, PDF export, Urdu, fine-tuning, deployment scripts, pricing, sending email.
