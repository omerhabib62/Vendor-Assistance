"""Email reader & collector for incoming RFQs and supplier quotes.

Suppliers reply to the RFQ by email (text or PDF attachment).
This module picks up replies, archives them under archive/<rfq_id>/ (e.g. archive/RFQ-SWH-2026-014/),
and updates the mock database: status -> QUOTES_RECEIVED, number of quotes received.

Pipeline flow:
REQUEST_RECEIVED → RFQ_DRAFTED → RFQ_SENT → QUOTES_RECEIVED → COMPARED → PO_APPROVED
"""
from __future__ import annotations

import email
import email.header
import imaplib
import os
import re
import shutil
from email.message import Message
from pathlib import Path
from typing import List, Optional

from app.mock_db import QuoteRecord, RFQStatus, db as default_db

ROOT = Path(__file__).resolve().parent.parent.parent
ARCHIVE_DIR = ROOT / "archive"
DEFAULT_RFQ = "RFQ-SWH-2026-014"
RFQ_PATTERN = re.compile(r"(RFQ-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)", re.IGNORECASE)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:80]


def _extract_rfq(text: str, default: str = DEFAULT_RFQ) -> str:
    if not text:
        return default
    m = RFQ_PATTERN.search(text)
    return m.group(1).upper() if m else default


def _body_text(msg: Message) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    return ""


def fetch_unread(out_dir: Path, archive_base: Optional[Path] = None, database=None) -> list[Path]:
    """Save each unread mail as <n>_<subject>.txt plus its PDF attachments. Returns saved paths.
    Marks fetched mails as read. RFQ detection: subject starting with 'RFQ' -> file named rfq_*.
    Also archives supplier replies under archive/<rfq_id>/ and updates the mock database:
    status -> QUOTES_RECEIVED, number of quotes received.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    base_archive = Path(archive_base) if archive_base else ARCHIVE_DIR
    mock_db = database or default_db

    saved: list[Path] = []
    quotes_by_rfq: dict[str, list[QuoteRecord]] = {}

    box = imaplib.IMAP4_SSL(os.getenv("IMAP_HOST", "imap.gmail.com"))
    box.login(os.environ["IMAP_USER"], os.environ["IMAP_PASSWORD"])
    try:
        box.select("INBOX")
        _, data = box.search(None, "UNSEEN")
        unseen = data[0].split()
        for n, num in enumerate(unseen, start=1):
            _, msg_data = box.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])
            subject = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
            is_rfq_broadcast = subject.upper().startswith("RFQ") and not subject.upper().startswith("RE: RFQ")
            prefix = "rfq_" if is_rfq_broadcast else f"{n:02d}_"
            sender = msg.get("From", "")
            body = _body_text(msg)

            # Detect RFQ number
            rfq_ref = _extract_rfq(subject)
            if rfq_ref == DEFAULT_RFQ and body:
                rfq_ref = _extract_rfq(body, default=DEFAULT_RFQ)

            header = f"From: {sender}\nDate: {msg.get('Date')}\nSubject: {subject}\n\n"
            pdfs = [part for part in msg.walk()
                    if (part.get_filename() or "").lower().endswith(".pdf")]

            # Target directory in archive
            rfq_archive = base_archive / rfq_ref
            rfq_archive.mkdir(parents=True, exist_ok=True)

            if rfq_ref not in quotes_by_rfq and not is_rfq_broadcast:
                quotes_by_rfq[rfq_ref] = []

            if pdfs:  # quote is in the PDF; body is just a cover note
                for part in pdfs:
                    fname = f"{prefix}{_safe(part.get_filename())}"
                    ap = out_dir / fname
                    content = part.get_payload(decode=True) or b""
                    ap.write_bytes(content)
                    saved.append(ap)

                    # Archive copy
                    arch_p = rfq_archive / fname
                    arch_p.write_bytes(content)

                    try:
                        arch_rel = str(arch_p.relative_to(ROOT))
                    except ValueError:
                        arch_rel = str(arch_p)

                    if not is_rfq_broadcast:
                        quotes_by_rfq[rfq_ref].append(QuoteRecord(
                            filename=fname,
                            file_path=arch_rel,
                            file_type="pdf",
                            supplier_name=sender,
                            size_bytes=len(content),
                        ))
            else:
                fname = f"{prefix}{_safe(subject)}.txt"
                p = out_dir / fname
                full_text = header + body
                p.write_text(full_text, encoding="utf-8")
                saved.append(p)

                # Archive copy
                arch_p = rfq_archive / fname
                arch_p.write_text(full_text, encoding="utf-8")

                try:
                    arch_rel = str(arch_p.relative_to(ROOT))
                except ValueError:
                    arch_rel = str(arch_p)

                if not is_rfq_broadcast:
                    quotes_by_rfq[rfq_ref].append(QuoteRecord(
                        filename=fname,
                        file_path=arch_rel,
                        file_type="text",
                        supplier_name=sender,
                        size_bytes=len(full_text.encode("utf-8")),
                    ))

            box.store(num, "+FLAGS", "\\Seen")

        # Update mock database for collected quotes
        for rfq_id, q_list in quotes_by_rfq.items():
            mock_db.update_status(
                rfq_id=rfq_id,
                status=RFQStatus.QUOTES_RECEIVED,
                quotes_received=len(q_list),
                new_quotes=q_list,
            )

    finally:
        box.logout()
    return saved
