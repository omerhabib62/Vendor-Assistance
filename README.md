# Vendor Assistance

Email-native procurement assistant. An RFQ and supplier quotes (email text or PDF) go in; a ranked comparative statement, error flags and a draft PO come out. A local open-weights model reads the documents; Python does all the calculation; a person approves. Nothing is sent automatically.

See `docs/SPEC.md` for how it works and `docs/DEMO.md` for the demo script.

## Run (Windows cmd)
```
cd vendor-assistance
python -m venv .venv
	.venv\Scripts\activate
pip install -r requirements.txt
pytest -q
```

### Without a model (fixture mode, ground-truth data)
```
set EXTRACTION_MODE=fixture
uvicorn app.api:app --reload
```
Open http://localhost:8000, keep PR-2026-101 selected and press the buttons in order: draft RFQ, mark as sent, collect sample quotes, compare, approve. **Reset demo data** starts over.

### With the local model
1. Install Ollama for Windows from ollama.com
2. Pull the model and check extraction against ground truth:
```
ollama pull gemma3:4b
set EXTRACTION_MODE=llm
python scripts\check_extraction.py
uvicorn app.api:app --reload
```
Change the model with `set MODEL=<ollama model name>`. Successful extractions are cached in `runs\cache\`.

### Gmail intake (optional)
Turn on IMAP for a test Gmail account and create an App Password. Then:
```
set IMAP_USER=yourtest@gmail.com
set IMAP_PASSWORD=<app password>
```
Send the RFQ with a subject starting with `RFQ`, then send the quotes. Then call `POST /api/runs/imap`.

## Layout
```
app/models.py              data contracts (model output schema + engine output)
app/extract/extractor.py   text/PDF -> validated JSON via Ollama; fixture + cache
app/engine/compare.py      compare(rfq, quotes) -> statement, flags, draft PO
app/intake/imap_reader.py  Gmail IMAP -> files (stretch)
app/api.py                 FastAPI endpoints + audit trail in runs/
app/static/index.html      the one screen
data/                      synthetic RFQ + 3 quotes + ground truth
schemas/                   JSON schemas the model must output
scripts/                   data generator, extraction check
tests/test_compare.py      engine tests
```

All sample data is synthetic; the organisations are fictional.
