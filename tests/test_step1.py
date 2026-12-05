from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from vendor_assist.llm import FakeClient
from vendor_assist.review import apply_corrections, list_review_fields
from vendor_assist.schemas import RFQLLMOutput
from vendor_assist.step1_rfq import extract_rfq


def test_extract_rfq_from_fixture(requisition_text: str, rfq_response: RFQLLMOutput) -> None:
    fake = FakeClient([rfq_response])
    rfq = extract_rfq(requisition_text, fake)

    assert [item.item_id for item in rfq.items] == ["ITEM-1", "ITEM-2", "ITEM-3"]
    assert [item.quantity for item in rfq.items] == [
        Decimal("20"),
        Decimal("10"),
        Decimal("5"),
    ]
    assert rfq.required_by is None
    assert "required_by" in rfq.needs_review
    assert rfq.delivery_location is not None
    assert len(fake.calls) == 1
    assert fake.calls[0]["response_schema"] is RFQLLMOutput


def test_extract_rfq_rejects_empty_text() -> None:
    with pytest.raises(ValueError, match="empty"):
        extract_rfq("   ", FakeClient([]))


def test_list_review_fields_and_apply_corrections(
    requisition_text: str, rfq_response: RFQLLMOutput
) -> None:
    rfq = extract_rfq(requisition_text, FakeClient([rfq_response]))
    paths = list_review_fields(rfq)
    assert "required_by" in paths

    fixed = apply_corrections(
        rfq,
        {
            "required_by": "2026-12-20",
            "items[0].unit": "pcs",
        },
    )
    assert fixed.required_by == date(2026, 12, 20)
    assert "required_by" not in fixed.needs_review
    assert fixed.items[0].unit == "pcs"

    # The original is untouched.
    assert rfq.required_by is None


def test_correction_to_bad_quantity_is_reflagged(
    requisition_text: str, rfq_response: RFQLLMOutput
) -> None:
    rfq = extract_rfq(requisition_text, FakeClient([rfq_response]))
    fixed = apply_corrections(rfq, {"items[0].quantity": "not a number"})
    assert fixed.items[0].quantity is None
    assert "quantity" in fixed.items[0].needs_review
