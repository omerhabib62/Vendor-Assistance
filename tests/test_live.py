from __future__ import annotations

import os

import pytest

from vendor_assist.llm import GeminiClient
from vendor_assist.pdf_text import extract as extract_pdf_text
from vendor_assist.schemas import Quote
from vendor_assist.step1_rfq import extract_rfq
from vendor_assist.step2_quotes import extract_quote


pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.getenv("GEMINI_API_KEY"),
        reason="GEMINI_API_KEY is not set",
    ),
]


def test_live_fixtures_end_to_end(
    requisition_text: str,
    quote_a_text: str,
    quote_b_text: str,
    quote_c_pdf,
) -> None:
    llm = GeminiClient()

    rfq = extract_rfq(requisition_text, llm)
    assert len(rfq.items) == 3
    assert rfq.required_by is None
    assert "required_by" in rfq.needs_review

    quote_a = extract_quote(quote_a_text, rfq, "text", llm)
    quote_b = extract_quote(quote_b_text, rfq, "text", llm)
    quote_c = extract_quote(extract_pdf_text(quote_c_pdf), rfq, "pdf", llm)

    assert isinstance(quote_a, Quote)
    assert quote_b.lines[0].quantity is not None
    assert quote_c.stated_total is not None
