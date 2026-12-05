"""Quote collector logic for Step 3a.

Suppliers reply to the RFQ by email (text or PDF attachment).
This module picks up the replies, saves them in the archive under the RFQ number
(e.g. archive/RFQ-SWH-2026-014/), and updates the mock database:
status -> QUOTES_RECEIVED, number of quotes received.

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
from typing import Any, Dict, List, Optional, Tuple

from app.mock_db import MockDatabase, QuoteRecord, RFQStatus, db as default_db

ROOT = Path(__file__).resolve().parent.parent.parent
ARCHIVE_DIR = ROOT / "archive"
DEFAULT_RFQ = "RFQ-SWH-2026-014"
RFQ_PATTERN = re.compile(r"(RFQ-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)", re.IGNORECASE)


def extract_rfq_ref(text: str, default: str = DEFAULT_RFQ) -> str:
    """Extract RFQ reference (e.g. RFQ-SWH-2026-014) from text/subject."""
    if not text:
        return default
    m = RFQ_PATTERN.search(text)
    if m:
        return m.group(1).upper()
    return default


def safe_filename(name: str) -> str:
    """Sanitize filename."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:80]


def get_body_text(msg: Message) -> str:
    """Extract plain text body from email message."""
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
    return ""


def save_quote_to_archive(
    source_bytes: bytes,
    filename: str,
    rfq_id: str,
    file_type: str,
    supplier_name: Optional[str] = None,
    archive_base: Optional[Path] = None,
) -> Tuple[Path, QuoteRecord]:
    """Save quote file into archive/<rfq_id>/ and return path + QuoteRecord."""
    base = Path(archive_base) if archive_base else ARCHIVE_DIR
    target_dir = base / rfq_id
    target_dir.mkdir(parents=True, exist_ok=True)

    clean_name = safe_filename(filename)
    dest_path = target_dir / clean_name
    dest_path.write_bytes(source_bytes)

    try:
        rel_path = str(dest_path.relative_to(ROOT))
    except ValueError:
        rel_path = str(dest_path)

    record = QuoteRecord(
        filename=clean_name,
        file_path=rel_path,
        file_type=file_type,
        supplier_name=supplier_name,
        size_bytes=len(source_bytes),
    )
    return dest_path, record


def collect_quotes_from_sample(
    sample_dir: Optional[Path] = None,
    archive_base: Optional[Path] = None,
    database: Optional[MockDatabase] = None,
    rfq_id: str = DEFAULT_RFQ,
) -> Dict[str, Any]:
    """Collect quotes from sample data (data/quotes/) for offline demo / testing.
    Picks up replies (text and PDF), saves to archive/<rfq_id>/, and updates mock DB.
    """
    s_dir = Path(sample_dir) if sample_dir else ROOT / "data" / "quotes"
    db_inst = database or default_db

    if not s_dir.exists():
        raise FileNotFoundError(f"Sample directory not found: {s_dir}")

    saved_records: List[QuoteRecord] = []
    saved_paths: List[Path] = []

    files = sorted(s_dir.iterdir())
    for f in files:
        if f.is_dir() or f.name.startswith("."):
            continue

        data = f.read_bytes()
        file_type = "pdf" if f.suffix.lower() == ".pdf" else "text"

        # Try to infer supplier or rfq from text files
        supplier = None
        if file_type == "text":
            try:
                content = data.decode("utf-8", errors="replace")
                rfq_found = extract_rfq_ref(content, default="")
                if rfq_found:
                    rfq_id = rfq_found
                for line in content.splitlines()[:5]:
                    if line.lower().startswith("from:"):
                        supplier = line.split(":", 1)[1].strip()
                        break
            except Exception:
                pass

        path, rec = save_quote_to_archive(
            source_bytes=data,
            filename=f.name,
            rfq_id=rfq_id,
            file_type=file_type,
            supplier_name=supplier,
            archive_base=archive_base,
        )
        saved_paths.append(path)
        saved_records.append(rec)

    # Update the mock database: status -> QUOTES_RECEIVED, number of quotes received
    updated_rfq = db_inst.update_status(
        rfq_id=rfq_id,
        status=RFQStatus.QUOTES_RECEIVED,
        quotes_received=len(saved_records),
        new_quotes=saved_records,
    )

    return {
        "rfq_id": rfq_id,
        "status": updated_rfq.status,
        "number_of_quotes_received": updated_rfq.number_of_quotes_received,
        "archive_directory": str((archive_base or ARCHIVE_DIR) / rfq_id),
        "collected_files": [str(p) for p in saved_paths],
    }


def collect_quotes_from_imap(
    archive_base: Optional[Path] = None,
    database: Optional[MockDatabase] = None,
    host: Optional[str] = None,
    user: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Connect to IMAP inbox, pull unread replies (text or PDF attachment),
    save them in archive under the RFQ number, and update mock database:
    status -> QUOTES_RECEIVED, number of quotes received.
    """
    imap_host = host or os.getenv("IMAP_HOST", "imap.gmail.com")
    imap_user = user or os.environ.get("IMAP_USER")
    imap_pass = password or os.environ.get("IMAP_PASSWORD")

    if not imap_user or not imap_pass:
        raise ValueError("IMAP_USER and IMAP_PASSWORD environment variables are required for IMAP collection")

    db_inst = database or default_db
    base = Path(archive_base) if archive_base else ARCHIVE_DIR

    box = imaplib.IMAP4_SSL(imap_host)
    box.login(imap_user, imap_pass)

    collected_by_rfq: Dict[str, List[QuoteRecord]] = {}
    saved_paths: List[Path] = []

    try:
        box.select("INBOX")
        _, data = box.search(None, "UNSEEN")
        unseen_ids = data[0].split()

        for n, num in enumerate(unseen_ids, start=1):
            _, msg_data = box.fetch(num, "(RFC822)")
            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            subject_raw = msg.get("Subject", "")
            decoded_subject = str(email.header.make_header(email.header.decode_header(subject_raw)))
            sender = msg.get("From", "")

            # Detect RFQ reference from subject or body
            body = get_body_text(msg)
            rfq_ref = extract_rfq_ref(decoded_subject)
            if rfq_ref == DEFAULT_RFQ and body:
                rfq_ref = extract_rfq_ref(body, default=DEFAULT_RFQ)

            if rfq_ref not in collected_by_rfq:
                collected_by_rfq[rfq_ref] = []

            # Check for PDF attachments
            pdfs = [
                part for part in msg.walk()
                if (part.get_filename() or "").lower().endswith(".pdf")
            ]

            prefix = f"{n:02d}_"
            if pdfs:
                for part in pdfs:
                    fname = f"{prefix}{safe_filename(part.get_filename())}"
                    pdf_bytes = part.get_payload(decode=True) or b""
                    path, rec = save_quote_to_archive(
                        source_bytes=pdf_bytes,
                        filename=fname,
                        rfq_id=rfq_ref,
                        file_type="pdf",
                        supplier_name=sender,
                        archive_base=base,
                    )
                    saved_paths.append(path)
                    collected_by_rfq[rfq_ref].append(rec)
            else:
                # Text email reply
                fname = f"{prefix}{safe_filename(decoded_subject)}.txt"
                header_text = f"From: {sender}\nDate: {msg.get('Date')}\nSubject: {decoded_subject}\n\n"
                full_text = header_text + body
                text_bytes = full_text.encode("utf-8")
                path, rec = save_quote_to_archive(
                    source_bytes=text_bytes,
                    filename=fname,
                    rfq_id=rfq_ref,
                    file_type="text",
                    supplier_name=sender,
                    archive_base=base,
                )
                saved_paths.append(path)
                collected_by_rfq[rfq_ref].append(rec)

            box.store(num, "+FLAGS", "\\Seen")
    finally:
        box.logout()

    # Update database for each affected RFQ
    results = {}
    for rfq_ref, recs in collected_by_rfq.items():
        updated = db_inst.update_status(
            rfq_id=rfq_ref,
            status=RFQStatus.QUOTES_RECEIVED,
            quotes_received=len(recs),
            new_quotes=recs,
        )
        results[rfq_ref] = {
            "rfq_id": rfq_ref,
            "status": updated.status,
            "number_of_quotes_received": updated.number_of_quotes_received,
            "archive_directory": str(base / rfq_ref),
            "quotes": [q.model_dump() for q in updated.quotes],
        }

    return {
        "status": "success",
        "total_emails_processed": len(unseen_ids),
        "total_files_archived": len(saved_paths),
        "rfqs": results,
    }
