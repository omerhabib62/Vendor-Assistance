from __future__ import annotations

import json
from decimal import Decimal

from vendor_assist.llm import FakeClient
from vendor_assist.schemas import (
    Quote,
    QuoteLLMOutput,
    QuoteLineLLMOutput,
    RFQ,
)
from vendor_assist.step2_quotes import extract_quote


def _extract(rfq: RFQ, response: QuoteLLMOutput, source: str = "text") -> Quote:
    return extract_quote("quote text", rfq, source, FakeClient([response]))


def test_rfq_and_quotes_round_trip_through_json(
    rfq: RFQ,
    quote_a_response: QuoteLLMOutput,
    quote_b_response: QuoteLLMOutput,
    quote_c_response: QuoteLLMOutput,
) -> None:
    quotes = [
        _extract(rfq, quote_a_response),
        _extract(rfq, quote_b_response),
        _extract(rfq, quote_c_response, source="pdf"),
    ]
    payload = {
        "rfq": rfq.model_dump(mode="json"),
        "quotes": [quote.model_dump(mode="json") for quote in quotes],
    }

    restored = json.loads(json.dumps(payload))
    restored_rfq = RFQ.model_validate(restored["rfq"])
    restored_quotes = [Quote.model_validate(item) for item in restored["quotes"]]

    assert restored_rfq.model_dump(mode="json") == payload["rfq"]
    assert [q.model_dump(mode="json") for q in restored_quotes] == payload["quotes"]


def test_no_line_total_is_computed(
    rfq: RFQ, quote_a_response: QuoteLLMOutput, quote_b_response: QuoteLLMOutput
) -> None:
    quote_a = _extract(rfq, quote_a_response)
    assert all(line.stated_line_total is None for line in quote_a.lines)
    assert quote_a.stated_total == Decimal("615000")

    quote_b = _extract(rfq, quote_b_response)
    # The supplier's total stays 359,000 even though a delivery line was added;
    # Milestone A never recalculates or reconciles it.
    assert quote_b.stated_total == Decimal("359000")


def test_written_line_total_is_preserved_not_recomputed(rfq: RFQ) -> None:
    response = QuoteLLMOutput(
        supplier_name="Line Total Supplier",
        currency="PKR",
        lines=[
            QuoteLineLLMOutput(
                description="Executive chair",
                quantity="20",
                unit_price="8,500",
                stated_line_total="170,000",
                currency="PKR",
                matched_item_id="ITEM-1",
                match_status="matched",
                match_reason="Chair line.",
            )
        ],
        stated_total="170000",
        payment_terms="30 days",
    )
    quote = _extract(rfq, response)
    assert quote.lines[0].stated_line_total == Decimal("170000")
