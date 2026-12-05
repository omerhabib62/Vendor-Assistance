"""Text in -> validated QuoteExtraction / Rfq out.

Modes (env EXTRACTION_MODE):
  llm      - call local Ollama model, validate with pydantic, 1 retry with the error fed back (default)
  gemini   - call Gemini API (needs GEMINI_API_KEY); same validation + retry. Data leaves the machine.
  fixture  - return data/expected/*.json for the sample files (demo fallback, no model needed)
Successful llm outputs are cached in runs/cache/<sha256>.json so a re-run of the same file is instant.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import httpx
import pdfplumber
from pydantic import BaseModel, ValidationError

from app.models import QuoteExtraction, Rfq

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "runs" / "cache"
EXPECTED = ROOT / "data" / "expected"

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODE = os.getenv("EXTRACTION_MODE", "llm")
MODEL = os.getenv("MODEL", "gemini-3.6-flash" if MODE == "gemini" else "gemma3:4b")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TIMEOUT = float(os.getenv("LLM_TIMEOUT", "300"))

FIXTURES = {  # sample file stem prefix -> ground-truth json
    "rfq": "rfq.json", "01_": "01_alnoor.json", "02_": "02_medline.json", "03_": "03_crescent.json",
}


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        with pdfplumber.open(path) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages)
    return path.read_text(encoding="utf-8", errors="replace")


QUOTE_PROMPT = """You extract data from a supplier quotation for a procurement officer.
Return ONLY JSON matching the schema. Rules:
- Copy values exactly as written. NEVER calculate, correct or fill in numbers.
- line_total and stated_total: the amounts printed in the quote, even if they look wrong.
- Numbers as plain numbers without commas or currency symbols (2,450 -> 2450).
- Any field not present in the quote: null. Do not guess payment or delivery terms.
- rfq_item_no: the S.No of the RFQ item this line answers, using the RFQ item list below; null if unsure.
- currency: ISO code (Rs., PKR, rupees -> "PKR").
- quote_date as YYYY-MM-DD.

RFQ items:
{rfq_items}

Quotation text:
<<<
{text}
>>>"""

RFQ_PROMPT = """You extract a Request for Quotation (RFQ) for a procurement officer.
Return ONLY JSON matching the schema. Copy values exactly; never invent. Numbers without commas.
rfq_date as YYYY-MM-DD. buyer = the organisation issuing the RFQ.

RFQ text:
<<<
{text}
>>>"""


def _ollama(prompt: str, schema: dict) -> str:
    r = httpx.post(f"{OLLAMA_URL}/api/chat", timeout=TIMEOUT, json={
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "format": schema,            # Ollama structured outputs: constrains output to this JSON schema
        "stream": False,
        "options": {"temperature": 0},
    })
    r.raise_for_status()
    return r.json()["message"]["content"]


def _gemini(prompt: str, schema: dict) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY first")
    def post(cfg):
        return httpx.post(GEMINI_URL.format(model=MODEL), timeout=TIMEOUT,
                          headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                          json={"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                                "generationConfig": cfg})
    cfg = {"temperature": 0, "responseMimeType": "application/json", "responseJsonSchema": schema}
    r = post(cfg)
    if r.status_code == 400 and "schema" in r.text.lower():
        # schema keyword not accepted: fall back to plain JSON mode + schema in the prompt;
        # pydantic still validates the result.
        cfg.pop("responseJsonSchema")
        prompt += "\n\nJSON schema to follow:\n" + json.dumps(schema)
        r = post(cfg)
    if r.status_code >= 400:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:500]}")
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _call(prompt: str, schema: dict) -> str:
    return _gemini(prompt, schema) if MODE == "gemini" else _ollama(prompt, schema)


def _extract(text: str, prompt: str, model_cls: type[BaseModel], log: list) -> BaseModel:
    schema = model_cls.model_json_schema()
    key = hashlib.sha256((MODEL + model_cls.__name__ + prompt).encode()).hexdigest()
    cached = CACHE / f"{key}.json"
    if cached.exists():
        log.append({"step": "cache_hit", "key": key})
        return model_cls.model_validate_json(cached.read_text(encoding="utf-8"))

    raw = _call(prompt, schema)
    log.append({"step": "llm_attempt_1", "model": MODEL, "raw": raw})
    try:
        obj = model_cls.model_validate_json(raw)
    except ValidationError as e:
        retry = (prompt + "\n\nYour previous answer was invalid:\n" + raw +
                 "\n\nValidation errors:\n" + str(e) + "\n\nReturn corrected JSON only.")
        raw = _call(retry, schema)
        log.append({"step": "llm_attempt_2", "model": MODEL, "raw": raw})
        obj = model_cls.model_validate_json(raw)  # second failure raises -> shown to user
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(obj.model_dump_json(indent=2), encoding="utf-8")
    return obj


def _fixture(path: Path, model_cls):
    for prefix, name in FIXTURES.items():
        if path.name.lower().startswith(prefix):
            return model_cls.model_validate_json((EXPECTED / name).read_text(encoding="utf-8"))
    raise ValueError(f"No fixture for {path.name}; use EXTRACTION_MODE=llm")


def extract_rfq(path: Path, log: list) -> Rfq:
    if MODE == "fixture":
        log.append({"step": "fixture", "file": path.name})
        return _fixture(path, Rfq)
    return _extract(read_text(path), RFQ_PROMPT.format(text=read_text(path)), Rfq, log)


def extract_quote(path: Path, rfq: Rfq, log: list) -> QuoteExtraction:
    if MODE == "fixture":
        log.append({"step": "fixture", "file": path.name})
        return _fixture(path, QuoteExtraction)
    items = "\n".join(f"{i.item_no}. {i.description} ({i.unit}) qty {i.quantity:g}" for i in rfq.items)
    text = read_text(path)
    q = _extract(text, QUOTE_PROMPT.format(rfq_items=items, text=text), QuoteExtraction, log)
    if q.supplier_name.isupper():  # ALL-CAPS letterhead -> readable name for the screen
        q = q.model_copy(update={"supplier_name": q.supplier_name.title()})
    return q


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump_schemas(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "quote.schema.json").write_text(json.dumps(QuoteExtraction.model_json_schema(), indent=2))
    (out_dir / "rfq.schema.json").write_text(json.dumps(Rfq.model_json_schema(), indent=2))
