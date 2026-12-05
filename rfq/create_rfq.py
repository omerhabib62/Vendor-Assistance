"""Step 2: turn an approved purchase request into an RFQ email DRAFT.

Usage:
  python create_rfq.py                    # first Approved request
  python create_rfq.py --pr PR-2026-087   # a specific request
  python create_rfq.py --mark-sent RFQ-2026-015   # after a person has sent it
  python create_rfq.py --reset-mock       # restore the mock database

The email is only written to a file. A person reviews and sends it.
"""
import argparse, json, re, shutil, sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
DB_PATH = ROOT / "data" / "mock_db.json"          # swap for real DB later
SEED_PATH = ROOT / "data" / "mock_db.seed.json"   # pristine copy for --reset-mock
TEMPLATE = ROOT / "data" / "rfq" / "rfq_email.txt"
DRAFTS = ROOT / "data" / "rfq" / "drafts"
DEADLINE_DAYS, VALIDITY_DAYS = 7, 30

def load_db():  return json.loads(DB_PATH.read_text(encoding="utf-8"))
def save_db(db): DB_PATH.write_text(json.dumps(db, indent=2), encoding="utf-8")

def next_rfq_number(db, today):
    nums = [int(r["rfq_number"].split("-")[-1]) for r in db["rfqs"]]
    return f"RFQ-{today.year}-{max(nums, default=0) + 1:03d}"

def items_table(items):
    rows = [f"{'#':<3}{'Description':<46}{'Unit':<8}{'Qty':>5}", "-" * 62]
    for i, it in enumerate(items, 1):
        rows.append(f"{i:<3}{it['description'][:44]:<46}{it['unit']:<8}{it['quantity']:>5}")
    return "\n".join(rows)

def fmt_date(d): return d.strftime("%d %b %Y")

def create_draft(db, pr_number, today):
    prs = db["purchase_requests"]
    pr = next((p for p in prs if p["pr_number"] == pr_number), None) if pr_number \
         else next((p for p in prs if p["status"] == "Approved"), None)
    if not pr:
        sys.exit("No approved purchase request found.")
    if pr["status"] != "Approved":
        sys.exit(f"{pr['pr_number']} is '{pr['status']}', not Approved. No RFQ created.")

    suppliers = [s for s in db["suppliers"] if s["active"] and s["category"] == pr["category"]]
    if not suppliers:
        sys.exit(f"No active suppliers for category {pr['category']}.")

    co, rfq_no = db["company"], next_rfq_number(db, today)
    values = {
        "supplier_emails": ", ".join(s["email"] for s in suppliers),
        "rfq_number": rfq_no,
        "subject_items": ", ".join(i["description"].split(" (")[0] for i in pr["items"])[:70],
        "buyer_company": co["name"], "rfq_date": fmt_date(today),
        "department": pr["department"], "pr_number": pr["pr_number"],
        "currency": pr["currency"], "deadline": fmt_date(today + timedelta(days=DEADLINE_DAYS)),
        "items_table": items_table(pr["items"]),
        "delivery_location": co["delivery_location"], "validity_days": VALIDITY_DAYS,
        "sender_name": co["sender_name"], "sender_title": co["sender_title"],
        "sender_email": co["sender_email"], "sender_phone": co["sender_phone"],
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", str(v))
    left = re.findall(r"\{\{\w+\}\}", text)
    if left:
        sys.exit(f"Template has unfilled placeholders: {left}")

    DRAFTS.mkdir(parents=True, exist_ok=True)
    out = DRAFTS / f"{rfq_no}.txt"
    out.write_text(text, encoding="utf-8")

    # Update the database
    db["rfqs"].append({"rfq_number": rfq_no, "pr_number": pr["pr_number"],
                       "status": "Draft", "date": today.isoformat(),
                       "suppliers": [s["id"] for s in suppliers]})
    pr["status"] = "RFQ drafted"
    save_db(db)
    print(f"Draft saved: {out}\n{pr['pr_number']} -> 'RFQ drafted' | {rfq_no} -> 'Draft'\n")
    print(text)

def mark_sent(db, rfq_no):
    rfq = next((r for r in db["rfqs"] if r["rfq_number"] == rfq_no), None)
    if not rfq: sys.exit(f"{rfq_no} not found.")
    rfq["status"] = "Sent"
    for p in db["purchase_requests"]:
        if p["pr_number"] == rfq["pr_number"]:
            p["status"] = "RFQ sent"
    save_db(db)
    print(f"{rfq_no} marked Sent; {rfq['pr_number']} -> 'RFQ sent'")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pr"); ap.add_argument("--mark-sent"); ap.add_argument("--date"); ap.add_argument("--reset-mock", action="store_true")
    a = ap.parse_args()
    if a.reset_mock:
        shutil.copy(SEED_PATH, DB_PATH); print("Mock database reset."); sys.exit(0)
    today = date.fromisoformat(a.date) if a.date else date.today()
    db = load_db()
    mark_sent(db, a.mark_sent) if a.mark_sent else create_draft(db, a.pr, today)
