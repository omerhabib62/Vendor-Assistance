"""FastAPI app. Run: uvicorn app.api:app --reload  -> http://localhost:8000

Every run is saved to runs/<run_id>.json as the audit trail: source file hashes,
raw model output, comparison result, and approval (who/when). Nothing is ever sent.

Status chain (app/mock_db.py):
REQUEST_RECEIVED -> RFQ_DRAFTED -> RFQ_SENT -> QUOTES_RECEIVED -> COMPARED -> PO_APPROVED
"""
from __future__ import annotations

import imaplib
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from app.engine.compare import compare
from app.export.xlsx import build_comparative_workbook
from app.extract import extractor
from app.extract.extractor import extract_quote, extract_rfq, sha256_file
from app.intake.collector import DEFAULT_RFQ, collect_quotes_from_sample
from app.intake.imap_reader import fetch_unread
from app.mock_db import (PIPELINE_STAGES, Approval, ComparisonSummary, MockDatabase, RFQRecord,
                         RFQStatus, StatusError)
from app.rfq.draft import create_draft, draft_path, mark_sent, save_draft

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
ARCHIVE = ROOT / "archive"
DB_PATH = None  # None = data/mock_db.json
SAMPLE = [ROOT / "data" / "rfq" / "rfq_email.txt",
          *sorted((ROOT / "data" / "quotes").iterdir())]

app = FastAPI(title="Vendor Assistance")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db() -> MockDatabase:
    return MockDatabase(DB_PATH)  # re-read each time so the CLI scripts and the server agree


@app.exception_handler(StatusError)
def _status_error(_request, exc: StatusError):
    return JSONResponse({"detail": str(exc)}, status_code=409)


def _tracked(db: MockDatabase, rfq_ref: str) -> RFQRecord | None:
    return next((r for r in db.list_rfqs() if rfq_ref in (r.rfq_id, r.reserved_rfq_id)), None)


def run_pipeline(files: list[Path], expected_rfq: str | None = None) -> dict:
    rfq_files = [f for f in files if f.name.lower().startswith("rfq")]
    quote_files = [f for f in files if f not in rfq_files]
    if len(rfq_files) != 1 or not quote_files:
        raise HTTPException(400, "Need exactly one file named rfq* and at least one quote file")

    log: list = []
    rfq = extract_rfq(rfq_files[0], log)
    if expected_rfq and rfq.rfq_ref != expected_rfq:
        raise HTTPException(400, f"RFQ file reads as {rfq.rfq_ref}, expected {expected_rfq}")
    # A tracked RFQ can only be compared once its quotes are in. Others are compared without status.
    tracked = _tracked(get_db(), rfq.rfq_ref)
    if tracked and tracked.status not in (RFQStatus.QUOTES_RECEIVED.value, RFQStatus.COMPARED.value):
        raise StatusError(f"{rfq.rfq_ref} is at {tracked.status}. Quotes must be collected "
                          "before comparing, and an approved RFQ is closed.")
    quotes, sources = [], []
    for f in quote_files:
        step_log: list = []
        q = extract_quote(f, rfq, step_log)
        quotes.append(q)
        sources.append({"file": f.name, "sha256": sha256_file(f), "supplier": q.supplier_name,
                        "extraction": q.model_dump(), "log": step_log})
    result = compare(rfq, quotes)

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    record = {
        "run_id": run_id, "created_at": _now(),
        "rfq": {"file": rfq_files[0].name, "sha256": sha256_file(rfq_files[0]), "parsed": rfq.model_dump(),
                "log": log},
        "sources": sources,
        "result": result.model_dump(),
        "approval": None,
        "pr_number": tracked.pr_number if tracked else None,
    }
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"{run_id}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    if tracked:
        po = result.draft_po
        get_db().set_compared(rfq.rfq_ref, ComparisonSummary(
            run_id=run_id, supplier=po.supplier if po else None, total=po.total if po else None,
            currency=result.currency))
    return record


@app.get("/")
def index():
    return FileResponse(ROOT / "app" / "static" / "index.html")


@app.post("/api/runs/sample")
def run_sample():
    return run_pipeline(SAMPLE)


@app.post("/api/runs/upload")
async def run_upload(files: list[UploadFile]):
    tmp = RUNS / "uploads" / uuid.uuid4().hex[:8]
    tmp.mkdir(parents=True)
    paths = []
    for uf in files:
        p = tmp / Path(uf.filename).name
        with p.open("wb") as out:
            shutil.copyfileobj(uf.file, out)
        paths.append(p)
    return run_pipeline(paths)


@app.post("/api/runs/imap")
def run_imap():
    """Stretch goal: pull unread mails from the test inbox, then run the same pipeline."""
    files = _fetch_mail(get_db())
    if not files:
        raise HTTPException(404, "No unread mails")
    return run_pipeline(files)


def _fetch_mail(db: MockDatabase) -> list[Path]:
    if not (os.getenv("IMAP_USER") and os.getenv("IMAP_PASSWORD")):
        raise HTTPException(400, "Set IMAP_USER and IMAP_PASSWORD first. Nothing was collected.")
    try:
        return fetch_unread(RUNS / "imap" / uuid.uuid4().hex[:8], archive_base=ARCHIVE, database=db)
    except (OSError, imaplib.IMAP4.error) as e:
        raise HTTPException(502, f"IMAP failed: {e}. Nothing was recorded.")


# ---------- Flow: one step per endpoint ----------
def _view(record: RFQRecord) -> dict:
    out = record.model_dump()
    out["draft_text"] = (draft_path(record).read_text(encoding="utf-8")
                         if record.draft_file and draft_path(record).exists() else None)
    out["has_sample_quotes"] = record.rfq_id == DEFAULT_RFQ
    return out


def _request(db: MockDatabase, pr_number: str) -> RFQRecord:
    record = db.get_request(pr_number)
    if not record:
        raise HTTPException(404, "Purchase request not found")
    return record


@app.get("/api/flow")
def flow():
    return {"stages": PIPELINE_STAGES, "mode": extractor.MODE,
            "requests": [_view(r) for r in get_db().list_rfqs()]}


@app.post("/api/flow/reset")
def flow_reset():
    get_db().reset()
    return flow()


@app.post("/api/flow/{pr_number}/draft")
def flow_draft(pr_number: str):
    db = get_db()
    _request(db, pr_number)
    return _view(create_draft(db, pr_number, archive_base=ARCHIVE))


class DraftText(BaseModel):
    text: str


@app.put("/api/flow/{pr_number}/draft")
def flow_save_draft(pr_number: str, body: DraftText):
    db = get_db()
    _request(db, pr_number)
    return _view(save_draft(db, pr_number, body.text))


@app.post("/api/flow/{pr_number}/sent")
def flow_sent(pr_number: str):
    """The officer confirms they sent the RFQ themselves. Nothing is sent here."""
    db = get_db()
    _request(db, pr_number)
    return _view(mark_sent(db, pr_number))


@app.post("/api/flow/{pr_number}/collect")
def flow_collect(pr_number: str, source: Literal["sample", "imap"] = "sample"):
    db = get_db()
    record = _request(db, pr_number)
    if not db.can_receive_quotes(record.rfq_id):
        raise StatusError(f"Cannot collect quotes while {pr_number} is at {record.status}")
    if source == "sample":
        if record.rfq_id != DEFAULT_RFQ:
            raise HTTPException(400, f"Sample quotes only answer {DEFAULT_RFQ}")
        collect_quotes_from_sample(archive_base=ARCHIVE, database=db, rfq_id=record.rfq_id)
    else:
        before = record.number_of_quotes_received
        _fetch_mail(db)
        if db.get_request(pr_number).number_of_quotes_received == before:
            raise HTTPException(404, f"No new quotes for {record.rfq_id}")
    return _view(db.get_request(pr_number))


@app.post("/api/flow/{pr_number}/compare")
def flow_compare(pr_number: str):
    record = _request(get_db(), pr_number)
    if record.status not in (RFQStatus.QUOTES_RECEIVED.value, RFQStatus.COMPARED.value):
        raise StatusError(f"Cannot compare while {pr_number} is at {record.status}")
    quotes = sorted((ROOT / q.file_path for q in record.quotes), key=lambda p: p.name)
    if extractor.MODE == "fixture":
        # fixtures are matched by file name, so refuse anything that is not really the sample file
        known = {sha256_file(p) for p in SAMPLE}
        if any(sha256_file(p) not in known for p in quotes):
            raise HTTPException(400, "Fixture mode can only read the sample quotes. "
                                     "Set EXTRACTION_MODE=gemini or llm.")
    return run_pipeline([draft_path(record), *quotes], expected_rfq=record.rfq_id)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    p = RUNS / f"{Path(run_id).name}.json"
    if not p.exists():
        raise HTTPException(404, "Run not found")
    return json.loads(p.read_text(encoding="utf-8"))


@app.get("/api/runs/{run_id}/export.xlsx")
def export_xlsx(run_id: str):
    record = get_run(run_id)
    ref = re.sub(r"[^A-Za-z0-9._-]+", "_", record["rfq"]["parsed"]["rfq_ref"])
    return Response(
        build_comparative_workbook(record),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="comparative-statement-{ref}.xlsx"'})


@app.post("/api/runs/{run_id}/approve")
def approve(run_id: str, approver: str = "Procurement Officer"):
    p = RUNS / f"{Path(run_id).name}.json"
    if not p.exists():
        raise HTTPException(404, "Run not found")
    record = json.loads(p.read_text(encoding="utf-8"))
    po = record["result"]["draft_po"]
    if po is None:
        raise HTTPException(400, "No eligible supplier, nothing to approve")
    if po["status"] == "APPROVED":
        return record
    approver = approver.strip() or "Procurement Officer"
    at = _now()
    if record.get("pr_number"):
        db = get_db()
        tracked = db.get_request(record["pr_number"])
        if not tracked or not tracked.comparison or tracked.comparison.run_id != record["run_id"]:
            raise StatusError("This run is not the current comparison. Run the comparison again.")
        db.set_po_approved(tracked.rfq_id, Approval(run_id=record["run_id"], approver=approver, at=at))
    po["status"] = "APPROVED"
    po["approved_at"] = at
    record["approval"] = {"by": approver, "at": at,
                          "note": "Approved in app. PO not sent; officer sends it manually."}
    p.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record
