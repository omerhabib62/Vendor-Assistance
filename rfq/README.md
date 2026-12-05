# RFQ Step 2: Purchase request to RFQ email draft

Turns an Approved purchase request into an RFQ email draft. A person reviews and sends it.

## Run
    python create_rfq.py                      # first Approved request
    python create_rfq.py --pr PR-2026-087     # specific request
    python create_rfq.py --mark-sent RFQ-2026-015
    python create_rfq.py --reset-mock         # restore data/mock_db.json from the seed

## Files
- data/rfq/rfq_email.txt   email template ({{placeholders}})
- data/mock_db.json        mock database (replace load_db/save_db later)
- data/mock_db.seed.json   pristine copy of the mock data
- data/rfq/drafts/         generated drafts (git-ignored)

## Status flow
Purchase request: Approved -> RFQ drafted -> RFQ sent
RFQ:              Draft -> Sent

## Web demo
Open web/index.html in a browser to try the RFQ_DRAFTED -> RFQ_SENT step with mock data.
