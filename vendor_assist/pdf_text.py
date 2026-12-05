"""PDF to text extraction.

No OCR in this milestone: a PDF without an extractable text layer is reported
as an error rather than guessed at.
"""

from __future__ import annotations

from pathlib import Path


_NO_TEXT_ERROR = (
    "PDF has no extractable text; it looks scanned. OCR is not supported in "
    "this milestone. Please provide a text-based PDF or paste the quote text."
)


def _extract_with_pdfplumber(path: Path) -> str:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        pages = [(page.extract_text() or "") for page in pdf.pages]
    return "\n".join(pages).strip()


def _extract_with_pypdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [(page.extract_text() or "") for page in reader.pages]
    return "\n".join(pages).strip()


def extract(path: str | Path) -> str:
    """Return the text layer of ``path`` or raise a clear error."""
    pdf_path = Path(path)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    errors: list[str] = []
    for extractor in (_extract_with_pdfplumber, _extract_with_pypdf):
        try:
            text = extractor(pdf_path)
        except Exception as exc:  # pragma: no cover - depends on PDF internals
            errors.append(f"{extractor.__name__}: {exc}")
            continue
        if text:
            return text
        errors.append(f"{extractor.__name__}: no text layer")

    raise ValueError(
        f"{_NO_TEXT_ERROR} ({pdf_path.name}; attempts: {'; '.join(errors)})"
    )


__all__ = ["extract"]
