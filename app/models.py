"""Data contracts. QuoteExtraction is what the model must output (strict JSON).
Everything after extraction is computed in Python, never by the model."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- RFQ ----------
class RfqItem(Strict):
    item_no: int
    description: str
    unit: str
    quantity: float


class Rfq(Strict):
    rfq_ref: str
    buyer: str
    rfq_date: Optional[str] = None
    currency: str
    items: list[RfqItem]


# ---------- Model output ----------
class QuoteLine(Strict):
    line_no: int
    description: str
    rfq_item_no: Optional[int] = Field(None, description="RFQ S.No this line answers; null if unsure")
    quantity: Optional[float] = None
    unit: Optional[str] = None
    unit_price: Optional[float] = None
    line_total: Optional[float] = Field(None, description="As written in the quote; never computed")


class QuoteExtraction(Strict):
    supplier_name: str
    supplier_email: Optional[str] = None
    quote_ref: Optional[str] = None
    quote_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    rfq_ref: Optional[str] = None
    currency: Optional[str] = Field(None, description="ISO 4217, e.g. PKR, USD")
    line_items: list[QuoteLine]
    stated_total: Optional[float] = Field(None, description="Grand total as written; never computed")
    tax_inclusive: Optional[bool] = None
    payment_terms: Optional[str] = None
    delivery_terms: Optional[str] = None
    validity: Optional[str] = None


# ---------- Engine output ----------
FlagCode = Literal[
    "MISSING_ITEM", "TOTAL_MISMATCH", "LINE_TOTAL_MISMATCH", "QUANTITY_MISMATCH",
    "MISSING_PAYMENT_TERMS", "MISSING_DELIVERY_TERMS", "CURRENCY_CONFLICT", "UNMATCHED_LINE",
    "MISSING_PRICE",
]


class Flag(Strict):
    supplier: str
    code: FlagCode
    severity: Literal["blocking", "warning"]
    item_no: Optional[int] = None  # RFQ item the flag sits on; None = whole quote
    field: Optional[str] = None    # "total", "payment_terms", ... for UI placement
    message: str


class Cell(Strict):
    unit_price: Optional[float]
    quoted_qty: Optional[float]
    amount: Optional[float]       # unit_price * RFQ qty, computed
    is_lowest: bool = False


class Row(Strict):
    item_no: int
    description: str
    unit: str
    quantity: float
    cells: dict[str, Cell]        # supplier -> cell


class SupplierSummary(Strict):
    supplier: str
    recomputed_total: float       # sum of amounts over items quoted
    stated_total: Optional[float]
    items_quoted: int
    eligible: bool
    rank: Optional[int]           # 1 = best among eligible; None if not eligible
    payment_terms: Optional[str]
    delivery_terms: Optional[str]
    validity: Optional[str]


class POLine(Strict):
    item_no: int
    description: str
    unit: str
    quantity: float
    unit_price: float
    amount: float


class DraftPO(Strict):
    status: Literal["DRAFT", "APPROVED"] = "DRAFT"
    rfq_ref: str
    buyer: str
    supplier: str
    currency: str
    lines: list[POLine]
    total: float
    payment_terms: Optional[str]
    delivery_terms: Optional[str]
    approved_at: Optional[str] = None


class ComparisonResult(Strict):
    rfq_ref: str
    currency: str
    rows: list[Row]
    suppliers: list[SupplierSummary]
    flags: list[Flag]
    draft_po: Optional[DraftPO]   # None if no eligible supplier
