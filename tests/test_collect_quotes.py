"""Tests for Step 3a: Collect quotes and mock database update.

Pipeline: REQUEST_RECEIVED → RFQ_DRAFTED → RFQ_SENT → QUOTES_RECEIVED → COMPARED → PO_APPROVED
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from app.intake.collector import (
    DEFAULT_RFQ,
    collect_quotes_from_sample,
    extract_rfq_ref,
    safe_filename,
    save_quote_to_archive,
)
from app.mock_db import MockDatabase, RFQRecord, RFQStatus, PIPELINE_STAGES


@pytest.fixture
def temp_dir():
    d = Path(tempfile.mkdtemp(prefix="test_step3a_"))
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def mock_database(temp_dir):
    db_file = temp_dir / "data" / "mock_db.json"
    return MockDatabase(db_path=db_file)


def test_pipeline_stages_order():
    """Verify exact pipeline lifecycle states."""
    expected = [
        "REQUEST_RECEIVED",
        "RFQ_DRAFTED",
        "RFQ_SENT",
        "QUOTES_RECEIVED",
        "COMPARED",
        "PO_APPROVED",
    ]
    assert PIPELINE_STAGES == expected
    assert RFQStatus.QUOTES_RECEIVED.value == "QUOTES_RECEIVED"


def test_extract_rfq_ref():
    """Verify RFQ number detection from subject and body strings."""
    assert extract_rfq_ref("RE: RFQ-SWH-2026-014 - Request for Quotation: Medical Consumables") == "RFQ-SWH-2026-014"
    assert extract_rfq_ref("Quote regarding RFQ-ABC-1234") == "RFQ-ABC-1234"
    assert extract_rfq_ref("No ref here", default=DEFAULT_RFQ) == DEFAULT_RFQ
    assert extract_rfq_ref("") == DEFAULT_RFQ


def test_mock_database_initialization(mock_database):
    """Initial mock DB should seed default RFQ in RFQ_SENT state."""
    rfq = mock_database.get_rfq("RFQ-SWH-2026-014")
    assert rfq is not None
    assert rfq.status == RFQStatus.RFQ_SENT.value
    assert rfq.number_of_quotes_received == 0


def test_collect_quotes_from_sample(temp_dir, mock_database):
    """Step 3a test: collect replies (text and PDF), save to archive/<rfq_id>/, and update DB."""
    archive_dir = temp_dir / "archive"
    sample_dir = Path(__file__).resolve().parent.parent / "data" / "quotes"

    result = collect_quotes_from_sample(
        sample_dir=sample_dir,
        archive_base=archive_dir,
        database=mock_database,
        rfq_id="RFQ-SWH-2026-014",
    )

    # 1. Verify returned result
    assert result["rfq_id"] == "RFQ-SWH-2026-014"
    assert result["status"] == RFQStatus.QUOTES_RECEIVED.value
    assert result["number_of_quotes_received"] == 3

    # 2. Verify files are saved in archive under RFQ number
    rfq_archive = archive_dir / "RFQ-SWH-2026-014"
    assert rfq_archive.exists()
    archived_files = [p.name for p in rfq_archive.iterdir()]
    assert "01_alnoor_email.txt" in archived_files
    assert "02_medline_quote.pdf" in archived_files
    assert "03_crescent_quote.pdf" in archived_files

    # 3. Verify mock database record is updated
    updated_rfq = mock_database.get_rfq("RFQ-SWH-2026-014")
    assert updated_rfq is not None
    assert updated_rfq.status == "QUOTES_RECEIVED"
    assert updated_rfq.number_of_quotes_received == 3
    assert len(updated_rfq.quotes) == 3

    types = {q.file_type for q in updated_rfq.quotes}
    assert "text" in types
    assert "pdf" in types


def test_pipeline_transitions(mock_database):
    """Test full status transitions from REQUEST_RECEIVED to PO_APPROVED."""
    rfq_id = "RFQ-TEST-2026-001"
    # Step 1: REQUEST_RECEIVED
    r1 = mock_database.create_rfq(rfq_id=rfq_id, status=RFQStatus.REQUEST_RECEIVED)
    assert r1.status == "REQUEST_RECEIVED"

    # Step 2: RFQ_DRAFTED -> RFQ_SENT
    r2 = mock_database.update_status(rfq_id, RFQStatus.RFQ_DRAFTED)
    assert r2.status == "RFQ_DRAFTED"
    r3 = mock_database.update_status(rfq_id, RFQStatus.RFQ_SENT)
    assert r3.status == "RFQ_SENT"

    # Step 3a: QUOTES_RECEIVED
    r4 = mock_database.update_status(rfq_id, RFQStatus.QUOTES_RECEIVED, quotes_received=3)
    assert r4.status == "QUOTES_RECEIVED"
    assert r4.number_of_quotes_received == 3

    # Step 4: COMPARED
    r5 = mock_database.update_status(rfq_id, RFQStatus.COMPARED)
    assert r5.status == "COMPARED"

    # Step 5: PO_APPROVED
    r6 = mock_database.update_status(rfq_id, RFQStatus.PO_APPROVED)
    assert r6.status == "PO_APPROVED"
