from __future__ import annotations

from decimal import Decimal

from vendor_assist.schemas import (
    Quote,
    QuoteLine,
    RFQ,
    RFQItem,
    is_unknown_currency,
    normalise_currency,
    to_decimal,
)


def test_null_fields_land_in_needs_review() -> None:
    item = RFQItem(item_id="ITEM-1", description="Chair")
    assert {"quantity", "unit", "specs"}.issubset(item.needs_review)

    rfq = RFQ(items=[item], required_by=None)
    assert "required_by" in rfq.needs_review

    line = QuoteLine(line_no=1, description="Chair", match_status="unmatched")
    assert {"quantity", "unit_price", "currency", "matched_item_id"}.issubset(
        line.needs_review
    )

    quote = Quote(source="text", lines=[line])
    assert "supplier_name" in quote.needs_review
    assert "payment_terms" in quote.needs_review


def test_existing_needs_review_is_merged_without_duplicates() -> None:
    item = RFQItem(
        item_id="ITEM-1",
        description="Chair",
        quantity=Decimal("2"),
        needs_review=["quantity", "quantity"],
    )
    assert item.needs_review.count("quantity") == 1


def test_decimal_parsing() -> None:
    assert to_decimal("8,500") == Decimal("8500")
    assert to_decimal("Rs. 8,500/-") == Decimal("8500")
    assert to_decimal("598000") == Decimal("598000")
    assert to_decimal("8.5k") is None
    assert to_decimal("not a number") is None
    assert to_decimal(None) is None
    assert to_decimal(Decimal("12.5")) == Decimal("12.5")


def test_currency_normalisation() -> None:
    for raw in ("Rs", "Rs.", "PKR", "rupees", "Rupees", "Rs/-"):
        assert normalise_currency(raw) == "PKR"

    assert normalise_currency("USD") == "USD"
    assert normalise_currency("credits") == "credits"
    assert is_unknown_currency("credits", normalise_currency("credits")) is True
    assert is_unknown_currency("Rs", "PKR") is False
    assert is_unknown_currency(None, None) is False
