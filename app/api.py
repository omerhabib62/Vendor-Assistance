"""FastAPI app. Run: uvicorn app.api:app --reload  -> http://localhost:8000

Every run is saved to runs/<run_id>.json as the audit trail: source file hashes,
raw model output, comparison result, and approval (who/when). Nothing is ever sent.
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from app.engine.compare import compare
from app.export.xlsx import build_comparative_workbook
from app.extract.extractor import extract_quote, extract_rfq, sha256_file

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
SAMPLE = [ROOT / "data" / "rfq" / "rfq_email.txt",
          *sorted((ROOT / "data" / "quotes").iterdir())]

app = FastAPI(title="Vendor Assistance")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_pipeline(files: list[Path]) -> dict:
    rfq_files = [f for f in files if f.name.lower().startswith("rfq")]
    quote_files = [f for f in files if f not in rfq_files]
    if len(rfq_files) != 1 or not quote_files:
        raise HTTPException(400, "Need exactly one file named rfq* and at least one quote file")

    log: list = []
    rfq = extract_rfq(rfq_files[0], log)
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
    }
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"{run_id}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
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
    from app.intake.imap_reader import fetch_unread
    folder = RUNS / "imap" / uuid.uuid4().hex[:8]
    files = fetch_unread(folder)
    if not files:
        raise HTTPException(404, "No unread mails")
    return run_pipeline(files)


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
    po["status"] = "APPROVED"
    po["approved_at"] = _now()
    record["approval"] = {"by": approver, "at": po["approved_at"],
                          "note": "Approved in app. PO not sent; officer sends it manually."}
    p.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record
