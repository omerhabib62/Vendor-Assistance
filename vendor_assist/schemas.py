"""Shared Pydantic contract for Vendor Assistance — Milestone A."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal, Union

from pydantic import BaseModel, Field, model_validator


# ---------------------------------------------------------------------------
# Currency normalisation
# ---------------------------------------------------------------------------

_CURRENCY_ALIASES: dict[str, str] = {
    "rs": "PKR",
    "rs.": "PKR",
    "rs/-": "PKR",
    "pkr": "PKR",
    "rupees": "PKR",
    "rupee": "PKR",
    "pakistani rupee": "PKR",
    "pakistani rupees": "PKR",
}


def normalise_currency(raw: str | None) -> str | None:
    """Map common aliases to an ISO code; leave unknown values as written."""
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    key = s.lower().replace(" ", "")
    if key in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[key]
    # treat a 3-letter alphabetic code as an ISO code (upper-cased)
    if len(s) == 3 and s.isalpha():
        return s.upper()
    return s


def is_unknown_currency(raw: str | None, normalised: str | None) -> bool:
    """True when the raw value could not be mapped to a known ISO code."""
    if raw is None:
        return False
    s = raw.strip()
    if not s:
        return False
    key = s.lower().replace(" ", "")
    if key in _CURRENCY_ALIASES:
        return False
    if len(s) == 3 and s.isalpha():
        return False
    return True


def to_decimal(raw) -> Decimal | None:
    """Convert a (possibly messy) number string to Decimal, or None on failure."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        try:
            return Decimal(str(raw))
        except (InvalidOperation, ValueError):
            return None
    s = str(raw).strip()
    if not s:
        return None
    # Drop common currency tokens and thousands separators.
    work = s.replace(",", "")
    for token in ("Rs.", "Rs", "rs.", "rs", "PKR", "pkr", "rupees", "Rupees", "/-"):
        work = work.replace(token, "")
    work = work.strip()
    if not work:
        return None
    # Reject values that still contain letters (e.g. "8.5k" not pre-parsed).
    if any(c.isalpha() for c in work):
        return None
    try:
        return Decimal(work)
    except (InvalidOperation, ValueError):
        return None


def parse_date(raw) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    s = str(raw).strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# RFQ
# ---------------------------------------------------------------------------


class RFQItemLLMOutput(BaseModel):
    """What the LLM returns for a single requisition item (no item_id)."""

    description: str
    quantity: str | None = None
    unit: str | None = None
    specs: str | None = None
    needs_review: list[str] = Field(default_factory=list)


class RFQLLMOutput(BaseModel):
    """What the LLM returns for a whole requisition."""

    items: list[RFQItemLLMOutput] = Field(min_length=1)
    required_by: str | None = None
    delivery_location: str | None = None
    notes: str | None = None
    needs_review: list[str] = Field(default_factory=list)


class RFQItem(BaseModel):
    item_id: str
    description: str
    quantity: Decimal | None = None
    unit: str | None = None
    specs: str | None = None
    needs_review: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _auto_review(self) -> "RFQItem":
        for field in ("description", "quantity", "unit", "specs"):
            if getattr(self, field) is None and field not in self.needs_review:
                self.needs_review.append(field)
        self.needs_review = list(dict.fromkeys(self.needs_review))
        return self


class RFQ(BaseModel):
    items: list[RFQItem] = Field(min_length=1)
    required_by: date | None = None
    delivery_location: str | None = None
    notes: str | None = None
    needs_review: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _auto_review(self) -> "RFQ":
        for field in ("required_by", "delivery_location", "notes"):
            if getattr(self, field) is None and field not in self.needs_review:
                self.needs_review.append(field)
        self.needs_review = list(dict.fromkeys(self.needs_review))
        return self


# ---------------------------------------------------------------------------
# Quote
# ---------------------------------------------------------------------------


class QuoteLineLLMOutput(BaseModel):
    description: str
    quantity: str | None = None
    unit_price: str | None = None
    stated_line_total: str | None = None
    currency: str | None = None
    matched_item_id: str | None = None
    match_status: str | None = None
    match_reason: str | None = None
    needs_review: list[str] = Field(default_factory=list)


class QuoteLLMOutput(BaseModel):
    supplier_name: str | None = None
    currency: str | None = None
    lines: list[QuoteLineLLMOutput] = Field(default_factory=list)
    stated_total: str | None = None
    payment_terms: str | None = None
    delivery_time: str | None = None
    validity: str | None = None
    needs_review: list[str] = Field(default_factory=list)


class QuoteLine(BaseModel):
    line_no: int
    description: str
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    stated_line_total: Decimal | None = None
    currency: str | None = None
    matched_item_id: str | None = None
    match_status: Literal["matched", "unmatched", "needs_review"] = "needs_review"
    match_reason: str | None = None
    needs_review: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _auto_review(self) -> "QuoteLine":
        for field in ("quantity", "unit_price", "stated_line_total", "currency", "matched_item_id", "match_reason"):
            if getattr(self, field) is None and field not in self.needs_review:
                self.needs_review.append(field)
        self.needs_review = list(dict.fromkeys(self.needs_review))
        return self


class Quote(BaseModel):
    supplier_name: str | None = None
    source: Literal["text", "pdf"]
    currency: str | None = None
    lines: list[QuoteLine] = Field(default_factory=list)
    stated_total: Decimal | None = None
    payment_terms: str | None = None
    delivery_time: str | None = None
    validity: str | None = None
    needs_review: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _auto_review(self) -> "Quote":
        for field in ("supplier_name", "currency", "stated_total", "payment_terms", "delivery_time", "validity"):
            if getattr(self, field) is None and field not in self.needs_review:
                self.needs_review.append(field)
        self.needs_review = list(dict.fromkeys(self.needs_review))
        return self


# ---------------------------------------------------------------------------
# Quote extraction inputs / errors
# ---------------------------------------------------------------------------


class QuoteInput(BaseModel):
    source: Literal["text", "pdf"]
    text: str | None = None
    path: str | None = None
    supplier_name: str | None = None


class QuoteExtractionError(BaseModel):
    error: str
    source: str | None = None
    supplier_name: str | None = None
    input_index: int | None = None


__all__ = [
    "RFQItem",
    "RFQ",
    "RFQItemLLMOutput",
    "RFQLLMOutput",
    "QuoteLine",
    "Quote",
    "QuoteLineLLMOutput",
    "QuoteLLMOutput",
    "QuoteInput",
    "QuoteExtractionError",
    "normalise_currency",
    "is_unknown_currency",
    "to_decimal",
    "parse_date",
]
