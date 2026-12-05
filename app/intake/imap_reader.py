"""Email Collector (Step 1): read unread mails from a test Gmail inbox and save them as files.

What it does, in plain words
----------------------------
1. Logs in to Gmail over IMAP with SSL, using a Gmail App Password (never your normal password).
2. Looks for UNREAD mails in the INBOX.
3. For every mail it saves a .txt file (From, Date, Subject + body) and any PDF attachments,
   inside a folder named after today's date:  <out_dir>/<YYYY-MM-DD>/
4. Only AFTER everything for that mail was saved, it marks the mail as read.
   If saving fails, the mail stays unread so it is picked up again on the next run.
5. Returns the list of files for the rest of the app (app/api.py) to process.

This module only READS mail. It never sends, deletes or moves anything.

Settings (from environment variables, or from the .env file in the project root):
  IMAP_USER      the test Gmail address
  IMAP_PASSWORD  the Gmail App Password (spaces are ignored)
  IMAP_HOST      optional, default imap.gmail.com

File names (so app/api.py can tell the files apart):
  email_001.txt                  a normal mail (e.g. a supplier reply)
  email_002_quote.pdf            a PDF attached to mail number 2 (same number as its .txt)
  rfq_email_003.txt              a mail whose subject starts with "RFQ" -> name starts with "rfq"
  app/api.py treats the one file whose name starts with "rfq" as the RFQ; all others are quotes.
"""
from __future__ import annotations

import email
import email.header
import imaplib
import logging
import os
import re
import ssl
from datetime import date
from email.message import Message
from html.parser import HTMLParser
from pathlib import Path

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------
def _load_env() -> None:
    """Read IMAP_* settings from the .env file (if there is one) into os.environ.

    Real environment variables win over the file. Only IMAP_* keys are read, so this never
    touches the Gemini settings. A tiny reader is used so no extra package is needed.
    """
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key.startswith("IMAP_") and value and not os.environ.get(key):
            os.environ[key] = value


def _today() -> date:
    """Today's date (a separate function so tests can replace it)."""
    return date.today()


# --------------------------------------------------------------------------------------
# Reading one email
# --------------------------------------------------------------------------------------
def _one_line(text: str) -> str:
    """Collapse line breaks/extra spaces so a header value stays on one line."""
    return " ".join(str(text).split())


def _decode_header(value) -> str:
    """Turn an encoded header (e.g. '=?utf-8?q?...?=') into normal text. Never raises."""
    if not value:
        return ""
    try:
        return _one_line(email.header.make_header(email.header.decode_header(str(value))))
    except Exception:  # unknown charset / broken header: fall back to the raw text
        return _one_line(value)


class _HtmlToText(HTMLParser):
    """Very small HTML -> text converter, used only when a mail has no plain-text part."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _decode_payload(part: Message) -> str:
    """Decode the text of one MIME part. Unknown/bad charsets fall back to UTF-8."""
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    try:
        return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    except LookupError:  # charset name Python does not know
        return payload.decode("utf-8", errors="replace")


def _is_attachment(part: Message) -> bool:
    return bool(part.get_filename()) or "attachment" in str(part.get("Content-Disposition", "")).lower()


def _body_text(msg: Message) -> str:
    """Get the readable body. Prefers text/plain; falls back to text/html turned into text."""
    html_fallback = ""
    for part in msg.walk():
        if part.is_multipart() or _is_attachment(part):
            continue
        kind = part.get_content_type()
        if kind == "text/plain":
            text = _decode_payload(part)
            if text.strip():
                return text
        elif kind == "text/html" and not html_fallback:
            converter = _HtmlToText()
            converter.feed(_decode_payload(part))
            html_fallback = "".join(converter.parts).strip()
    return html_fallback


def _pdf_attachments(msg: Message):
    """Yield (file name, bytes) for every PDF attached to the mail."""
    for part in msg.walk():
        if part.is_multipart():
            continue
        name = _decode_header(part.get_filename())
        if not (name.lower().endswith(".pdf") or part.get_content_type() == "application/pdf"):
            continue
        data = part.get_payload(decode=True)
        if not data:
            raise ValueError(f"PDF attachment '{name or 'unnamed'}' is empty or unreadable")
        yield name or "attachment.pdf", data


# --------------------------------------------------------------------------------------
# Saving files
# --------------------------------------------------------------------------------------
def _safe(name: str) -> str:
    """Make a file name safe: no folders, no odd characters, not too long."""
    name = re.split(r"[\\/]", name)[-1]                 # drop any folder part (blocks ../ tricks)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[-80:].lstrip(".")
    return name if name.strip("._") else "attachment"


def _next_number(folder: Path) -> int:
    """Next free mail number in this day's folder (email_001, email_002, ...)."""
    numbers = [0]
    for f in folder.iterdir():
        m = re.match(r"^(?:rfq_)?email_(\d+)", f.name)
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers) + 1


def _write_unique(folder: Path, name: str, data: bytes) -> Path:
    """Write a NEW file. If the name is taken, add _2, _3 ... Never overwrites anything."""
    path = folder / name
    stem, suffix, counter = path.stem, path.suffix, 1
    while True:
        try:
            handle = open(path, "xb")          # "x" = fail if the file already exists
        except FileExistsError:
            counter += 1
            path = folder / f"{stem}_{counter}{suffix}"
            continue
        try:
            with handle:
                handle.write(data)
        except Exception:
            path.unlink(missing_ok=True)       # do not leave a half-written file behind
            raise
        return path


def _save_email(msg: Message, folder: Path, created: list[Path]) -> tuple[Path, list[Path]]:
    """Save one mail: its .txt and its PDFs. Returns (txt_path, [pdf_paths]).

    Every file written is also appended to `created`, so the caller can clean up if a later
    step for the same mail fails.
    """
    subject = _decode_header(msg.get("Subject"))
    is_rfq = subject.upper().startswith("RFQ")
    base = ("rfq_" if is_rfq else "") + f"email_{_next_number(folder):03d}"

    header = (f"From: {_decode_header(msg.get('From'))}\n"
              f"Date: {_one_line(msg.get('Date', ''))}\n"
              f"Subject: {subject}\n\n")
    txt = _write_unique(folder, base + ".txt", (header + _body_text(msg)).encode("utf-8"))
    created.append(txt)

    pdfs: list[Path] = []
    for name, data in _pdf_attachments(msg):
        file_name = _safe(name)
        if not file_name.lower().endswith(".pdf"):
            file_name += ".pdf"
        pdf = _write_unique(folder, f"{base}_{file_name}", data)
        created.append(pdf)
        pdfs.append(pdf)
    return txt, pdfs


# --------------------------------------------------------------------------------------
# Talking to Gmail
# --------------------------------------------------------------------------------------
def _check(response, what: str):
    """IMAP answers look like ('OK', data). Raise a clear error if it is not OK."""
    status, data = response
    if status != "OK":
        raise RuntimeError(f"IMAP '{what}' failed: {status}")
    return data


def _fetch_raw(box: imaplib.IMAP4_SSL, num: bytes) -> bytes:
    """Download one mail WITHOUT marking it read (BODY.PEEK[] does not set the Seen flag)."""
    data = _check(box.fetch(num, "(BODY.PEEK[])"), "fetch")
    for item in data or []:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray)):
            return bytes(item[1])
    raise ValueError("server returned no message data")


def _close(box: imaplib.IMAP4_SSL) -> None:
    """Log out and close the connection. A problem while closing must not hide the real result."""
    try:
        box.logout()
    except Exception:
        pass


def fetch_unread(out_dir: Path) -> list[Path]:
    """Save every unread mail (text + PDFs) under <out_dir>/<today>/ and return the files to process.

    Returned files, in mail order:
      - a mail with PDF attachment(s): its PDF file(s). The quote is inside the PDF and the
        .txt is only a cover note (it is still saved next to the PDF, just not returned).
      - a mail without PDF: its .txt file.
    This is what app/api.py needs: it sends every returned file to the extractor.

    A mail is marked read only after all its files were saved. If something fails for one mail,
    it is skipped (left unread, partial files removed) and the others are still processed.
    Raises RuntimeError if settings are missing, login fails or Gmail cannot be reached.
    """
    _load_env()
    user = os.environ.get("IMAP_USER", "").strip()
    password = os.environ.get("IMAP_PASSWORD", "").replace(" ", "")  # Google shows it with spaces
    host = os.environ.get("IMAP_HOST", "imap.gmail.com")
    if not user or not password:
        raise RuntimeError("IMAP_USER and IMAP_PASSWORD are not set. Fill them in .env (see .env.example).")

    try:
        box = imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context(), timeout=30)
    except (OSError, imaplib.IMAP4.error) as e:
        raise RuntimeError(f"Could not connect to {host}: {e}") from e

    saved: list[Path] = []
    try:
        try:
            box.login(user, password)
        except imaplib.IMAP4.error as e:
            # The message below never includes the password.
            raise RuntimeError(
                "Gmail login failed. Use the 16-character App Password (not your normal password) "
                "and check that 2-Step Verification and IMAP are turned on.") from e

        folder = Path(out_dir) / _today().isoformat()
        folder.mkdir(parents=True, exist_ok=True)

        _check(box.select("INBOX"), "select INBOX")
        numbers = _check(box.search(None, "UNSEEN"), "search")[0].split()
        seen_ids: set[str] = set()   # Message-IDs handled in this run (duplicate guard)

        for num in numbers:
            created: list[Path] = []
            try:
                try:
                    raw = _fetch_raw(box, num)
                except (imaplib.IMAP4.abort, OSError) as e:
                    log.error("Connection to the mail server was lost (%s); stopping.", type(e).__name__)
                    break

                msg = email.message_from_bytes(raw)
                if not any(msg.get(h) for h in ("From", "Subject", "Date")):
                    raise ValueError("not a readable email (no From/Subject/Date headers)")

                message_id = _one_line(msg.get("Message-ID", ""))
                if message_id and message_id in seen_ids:
                    log.warning("Mail %s repeats a Message-ID already saved; marking it read, not saving again.",
                                num.decode(errors="replace"))
                else:
                    txt, pdfs = _save_email(msg, folder, created)
                    saved.extend(pdfs if pdfs else [txt])
                    if message_id:
                        seen_ids.add(message_id)
            except Exception as e:
                for f in created:                   # remove files of this mail only, so a retry is clean
                    f.unlink(missing_ok=True)
                log.warning("Mail %s skipped and left unread: %s: %s",
                            num.decode(errors="replace"), type(e).__name__, e)
                continue

            # Saving worked -> now (and only now) mark the mail as read.
            try:
                _check(box.store(num, "+FLAGS", "\\Seen"), "store Seen flag")
            except Exception as e:
                log.warning("Mail %s was saved but could not be marked read (%s); "
                            "it may be collected again next time.", num.decode(errors="replace"), e)
    finally:
        _close(box)

    log.info("Email collector saved %d file(s) to process.", len(saved))
    return saved
