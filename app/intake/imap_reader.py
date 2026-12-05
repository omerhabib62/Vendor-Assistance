"""STRETCH GOAL - only wire this in if the core demo is done by hour 3.

Pull unread mails from a test Gmail inbox over IMAP and save body text + PDF attachments
into a folder, which then goes through the same folder pipeline.
Gmail needs IMAP on and an App Password (Google Account > Security > App passwords).
Env: IMAP_HOST (default imap.gmail.com), IMAP_USER, IMAP_PASSWORD.
"""
from __future__ import annotations

import email
import email.header
import imaplib
import os
import re
from email.message import Message
from pathlib import Path


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:80]


def _body_text(msg: Message) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    return ""


def fetch_unread(out_dir: Path) -> list[Path]:
    """Save each unread mail as <n>_<subject>.txt plus its PDF attachments. Returns saved paths.
    Marks fetched mails as read. RFQ detection: subject starting with 'RFQ' -> file named rfq_*."""
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    box = imaplib.IMAP4_SSL(os.getenv("IMAP_HOST", "imap.gmail.com"))
    box.login(os.environ["IMAP_USER"], os.environ["IMAP_PASSWORD"])
    try:
        box.select("INBOX")
        _, data = box.search(None, "UNSEEN")
        for n, num in enumerate(data[0].split(), start=1):
            _, msg_data = box.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])
            subject = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
            prefix = "rfq" if subject.upper().startswith("RFQ") else f"{n:02d}_"
            header = f"From: {msg.get('From')}\nDate: {msg.get('Date')}\nSubject: {subject}\n\n"
            pdfs = [part for part in msg.walk()
                    if (part.get_filename() or "").lower().endswith(".pdf")]
            if pdfs:  # quote is in the PDF; body is just a cover note
                for part in pdfs:
                    ap = out_dir / f"{prefix}{_safe(part.get_filename())}"
                    ap.write_bytes(part.get_payload(decode=True))
                    saved.append(ap)
            else:
                p = out_dir / f"{prefix}{_safe(subject)}.txt"
                p.write_text(header + _body_text(msg), encoding="utf-8")
                saved.append(p)
            box.store(num, "+FLAGS", "\\Seen")
    finally:
        box.logout()
    return saved
