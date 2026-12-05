"""Mock database module for tracking RFQ lifecycle and quote collection.

Pipeline flow:
REQUEST_RECEIVED → RFQ_DRAFTED → RFQ_SENT → QUOTES_RECEIVED → COMPARED → PO_APPROVED
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "mock_db.json"          # local state, not tracked
EXAMPLE_DB_PATH = ROOT / "data" / "mock_db.example.json"  # tracked starting data


class RFQStatus(str, Enum):
    REQUEST_RECEIVED = "REQUEST_RECEIVED"
    RFQ_DRAFTED = "RFQ_DRAFTED"
    RFQ_SENT = "RFQ_SENT"
    QUOTES_RECEIVED = "QUOTES_RECEIVED"
    COMPARED = "COMPARED"
    PO_APPROVED = "PO_APPROVED"


PIPELINE_STAGES = [
    RFQStatus.REQUEST_RECEIVED.value,
    RFQStatus.RFQ_DRAFTED.value,
    RFQStatus.RFQ_SENT.value,
    RFQStatus.QUOTES_RECEIVED.value,
    RFQStatus.COMPARED.value,
    RFQStatus.PO_APPROVED.value,
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class QuoteRecord(BaseModel):
    filename: str
    file_path: str
    file_type: str  # "text" | "pdf"
    supplier_name: Optional[str] = None
    received_at: str = Field(default_factory=_now)
    size_bytes: int = 0


class RFQRecord(BaseModel):
    rfq_id: str
    title: str = "Request for Quotation: Medical Consumables"
    buyer: str = "Saahil Welfare Hospital"
    status: str = RFQStatus.RFQ_SENT.value
    number_of_quotes_received: int = 0
    quotes: List[QuoteRecord] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)


class MockDatabase:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.rfqs: Dict[str, RFQRecord] = {}
        self.load()

    def load(self) -> None:
        source = self.db_path if self.db_path.exists() else EXAMPLE_DB_PATH
        if source.exists():
            data = json.loads(source.read_text(encoding="utf-8"))
            self.rfqs = {k: RFQRecord(**v) for k, v in data.get("rfqs", {}).items()}
            return
        self.seed_defaults()

    def seed_defaults(self) -> None:
        default_rfq = RFQRecord(
            rfq_id="RFQ-SWH-2026-014",
            title="Request for Quotation: Medical Consumables",
            buyer="Saahil Welfare Hospital",
            status=RFQStatus.RFQ_SENT.value,
            number_of_quotes_received=0,
            quotes=[],
            created_at=_now(),
            updated_at=_now(),
        )
        self.rfqs = {default_rfq.rfq_id: default_rfq}
        self.save()

    def save(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "pipeline": PIPELINE_STAGES,
            "updated_at": _now(),
            "rfqs": {k: v.model_dump() for k, v in self.rfqs.items()},
        }
        self.db_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def get_rfq(self, rfq_id: str) -> Optional[RFQRecord]:
        return self.rfqs.get(rfq_id)

    def list_rfqs(self) -> List[RFQRecord]:
        return list(self.rfqs.values())

    def create_rfq(
        self,
        rfq_id: str,
        title: str = "Request for Quotation: Medical Consumables",
        buyer: str = "Saahil Welfare Hospital",
        status: str | RFQStatus = RFQStatus.REQUEST_RECEIVED,
    ) -> RFQRecord:
        status_val = status.value if isinstance(status, RFQStatus) else str(status)
        now_ts = _now()
        record = RFQRecord(
            rfq_id=rfq_id,
            title=title,
            buyer=buyer,
            status=status_val,
            number_of_quotes_received=0,
            quotes=[],
            created_at=now_ts,
            updated_at=now_ts,
        )
        self.rfqs[rfq_id] = record
        self.save()
        return record

    def update_status(
        self,
        rfq_id: str,
        status: str | RFQStatus,
        quotes_received: Optional[int] = None,
        new_quotes: Optional[List[QuoteRecord]] = None,
    ) -> RFQRecord:
        status_val = status.value if isinstance(status, RFQStatus) else str(status)
        record = self.rfqs.get(rfq_id)
        now_ts = _now()
        if not record:
            record = RFQRecord(
                rfq_id=rfq_id,
                status=status_val,
                created_at=now_ts,
                updated_at=now_ts,
            )
            self.rfqs[rfq_id] = record

        record.status = status_val
        record.updated_at = now_ts
        if quotes_received is not None:
            record.number_of_quotes_received = quotes_received
        if new_quotes is not None:
            # Avoid duplicate file paths
            existing_paths = {q.file_path for q in record.quotes}
            for q in new_quotes:
                if q.file_path not in existing_paths:
                    record.quotes.append(q)
                    existing_paths.add(q.file_path)
            record.number_of_quotes_received = len(record.quotes)

        self.save()
        return record

    def reset(self) -> None:
        self.seed_defaults()


# Global singleton instance
db = MockDatabase()
