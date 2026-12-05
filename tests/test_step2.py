from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from vendor_assist.llm import FakeClient
from vendor_assist.pdf_text import extract as extract_pdf_text
from vendor_assist.schemas import (
    QuoteExtractionError,
    QuoteInput,
    QuoteLLMOutput,
    QuoteLineLLMOutput,
    RFQ,
    RFQItem,
)
from vendor_assist.step2_quotes import extract_quote, extract_quotes


FIXTURES = Path(__file__).parent / "fixtures"


def test_supplier_a_stores_written_values_and_matches(
    rfq: RFQ, quote_a_response: QuoteLLMOutput
) -> None:
    fake = FakeClient([quote_a_response])
    quote = extract_quote("quote text", rfq, "text", fake)

    assert quote.supplier_name == "Al-Karam Office Supplies"
    assert quote.currency == "PKR"
    assert quote.stated_total == Decimal("615000")
    assert [line.matched_item_id for line in quote.lines] == [
        "ITEM-1",
        "ITEM-2",
        "ITEM-3",
    ]
    assert all(line.match_status == "matched" for line in quote.lines)
    # Supplier A wrote no line totals, so none may be invented.
    assert all(line.stated_line_total is None for line in quote.lines)


def test_supplier_b_has_no_printer_and_keeps_delivery_line(
    rfq: RFQ, quote_b_response: QuoteLLMOutput
) -> None:
    quote = extract_quote("quote text", rfq, "text", FakeClient([quote_b_response]))

    assert quote.lines[0].quantity == Decimal("18")
    assert all(line.matched_item_id != "ITEM-3" for line in quote.lines)

    delivery = next(line for line in quote.lines if "Delivery" in line.description)
    assert delivery.match_status == "unmatched"
    assert delivery.matched_item_id is None

    assert quote.currency == "PKR"
    assert quote.stated_total == Decimal("359000")


def test_supplier_c_pdf_keeps_stated_total_and_flags_payment_terms(
    rfq: RFQ, quote_c_response: QuoteLLMOutput
) -> None:
    pdf_text = extract_pdf_text(FIXTURES / "quote_c.pdf")
    assert "Metro Stationers" in pdf_text

    quote = extract_quote(pdf_text, rfq, "pdf", FakeClient([quote_c_response]))

    assert quote.source == "pdf"
    assert quote.stated_total == Decimal("598000")
    assert quote.payment_terms is None
    assert "payment_terms" in quote.needs_review


def test_invalid_matched_item_id_is_downgraded(rfq: RFQ) -> None:
    response = QuoteLLMOutput(
        supplier_name="Bad Matcher",
        currency="PKR",
        lines=[
            QuoteLineLLMOutput(
                description="Chair",
                quantity="1",
                unit_price="10",
                currency="PKR",
                matched_item_id="ITEM-99",
                match_status="matched",
                match_reason="Wrong ID on purpose.",
            )
        ],
        stated_total="10",
        payment_terms="cash",
    )
    quote = extract_quote("quote", rfq, "text", FakeClient([response]))
    line = quote.lines[0]
    assert line.matched_item_id is None
    assert line.match_status == "needs_review"
    assert "matched_item_id" in line.needs_review


def test_duplicate_matches_are_kept_and_flagged(rfq: RFQ) -> None:
    response = QuoteLLMOutput(
        supplier_name="Duplicate Supplier",
        currency="PKR",
        lines=[
            QuoteLineLLMOutput(
                description="Executive chair",
                quantity="10",
                unit_price="8,500",
                currency="PKR",
                matched_item_id="ITEM-1",
                match_status="matched",
                match_reason="Chair variant one.",
            ),
            QuoteLineLLMOutput(
                description="Visitor chair",
                quantity="10",
                unit_price="6,000",
                currency="PKR",
                matched_item_id="ITEM-1",
                match_status="matched",
                match_reason="Chair variant two.",
            ),
        ],
        stated_total="145000",
        payment_terms="30 days",
    )
    quote = extract_quote("quote", rfq, "text", FakeClient([response]))
    assert len(quote.lines) == 2
    assert all("matched_item_id" in line.needs_review for line in quote.lines)


def test_unresolved_rfq_blocks_step2() -> None:
    unready = RFQ(
        items=[
            RFQItem(
                item_id="ITEM-1",
                description="Chair",
                quantity=None,
                needs_review=["quantity"],
            )
        ]
    )
    with pytest.raises(ValueError, match="unresolved"):
        extract_quote("quote", unready, "text", FakeClient([]))

    quote = extract_quote(
        "quote",
        unready,
        "text",
        FakeClient(
            [
                QuoteLLMOutput(
                    supplier_name="X",
                    currency="PKR",
                    lines=[
                        QuoteLineLLMOutput(
                            description="Chair",
                            quantity="1",
                            unit_price="10",
                            matched_item_id="ITEM-1",
                            match_status="matched",
                            match_reason="Chair.",
                        )
                    ],
                    stated_total="10",
                    payment_terms="cash",
                )
            ]
        ),
        allow_unresolved=True,
    )
    assert quote.lines[0].matched_item_id == "ITEM-1"


def test_extract_quotes_isolates_a_failure(
    rfq: RFQ, quote_a_response: QuoteLLMOutput
) -> None:
    fake = FakeClient([quote_a_response, RuntimeError("boom"), quote_a_response])
    inputs = [
        QuoteInput(source="text", text="A"),
        QuoteInput(source="text", text="B"),
        QuoteInput(source="text", text="C"),
    ]
    results = extract_quotes(inputs, rfq, fake)

    assert len(results) == 3
    assert not isinstance(results[0], QuoteExtractionError)
    assert isinstance(results[1], QuoteExtractionError)
    assert "boom" in results[1].error
    assert results[1].input_index == 1
    assert not isinstance(results[2], QuoteExtractionError)
