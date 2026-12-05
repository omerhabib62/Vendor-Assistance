/**
 * Express server for Vendor Assistance.
 * Serves public/index.html and /api/* endpoints on 0.0.0.0:3000.
 * Every run is saved in memory and to runs/<run_id>.json as the audit trail.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import express, { type NextFunction, type Request, type Response } from "express";
import multer from "multer";
import {
  archiveReplyFile,
  collectSampleRepliesToArchive,
  ensureRfqRecord,
  getArchivedReplies,
  getRfqRecord,
  listRfqs,
  markCompared,
  markQuotesReceived,
  type MockRfqRecord,
} from "./src/db/mockDb.ts";
import { compare } from "./src/engine/compare.ts";
import { buildComparativeWorkbook } from "./src/export/xlsx.ts";
import {
  extractQuote,
  extractRfq,
  ROOT,
  sha256File,
} from "./src/extract/extractor.ts";
import type { QuoteExtraction, RunRecord, RunSourceRecord } from "./src/models.ts";

const PORT = Number(process.env.PORT || 3000);
const HOST = "0.0.0.0";
const RUNS_DIR = path.join(ROOT, "runs");
const PUBLIC_DIR = path.join(ROOT, "public");

const runsStore = new Map<string, RunRecord>();

function nowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00");
}

function makeRunId(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  const stamp = `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}-${pad(d.getUTCHours())}${pad(d.getUTCMinutes())}${pad(d.getUTCSeconds())}`;
  return `${stamp}-${crypto.randomBytes(3).toString("hex")}`;
}

class HttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function getSampleFiles(): string[] {
  const quotesDir = path.join(ROOT, "data", "quotes");
  const quoteFiles = fs
    .readdirSync(quotesDir)
    .sort()
    .map((name) => path.join(quotesDir, name));
  return [path.join(ROOT, "data", "rfq", "rfq_email.txt"), ...quoteFiles];
}

async function runPipeline(
  files: string[],
  options?: { archiveQuotes?: boolean },
): Promise<RunRecord & { db_record: MockRfqRecord }> {
  const rfqFiles = files.filter((f) =>
    path.basename(f).toLowerCase().startsWith("rfq"),
  );
  const quoteFiles = files.filter((f) => !rfqFiles.includes(f));

  if (rfqFiles.length !== 1 || quoteFiles.length === 0) {
    throw new HttpError(
      400,
      "Need exactly one file named rfq* and at least one quote file",
    );
  }

  const rfqLog: Record<string, unknown>[] = [];
  const rfq = await extractRfq(rfqFiles[0], rfqLog);

  // Register RFQ and record QUOTES_RECEIVED in mock database
  ensureRfqRecord(rfq.rfq_ref, rfq.buyer, rfqFiles[0]);
  if (options?.archiveQuotes !== false) {
    for (const qf of quoteFiles) {
      archiveReplyFile(rfq.rfq_ref, qf);
    }
  }
  const archivedCount = Math.max(
    quoteFiles.length,
    getArchivedReplies(rfq.rfq_ref).length,
  );
  markQuotesReceived(
    rfq.rfq_ref,
    quoteFiles.length,
    `Collected ${quoteFiles.length} quote(s) (${archivedCount} in archive)`,
  );

  const quotes: QuoteExtraction[] = [];
  const sources: RunSourceRecord[] = [];

  for (const f of quoteFiles) {
    const stepLog: Record<string, unknown>[] = [];
    const q = await extractQuote(f, rfq, stepLog);
    quotes.push(q);
    sources.push({
      file: path.basename(f),
      sha256: sha256File(f),
      supplier: q.supplier_name,
      extraction: q,
      log: stepLog,
    });
  }

  const result = compare(rfq, quotes);
  const runId = makeRunId();
  const record: RunRecord = {
    run_id: runId,
    created_at: nowIso(),
    rfq: {
      file: path.basename(rfqFiles[0]),
      sha256: sha256File(rfqFiles[0]),
      parsed: rfq,
      log: rfqLog,
    },
    sources,
    result,
    approval: null,
  };

  runsStore.set(runId, record);
  try {
    fs.mkdirSync(RUNS_DIR, { recursive: true });
    fs.writeFileSync(
      path.join(RUNS_DIR, `${runId}.json`),
      JSON.stringify(record, null, 2),
      "utf-8",
    );
  } catch {
    // Keep in-memory audit record if filesystem write fails
  }

  const rank1 = result.draft_po ? result.draft_po.supplier : null;
  const dbRecord = markCompared(rfq.rfq_ref, quotes.length, rank1, runId);

  return { ...record, db_record: dbRecord };
}

function loadRun(runId: string): RunRecord | null {
  const safeId = path.basename(runId);
  const mem = runsStore.get(safeId);
  if (mem) return mem;

  const filePath = path.join(RUNS_DIR, `${safeId}.json`);
  if (fs.existsSync(filePath)) {
    const parsed = JSON.parse(fs.readFileSync(filePath, "utf-8")) as RunRecord;
    runsStore.set(safeId, parsed);
    return parsed;
  }
  return null;
}

function saveRun(record: RunRecord): void {
  runsStore.set(record.run_id, record);
  try {
    fs.mkdirSync(RUNS_DIR, { recursive: true });
    fs.writeFileSync(
      path.join(RUNS_DIR, `${record.run_id}.json`),
      JSON.stringify(record, null, 2),
      "utf-8",
    );
  } catch {
    // Keep in-memory state if filesystem write fails
  }
}

const upload = multer({
  storage: multer.diskStorage({
    destination: (_req, _file, cb) => {
      const dir = path.join(
        RUNS_DIR,
        "uploads",
        crypto.randomBytes(4).toString("hex"),
      );
      fs.mkdirSync(dir, { recursive: true });
      cb(null, dir);
    },
    filename: (_req, file, cb) => {
      cb(null, path.basename(file.originalname || "upload.txt"));
    },
  }),
});

export const app = express();
app.use(express.json());

app.get("/", (_req: Request, res: Response) => {
  res.sendFile(path.join(PUBLIC_DIR, "index.html"));
});

app.post(
  "/api/runs/sample",
  async (_req: Request, res: Response, next: NextFunction) => {
    try {
      const record = await runPipeline(getSampleFiles());
      res.json(record);
    } catch (err) {
      next(err);
    }
  },
);

app.post(
  "/api/runs/upload",
  upload.array("files"),
  async (req: Request, res: Response, next: NextFunction) => {
    try {
      const uploaded = (req.files as Express.Multer.File[] | undefined) ?? [];
      if (uploaded.length === 0) {
        throw new HttpError(400, "No files uploaded");
      }
      const paths = uploaded.map((f) => f.path);
      const record = await runPipeline(paths);
      res.json(record);
    } catch (err) {
      next(err);
    }
  },
);

app.post("/api/runs/imap", (_req: Request, res: Response) => {
  res.status(501).json({
    error: "Not yet migrated",
    detail:
      "IMAP intake is not migrated in this web runtime. Use sample inbox, archive collector, or upload files.",
  });
});

app.get("/api/runs/:run_id", (req: Request, res: Response) => {
  const runId = String(req.params.run_id);
  const record = loadRun(runId);
  if (!record) {
    res.status(404).json({ detail: "Run not found" });
    return;
  }
  res.json(record);
});

app.get(
  "/api/runs/:run_id/export.xlsx",
  async (req: Request, res: Response, next: NextFunction) => {
    try {
      const runId = String(req.params.run_id);
      const record = loadRun(runId);
      if (!record) {
        throw new HttpError(404, "Run not found");
      }
      const buffer = await buildComparativeWorkbook(record);
      const safeRef = (record.rfq.parsed.rfq_ref || "statement").replace(
        /[^A-Za-z0-9._-]+/g,
        "_",
      );
      res.setHeader(
        "Content-Type",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      );
      res.setHeader(
        "Content-Disposition",
        `attachment; filename="comparative-statement-${safeRef}.xlsx"`,
      );
      res.send(buffer);
    } catch (err) {
      next(err);
    }
  },
);

app.post("/api/runs/:run_id/approve", (req: Request, res: Response) => {
  const runId = String(req.params.run_id);
  const record = loadRun(runId);
  if (!record) {
    res.status(404).json({ detail: "Run not found" });
    return;
  }
  const po = record.result.draft_po;
  if (!po) {
    res
      .status(400)
      .json({ detail: "No eligible supplier, nothing to approve" });
    return;
  }
  if (po.status === "APPROVED") {
    res.json(record);
    return;
  }
  const approver =
    typeof req.query.approver === "string" && req.query.approver.trim()
      ? req.query.approver.trim()
      : "Procurement Officer";
  po.status = "APPROVED";
  po.approved_at = nowIso();
  record.approval = {
    by: approver,
    at: po.approved_at,
    note: "Approved in app. PO not sent; officer sends it manually.",
  };
  saveRun(record);
  res.json(record);
});

// ---------- Mock Database & Quote Archive Routes (Step 3) ----------
app.get("/api/rfqs", (_req: Request, res: Response) => {
  const rfqs = listRfqs().map((rfq) => ({
    ...rfq,
    archived_replies: getArchivedReplies(rfq.rfq_ref),
  }));
  res.json({ rfqs });
});

app.get("/api/rfqs/:rfq_ref/archive", (req: Request, res: Response) => {
  const rfqRef = String(req.params.rfq_ref);
  const rfq = getRfqRecord(rfqRef);
  if (!rfq) {
    res.status(404).json({ detail: `RFQ ${rfqRef} not found in mock database` });
    return;
  }
  res.json({ rfq, replies: getArchivedReplies(rfqRef) });
});

app.post("/api/rfqs/:rfq_ref/collect", (req: Request, res: Response) => {
  const rfqRef = String(req.params.rfq_ref);
  const collected = collectSampleRepliesToArchive(rfqRef);
  res.json(collected);
});

app.post(
  "/api/rfqs/:rfq_ref/replies",
  upload.array("files"),
  (req: Request, res: Response, next: NextFunction) => {
    try {
      const rfqRef = String(req.params.rfq_ref);
      const rfq = getRfqRecord(rfqRef);
      if (!rfq) {
        throw new HttpError(404, `RFQ ${rfqRef} not found in mock database`);
      }

      const uploaded = (req.files as Express.Multer.File[] | undefined) ?? [];
      if (uploaded.length > 0) {
        for (const f of uploaded) {
          archiveReplyFile(rfqRef, f.path, f.originalname);
        }
      } else if (req.body && typeof req.body.content === "string") {
        const filename = path.basename(
          typeof req.body.filename === "string" && req.body.filename.trim()
            ? req.body.filename.trim()
            : `reply_${Date.now()}.txt`,
        );
        const tmpDir = path.join(
          RUNS_DIR,
          "uploads",
          crypto.randomBytes(4).toString("hex"),
        );
        fs.mkdirSync(tmpDir, { recursive: true });
        const tmpPath = path.join(tmpDir, filename);
        fs.writeFileSync(tmpPath, req.body.content, "utf-8");
        archiveReplyFile(rfqRef, tmpPath, filename);
      } else {
        throw new HttpError(
          400,
          "Upload quote files or provide { filename, content } to archive",
        );
      }

      const replies = getArchivedReplies(rfqRef);
      const updated = markQuotesReceived(
        rfqRef,
        replies.length,
        `Archived ${replies.length} supplier reply(s)`,
      );
      res.json({ rfq: updated, replies });
    } catch (err) {
      next(err);
    }
  },
);

app.post(
  "/api/rfqs/:rfq_ref/compare",
  async (req: Request, res: Response, next: NextFunction) => {
    try {
      const rfqRef = String(req.params.rfq_ref);
      const rfqRec = getRfqRecord(rfqRef);
      if (!rfqRec) {
        throw new HttpError(404, `RFQ ${rfqRef} not found in mock database`);
      }
      const replies = getArchivedReplies(rfqRef);
      if (replies.length === 0) {
        throw new HttpError(
          400,
          `No archived supplier replies for ${rfqRef}. Collect or add replies first.`,
        );
      }
      const rfqFile =
        rfqRec.rfq_file && fs.existsSync(rfqRec.rfq_file)
          ? rfqRec.rfq_file
          : path.join(ROOT, "data", "rfq", "rfq_email.txt");
      const files = [rfqFile, ...replies.map((r) => r.file_path)];
      const record = await runPipeline(files, { archiveQuotes: false });
      res.json({ ...record, archived_replies: replies });
    } catch (err) {
      next(err);
    }
  },
);

app.use((err: unknown, _req: Request, res: Response, _next: NextFunction) => {
  if (err instanceof HttpError) {
    res.status(err.status).json({ detail: err.message });
    return;
  }
  const message = err instanceof Error ? err.message : "Internal server error";
  res.status(500).json({ detail: message });
});

app.listen(PORT, HOST, () => {
  console.log(`Vendor Assistance listening on http://${HOST}:${PORT}`);
});
