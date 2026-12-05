from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from vendor_assist.schemas import (
    QuoteLLMOutput,
    QuoteLineLLMOutput,
    RFQ,
    RFQItem,
    RFQItemLLMOutput,
    RFQLLMOutput,
)


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def requisition_text() -> str:
    return (FIXTURES / "requisition.txt").read_text(encoding="utf-8")


@pytest.fixture
def quote_a_text() -> str:
    return (FIXTURES / "quote_a.txt").read_text(encoding="utf-8")


@pytest.fixture
def quote_b_text() -> str:
    return (FIXTURES / "quote_b.txt").read_text(encoding="utf-8")


@pytest.fixture
def quote_c_pdf() -> Path:
    return FIXTURES / "quote_c.pdf"


@pytest.fixture
def rfq_response() -> RFQLLMOutput:
    return RFQLLMOutput(
        items=[
            RFQItemLLMOutput(
                description="Office chairs",
                quantity="20",
                unit="pcs",
                specs="standard ergonomic, black mesh back",
            ),
            RFQItemLLMOutput(
                description="Office desks",
                quantity="10",
                unit="pcs",
                specs="4ft, with two drawers",
            ),
            RFQItemLLMOutput(
                description="Printers",
                quantity="5",
                unit="pcs",
                specs="A4 laser, network-ready",
            ),
        ],
        required_by=None,
        delivery_location="2nd Floor, Suite 201, Business Avenue, Shahrah-e-Faisal, Karachi",
        notes="Budget is in PKR.",
    )


@pytest.fixture
def rfq(rfq_response: RFQLLMOutput) -> RFQ:
    return RFQ(
        items=[
            RFQItem(
                item_id=f"ITEM-{index}",
                description=item.description,
                quantity=Decimal(item.quantity),
                unit=item.unit,
                specs=item.specs,
            )
            for index, item in enumerate(rfq_response.items, start=1)
        ],
        required_by=None,
        delivery_location=rfq_response.delivery_location,
        notes=rfq_response.notes,
    )


@pytest.fixture
def quote_a_response() -> QuoteLLMOutput:
    return QuoteLLMOutput(
        supplier_name="Al-Karam Office Supplies",
        currency="PKR",
        lines=[
            QuoteLineLLMOutput(
                description="Executive revolving chair",
                quantity="20",
                unit_price="8,500",
                currency="PKR",
                matched_item_id="ITEM-1",
                match_status="matched",
                match_reason="Revolving chair matches the office chair request.",
            ),
            QuoteLineLLMOutput(
                description="Office desk 4ft",
                quantity="10",
                unit_price="22,000",
                currency="PKR",
                matched_item_id="ITEM-2",
                match_status="matched",
                match_reason="4ft office desk matches the desk request.",
            ),
            QuoteLineLLMOutput(
                description="Laser printer A4",
                quantity="5",
                unit_price="45,000",
                currency="PKR",
                matched_item_id="ITEM-3",
                match_status="matched",
                match_reason="A4 laser printer matches the printer request.",
            ),
        ],
        stated_total="615000",
        payment_terms="30 days",
        delivery_time="2 weeks after order confirmation",
        validity="30 days",
    )


@pytest.fixture
def quote_b_response() -> QuoteLLMOutput:
    return QuoteLLMOutput(
        supplier_name="Karachi Traders",
        currency="Rs.",
        lines=[
            QuoteLineLLMOutput(
                description="Executive chairs",
                quantity="18",
                unit_price="8,000",
                currency="Rs.",
                matched_item_id="ITEM-1",
                match_status="matched",
                match_reason="Executive chairs match the office chair request.",
            ),
            QuoteLineLLMOutput(
                description="Office desks",
                quantity="10",
                unit_price="21,500",
                currency="Rs.",
                matched_item_id="ITEM-2",
                match_status="matched",
                match_reason="Office desks match the desk request.",
            ),
            QuoteLineLLMOutput(
                description="Delivery charges",
                quantity="1",
                unit_price="5,000",
                currency="Rs.",
                matched_item_id=None,
                match_status="unmatched",
                match_reason="Delivery charges have no RFQ counterpart.",
            ),
        ],
        stated_total="359000",
        payment_terms="50% advance, balance on delivery",
        delivery_time="within 21 days",
        validity="15 days",
    )


@pytest.fixture
def quote_c_response() -> QuoteLLMOutput:
    return QuoteLLMOutput(
        supplier_name="Metro Stationers & Printers",
        currency="PKR",
        lines=[
            QuoteLineLLMOutput(
                description="Executive chair",
                quantity="20",
                unit_price="7,900",
                currency="PKR",
                matched_item_id="ITEM-1",
                match_status="matched",
                match_reason="Executive chair matches the office chair request.",
            ),
            QuoteLineLLMOutput(
                description="Office desk 4ft",
                quantity="10",
                unit_price="23,000",
                currency="PKR",
                matched_item_id="ITEM-2",
                match_status="matched",
                match_reason="4ft office desk matches the desk request.",
            ),
            QuoteLineLLMOutput(
                description="Laser printer A4",
                quantity="5",
                unit_price="44,000",
                currency="PKR",
                matched_item_id="ITEM-3",
                match_status="matched",
                match_reason="A4 laser printer matches the printer request.",
            ),
        ],
        stated_total="598000",
        payment_terms=None,
        delivery_time="10 working days",
        validity="20 days",
    )
