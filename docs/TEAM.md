# Team plan - Vendor Assistance (freeze 17:30, submit 18:15 PKT)

Rule: touch ONLY your files. Branch = your role name. Role 4 merges. No AI attribution in commits.
Run: python scripts\check_extraction.py, then uvicorn app.api:app --reload -> http://localhost:8000

| Role | Name | Your files | Done when |
|---|---|---|---|
| 1 Dept outbox | ______ | scripts\seed_inbox.py, data\ | Script sends RFQ + 3 quotes (01 body, 02/03 PDF attachments) to test Gmail |
| 2 Email connector | ______ | app\intake\imap_reader.py, /api/runs/imap | POST /api/runs/imap returns run with 3 suppliers |
| 3 Extraction | ______ | app\extract\extractor.py, scripts\check_extraction.py | check passes + 04_bismillah extracts |
| 4 Engine + merge | ______ | app\engine\, app\models.py, tests\ | pytest green, 04 test added |
| 5 Screen + PO | ______ | app\static\index.html | "Check inbox" button + PO email draft with Copy (never sends) |
| 6 Pitch | Omer | docs\, slides, video | 5 slides + 2-min video at 17:30 |

16:30 role 1 gives role 2 the test Gmail + App Password (in .env, never commit)
16:45 push branches, role 4 merges. IMAP not working -> demo uses folder upload
17:30 freeze, record. 18:15 submit.
