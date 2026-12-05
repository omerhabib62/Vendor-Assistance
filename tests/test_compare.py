import json
from pathlib import Path

import pytest

from app.engine.compare import compare
from app.models import QuoteExtraction, Rfq

EXP = Path(__file__).resolve().parent.parent / "data" / "expected"


def load(name):
    return json.loads((EXP / name).read_text(encoding="utf-8"))


@pytest.fixture
def rfq():
    return Rfq(**load("rfq.json"))


@pytest.fixture
def quotes():
    return [QuoteExtraction(**load(n)) for n in ("01_alnoor.json", "02_medline.json", "03_crescent.json")]


def codes(result, supplier):
    return {f.code for f in result.flags if f.supplier == supplier}


def test_recomputed_totals(rfq, quotes):
    r = compare(rfq, quotes)
    t = {s.supplier: s.recomputed_total for s in r.suppliers}
    assert t["Al-Noor Medical Traders"] == 1_085_100
    assert t["MedLine Surgical Supplies"] == 1_071_200
    assert t["Crescent Pharma Distributors"] == 1_013_200


def test_clean_quotes_have_no_flags(rfq, quotes):
    r = compare(rfq, quotes)
    assert codes(r, "Al-Noor Medical Traders") == set()
    assert codes(r, "MedLine Surgical Supplies") == set()


def test_crescent_errors_flagged(rfq, quotes):
    r = compare(rfq, quotes)
    assert codes(r, "Crescent Pharma Distributors") == {"MISSING_ITEM", "TOTAL_MISMATCH", "MISSING_PAYMENT_TERMS"}
    missing = [f for f in r.flags if f.code == "MISSING_ITEM"]
    assert missing[0].item_no == 5
    mismatch = next(f for f in r.flags if f.code == "TOTAL_MISMATCH")
    assert "1,013,200" in mismatch.message and "1,031,200" in mismatch.message


def test_ranking_excludes_incomplete_quote(rfq, quotes):
    r = compare(rfq, quotes)
    by = {s.supplier: s for s in r.suppliers}
    assert by["MedLine Surgical Supplies"].rank == 1
    assert by["Al-Noor Medical Traders"].rank == 2
    assert by["Crescent Pharma Distributors"].eligible is False
    assert by["Crescent Pharma Distributors"].rank is None


def test_lowest_price_per_item(rfq, quotes):
    r = compare(rfq, quotes)
    lowest = {row.item_no: [s for s, c in row.cells.items() if c.is_lowest] for row in r.rows}
    assert lowest[1] == ["Crescent Pharma Distributors"]
    assert lowest[3] == ["MedLine Surgical Supplies"]
    assert lowest[5] == ["MedLine Surgical Supplies"]


def test_draft_po(rfq, quotes):
    po = compare(rfq, quotes).draft_po
    assert po.status == "DRAFT"
    assert po.supplier == "MedLine Surgical Supplies"
    assert po.total == 1_071_200
    assert len(po.lines) == 5


def test_currency_conflict_blocks(rfq, quotes):
    q = quotes[1].model_copy(update={"currency": "USD"})
    r = compare(rfq, [quotes[0], q])
    assert "CURRENCY_CONFLICT" in codes(r, "MedLine Surgical Supplies")
    assert r.draft_po.supplier == "Al-Noor Medical Traders"


def test_quantity_mismatch_is_warning_and_normalised(rfq, quotes):
    q = quotes[0]
    lines = [l.model_copy(update={"quantity": 100, "line_total": 100 * l.unit_price}) if l.rfq_item_no == 1 else l
             for l in q.line_items]
    stated = sum(l.quantity * l.unit_price for l in lines)
    q2 = q.model_copy(update={"line_items": lines, "stated_total": stated})
    r = compare(rfq, [q2])
    assert codes(r, "Al-Noor Medical Traders") == {"QUANTITY_MISMATCH"}
    assert r.suppliers[0].recomputed_total == 1_085_100  # priced at RFQ qty 200
    assert r.suppliers[0].eligible


def test_no_eligible_supplier_gives_no_po(rfq, quotes):
    r = compare(rfq, [quotes[2]])
    assert r.draft_po is None
