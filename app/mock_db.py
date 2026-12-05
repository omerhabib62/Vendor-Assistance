"""Mock database: one record per purchase request, one status chain.

REQUEST_RECEIVED -> RFQ_DRAFTED -> RFQ_SENT -> QUOTES_RECEIVED -> COMPARED -> PO_APPROVED

data/mock_db.json is local state (not tracked); it starts as a copy of data/mock_db.example.json.
A record moves one step at a time. Only QUOTES_RECEIVED and COMPARED may repeat.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "mock_db.json"
EXAMPLE_DB_PATH = ROOT / "data" / "mock_db.example.json"


class RFQStatus(str, Enum):
    REQUEST_RECEIVED = "REQUEST_RECEIVED"
    RFQ_DRAFTED = "RFQ_DRAFTED"
    RFQ_SENT = "RFQ_SENT"
    QUOTES_RECEIVED = "QUOTES_RECEIVED"
    COMPARED = "COMPARED"
    PO_APPROVED = "PO_APPROVED"


PIPELINE_STAGES = [s.value for s in RFQStatus]
REPEATABLE = {RFQStatus.QUOTES_RECEIVED.value, RFQStatus.COMPARED.value}


class StatusError(ValueError):
    """The requested step is not allowed from the record's current status."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def check_transition(current: str, new: str) -> None:
    step = PIPELINE_STAGES.index(new) - PIPELINE_STAGES.index(current)
    if step == 1 or (step == 0 and new in REPEATABLE):
        return
    raise StatusError(f"Cannot go from {current} to {new}")


class Supplier(BaseModel):
    name: str
    email: str
    category: str
    active: bool = True


class RequestItem(BaseModel):
    description: str
    unit: str
    quantity: float


class QuoteRecord(BaseModel):
    filename: str
    file_path: str
    file_type: str  # "text" | "pdf"
    supplier_name: Optional[str] = None
    received_at: str = Field(default_factory=_now)
    size_bytes: int = 0


class ComparisonSummary(BaseModel):
    run_id: str
    supplier: Optional[str] = None  # rank 1; None if no supplier is eligible
    total: Optional[float] = None
    currency: str
    at: str = Field(default_factory=_now)


class Approval(BaseModel):
    run_id: str
    approver: str
    at: str


class HistoryEntry(BaseModel):
    status: str
    at: str = Field(default_factory=_now)
    note: str = ""


class RFQRecord(BaseModel):
    pr_number: str
    rfq_id: Optional[str] = None           # assigned when the RFQ is drafted
    reserved_rfq_id: Optional[str] = None  # the sample quotes answer a fixed number
    title: str = ""
    buyer: str = ""
    department: str = ""
    category: str = ""
    currency: str = "PKR"
    items: List[RequestItem] = Field(default_factory=list)
    approved: bool = True                  # is the purchase request approved for buying?
    status: str = RFQStatus.REQUEST_RECEIVED.value
    draft_file: Optional[str] = None
    sent_at: Optional[str] = None
    number_of_quotes_received: int = 0
    quotes: List[QuoteRecord] = Field(default_factory=list)
    comparison: Optional[ComparisonSummary] = None
    approval: Optional[Approval] = None
    history: List[HistoryEntry] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)


class State(BaseModel):
    version: int = 2
    company: dict = Field(default_factory=dict)
    suppliers: List[Supplier] = Field(default_factory=list)
    rfqs: List[RFQRecord] = Field(default_factory=list)


class MockDatabase:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.state = State()
        self.load()

    def load(self) -> None:
        source = self.db_path if self.db_path.exists() else EXAMPLE_DB_PATH
        self.state = State.model_validate_json(source.read_text(encoding="utf-8"))

    def save(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path.write_text(json.dumps(self.state.model_dump(), indent=2), encoding="utf-8")

    def reset(self) -> None:
        self.state = State.model_validate_json(EXAMPLE_DB_PATH.read_text(encoding="utf-8"))
        self.save()

    def list_rfqs(self) -> List[RFQRecord]:
        return self.state.rfqs

    def get_request(self, pr_number: str) -> Optional[RFQRecord]:
        return next((r for r in self.state.rfqs if r.pr_number == pr_number), None)

    def get_rfq(self, rfq_id: str) -> Optional[RFQRecord]:
        return next((r for r in self.state.rfqs if r.rfq_id == rfq_id), None)

    def create_request(self, pr_number: str, **fields) -> RFQRecord:
        if self.get_request(pr_number):
            raise ValueError(f"{pr_number} already exists")
        record = RFQRecord(pr_number=pr_number, **fields)
        record.history.append(HistoryEntry(status=record.status, note="Purchase request received"))
        self.state.rfqs.append(record)
        self.save()
        return record

    def advance(self, record: RFQRecord, status: RFQStatus, note: str = "") -> RFQRecord:
        check_transition(record.status, status.value)
        record.status = status.value
        record.updated_at = _now()
        record.history.append(HistoryEntry(status=status.value, note=note))
        self.save()
        return record

    def can_receive_quotes(self, rfq_id: str) -> bool:
        record = self.get_rfq(rfq_id)
        return bool(record) and record.status in (RFQStatus.RFQ_SENT.value,
                                                  RFQStatus.QUOTES_RECEIVED.value)

    def add_quotes(self, rfq_id: str, quotes: List[QuoteRecord]) -> RFQRecord:
        record = self.get_rfq(rfq_id)
        if not record:
            raise StatusError(f"Unknown RFQ {rfq_id}")
        if not quotes:
            raise StatusError("No quotes to record")
        check_transition(record.status, RFQStatus.QUOTES_RECEIVED.value)
        known = {q.file_path for q in record.quotes}
        for q in quotes:
            if q.file_path not in known:
                record.quotes.append(q)
                known.add(q.file_path)
        record.number_of_quotes_received = len(record.quotes)
        return self.advance(record, RFQStatus.QUOTES_RECEIVED,
                            f"{record.number_of_quotes_received} quote(s) in archive")

    def set_compared(self, rfq_id: str, summary: ComparisonSummary) -> RFQRecord:
        record = self.get_rfq(rfq_id)
        check_transition(record.status, RFQStatus.COMPARED.value)
        record.comparison = summary
        note = (f"Rank 1: {summary.supplier}, {summary.currency} {summary.total:,.0f}"
                if summary.supplier else "No eligible supplier")
        return self.advance(record, RFQStatus.COMPARED, note)

    def set_po_approved(self, rfq_id: str, approval: Approval) -> RFQRecord:
        record = self.get_rfq(rfq_id)
        check_transition(record.status, RFQStatus.PO_APPROVED.value)
        record.approval = approval
        return self.advance(record, RFQStatus.PO_APPROVED,
                            f"Approved by {approval.approver}. PO not sent.")
