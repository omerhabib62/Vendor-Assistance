/**
 * In-memory + JSON-persisted mock RFQ database & quote reply archive.
 * Tracks RFQ lifecycle: SENT -> QUOTES_RECEIVED -> COMPARED
 * with quote_count and rank_1_supplier.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { ROOT } from "../extract/extractor.ts";

export type RfqStatus = "SENT" | "QUOTES_RECEIVED" | "COMPARED";

export interface StatusTransition {
  status: RfqStatus;
  at: string;
  quote_count: number;
  rank_1_supplier: string | null;
  note?: string;
}

export interface ArchivedReply {
  id: string;
  rfq_ref: string;
  filename: string;
  file_path: string;
  source_type: "email_text" | "pdf_attachment";
  received_at: string;
  sha256: string;
}

export interface MockRfqRecord {
  rfq_ref: string;
  buyer: string;
  rfq_file: string;
  status: RfqStatus;
  quote_count: number;
  rank_1_supplier: string | null;
  last_run_id: string | null;
  updated_at: string;
  status_history: StatusTransition[];
}

interface MockDbState {
  rfqs: Record<string, MockRfqRecord>;
  archive: Record<string, ArchivedReply[]>;
}

const ARCHIVE_ROOT = path.join(ROOT, "data", "archive");
const DB_FILE = path.join(ROOT, "runs", "mock_db.json");

function nowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00");
}

function safeSegment(name: string): string {
  return name.replace(/[^A-Za-z0-9._-]+/g, "_");
}

function sha256Buffer(buf: Buffer): string {
  return crypto.createHash("sha256").update(buf).digest("hex");
}

function initialDb(): MockDbState {
  const at = nowIso();
  const defaultRfqPath = path.join(ROOT, "data", "rfq", "rfq_email.txt");
  return {
    rfqs: {
      "RFQ-SWH-2026-014": {
        rfq_ref: "RFQ-SWH-2026-014",
        buyer: "Saahil Welfare Hospital",
        rfq_file: defaultRfqPath,
        status: "SENT",
        quote_count: 0,
        rank_1_supplier: null,
        last_run_id: null,
        updated_at: at,
        status_history: [
          {
            status: "SENT",
            at,
            quote_count: 0,
            rank_1_supplier: null,
            note: "RFQ issued to suppliers",
          },
        ],
      },
    },
    archive: {
      "RFQ-SWH-2026-014": [],
    },
  };
}

let state: MockDbState = loadInitialState();

function loadInitialState(): MockDbState {
  try {
    if (fs.existsSync(DB_FILE)) {
      const parsed = JSON.parse(
        fs.readFileSync(DB_FILE, "utf-8"),
      ) as MockDbState;
      if (parsed && parsed.rfqs && parsed.archive) {
        return parsed;
      }
    }
  } catch {
    // Fall back to fresh seeded state
  }
  return initialDb();
}

function persist(): void {
  try {
    fs.mkdirSync(path.dirname(DB_FILE), { recursive: true });
    fs.writeFileSync(DB_FILE, JSON.stringify(state, null, 2), "utf-8");
  } catch {
    // Keep in-memory state if disk write fails
  }
}

export function listRfqs(): MockRfqRecord[] {
  return Object.values(state.rfqs);
}

export function getRfqRecord(rfqRef: string): MockRfqRecord | null {
  return state.rfqs[rfqRef] ?? null;
}

export function getArchivedReplies(rfqRef: string): ArchivedReply[] {
  return state.archive[rfqRef] ?? [];
}

export function ensureRfqRecord(
  rfqRef: string,
  buyer: string,
  rfqFile: string,
): MockRfqRecord {
  const existing = state.rfqs[rfqRef];
  if (existing) {
    if (rfqFile && fs.existsSync(rfqFile)) {
      existing.rfq_file = rfqFile;
    }
    if (buyer) {
      existing.buyer = buyer;
    }
    return existing;
  }
  const at = nowIso();
  const created: MockRfqRecord = {
    rfq_ref: rfqRef,
    buyer: buyer || "Procurement Office",
    rfq_file: rfqFile,
    status: "SENT",
    quote_count: 0,
    rank_1_supplier: null,
    last_run_id: null,
    updated_at: at,
    status_history: [
      {
        status: "SENT",
        at,
        quote_count: 0,
        rank_1_supplier: null,
        note: "RFQ registered",
      },
    ],
  };
  state.rfqs[rfqRef] = created;
  state.archive[rfqRef] = [];
  persist();
  return created;
}

export function archiveReplyFile(
  rfqRef: string,
  sourcePath: string,
  originalName?: string,
): ArchivedReply {
  const filename = path.basename(originalName || sourcePath);
  const rfqArchiveDir = path.join(ARCHIVE_ROOT, safeSegment(rfqRef));
  fs.mkdirSync(rfqArchiveDir, { recursive: true });

  const destPath = path.join(rfqArchiveDir, filename);
  const content = fs.readFileSync(sourcePath);
  fs.writeFileSync(destPath, content);

  const hash = sha256Buffer(content);
  const list = state.archive[rfqRef] ?? [];
  const existing = list.find(
    (item) => item.filename === filename || item.sha256 === hash,
  );
  const entry: ArchivedReply = {
    id: existing?.id ?? crypto.randomBytes(4).toString("hex"),
    rfq_ref: rfqRef,
    filename,
    file_path: destPath,
    source_type:
      path.extname(filename).toLowerCase() === ".pdf"
        ? "pdf_attachment"
        : "email_text",
    received_at: nowIso(),
    sha256: hash,
  };

  if (existing) {
    const idx = list.indexOf(existing);
    list[idx] = entry;
  } else {
    list.push(entry);
  }
  state.archive[rfqRef] = list;
  persist();
  return entry;
}

export function markQuotesReceived(
  rfqRef: string,
  quoteCount: number,
  note?: string,
): MockRfqRecord {
  const rec =
    state.rfqs[rfqRef] ??
    ensureRfqRecord(
      rfqRef,
      "Procurement Office",
      path.join(ROOT, "data", "rfq", "rfq_email.txt"),
    );
  const at = nowIso();
  rec.status = "QUOTES_RECEIVED";
  rec.quote_count = quoteCount;
  rec.updated_at = at;
  rec.status_history.push({
    status: "QUOTES_RECEIVED",
    at,
    quote_count: quoteCount,
    rank_1_supplier: rec.rank_1_supplier,
    note: note || `${quoteCount} quote(s) archived`,
  });
  persist();
  return rec;
}

export function markCompared(
  rfqRef: string,
  quoteCount: number,
  rank1Supplier: string | null,
  runId: string,
): MockRfqRecord {
  const rec =
    state.rfqs[rfqRef] ??
    ensureRfqRecord(
      rfqRef,
      "Procurement Office",
      path.join(ROOT, "data", "rfq", "rfq_email.txt"),
    );
  const at = nowIso();
  rec.status = "COMPARED";
  rec.quote_count = quoteCount;
  rec.rank_1_supplier = rank1Supplier;
  rec.last_run_id = runId;
  rec.updated_at = at;
  rec.status_history.push({
    status: "COMPARED",
    at,
    quote_count: quoteCount,
    rank_1_supplier: rank1Supplier,
    note: rank1Supplier
      ? `Compared ${quoteCount} quote(s); Rank 1: ${rank1Supplier}`
      : `Compared ${quoteCount} quote(s); no eligible supplier`,
  });
  persist();
  return rec;
}

export function collectSampleRepliesToArchive(rfqRef: string): {
  rfq: MockRfqRecord;
  replies: ArchivedReply[];
} {
  const rec = ensureRfqRecord(
    rfqRef,
    "Saahil Welfare Hospital",
    path.join(ROOT, "data", "rfq", "rfq_email.txt"),
  );
  const quotesDir = path.join(ROOT, "data", "quotes");
  const files = fs
    .readdirSync(quotesDir)
    .sort()
    .map((name) => path.join(quotesDir, name));

  for (const f of files) {
    archiveReplyFile(rfqRef, f);
  }
  const replies = getArchivedReplies(rfqRef);
  const updated = markQuotesReceived(
    rfqRef,
    replies.length,
    `Email collector saved ${replies.length} supplier replies to archive`,
  );
  return { rfq: updated, replies };
}
