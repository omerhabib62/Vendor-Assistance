"""Turn an approved purchase request into an RFQ email DRAFT.

The email is only written to archive/<rfq_id>/rfq_email.txt. A person reviews it, sends it from
their own mail app, then marks it sent here. Nothing in this module sends anything.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from app.mock_db import ROOT, MockDatabase, RFQRecord, RFQStatus, StatusError, _now, check_transition

TEMPLATE = ROOT / "data" / "templates" / "rfq_email.txt"
ARCHIVE_DIR = ROOT / "archive"
DEADLINE_DAYS, VALIDITY_DAYS = 7, 30


def _request(db: MockDatabase, pr_number: str) -> RFQRecord:
    record = db.get_request(pr_number)
    if not record:
        raise StatusError(f"Unknown purchase request {pr_number}")
    return record


def draft_path(record: RFQRecord) -> Path:
    p = Path(record.draft_file)
    return p if p.is_absolute() else ROOT / p


def next_rfq_id(db: MockDatabase, record: RFQRecord, today: date) -> str:
    if record.reserved_rfq_id:
        return record.reserved_rfq_id
    company = db.state.company
    used = [company.get("last_rfq_number", 0)]
    used += [int(x.rsplit("-", 1)[1]) for r in db.list_rfqs()
             for x in (r.rfq_id, r.reserved_rfq_id) if x]
    return f"{company['rfq_prefix']}-{today.year}-{max(used) + 1:03d}"


def items_table(record: RFQRecord) -> str:
    width = max([len(i.description) for i in record.items] + [4])
    rows = [f"S.No | {'Item':<{width}} | {'Unit':<12} | Qty"]
    rows += [f"{n:<4} | {i.description:<{width}} | {i.unit:<12} | {i.quantity:g}"
             for n, i in enumerate(record.items, 1)]
    return "\n".join(rows)


def create_draft(db: MockDatabase, pr_number: str, today: Optional[date] = None,
                 archive_base: Optional[Path] = None) -> RFQRecord:
    record = _request(db, pr_number)
    check_transition(record.status, RFQStatus.RFQ_DRAFTED.value)
    if not record.approved:
        raise StatusError(f"{pr_number} is not approved. No RFQ created.")
    suppliers = [s for s in db.state.suppliers if s.active and s.category == record.category]
    if not suppliers:
        raise StatusError(f"No active suppliers for category {record.category}")

    today = today or date.today()
    company = db.state.company
    rfq_id = next_rfq_id(db, record, today)
    values = {
        **company,
        "buyer_company": company["name"],
        "supplier_emails": ", ".join(s.email for s in suppliers),
        "rfq_number": rfq_id, "title": record.title,
        "rfq_date": today.strftime("%d-%m-%Y"),
        "deadline": (today + timedelta(days=DEADLINE_DAYS)).strftime("%d-%m-%Y"),
        "department": record.department, "pr_number": record.pr_number,
        "currency": record.currency, "items_table": items_table(record),
        "validity_days": VALIDITY_DAYS,
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    left = re.findall(r"\{\{\w+\}\}", text)
    if left:
        raise StatusError(f"Template has unfilled placeholders: {left}")

    out = Path(archive_base or ARCHIVE_DIR) / rfq_id / "rfq_email.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    record.rfq_id = rfq_id
    record.draft_file = str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out)
    return db.advance(record, RFQStatus.RFQ_DRAFTED, f"{rfq_id} drafted")


def save_draft(db: MockDatabase, pr_number: str, text: str) -> RFQRecord:
    record = _request(db, pr_number)
    if record.status != RFQStatus.RFQ_DRAFTED.value:
        raise StatusError("The draft can only be edited before it is marked sent")
    draft_path(record).write_text(text, encoding="utf-8")
    return record


def mark_sent(db: MockDatabase, pr_number: str) -> RFQRecord:
    """Record that a person has sent the RFQ themselves."""
    record = _request(db, pr_number)
    check_transition(record.status, RFQStatus.RFQ_SENT.value)
    record.sent_at = _now()
    return db.advance(record, RFQStatus.RFQ_SENT, f"{record.rfq_id} marked sent by the officer")
