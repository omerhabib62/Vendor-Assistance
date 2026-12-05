import pytest
from fastapi.testclient import TestClient

from app import api

PR = "PR-2026-101"


@pytest.fixture
def client(sandbox):
    return TestClient(api.app)


def post(client, path, status=200):
    r = client.post(path)
    assert r.status_code == status, r.text
    return r.json()


def walk_to_quotes(client):
    for step in ("draft", "sent", "collect"):
        post(client, f"/api/flow/{PR}/{step}")


def test_full_status_chain(client):
    walk_to_quotes(client)
    run = post(client, f"/api/flow/{PR}/compare")

    by_name = {s["supplier"]: s for s in run["result"]["suppliers"]}
    assert (by_name["MedLine Surgical Supplies"]["rank"],
            by_name["MedLine Surgical Supplies"]["recomputed_total"]) == (1, 1071200)
    assert (by_name["Al-Noor Medical Traders"]["rank"],
            by_name["Al-Noor Medical Traders"]["recomputed_total"]) == (2, 1085100)
    assert not by_name["Crescent Pharma Distributors"]["eligible"]
    assert [(f["supplier"], f["code"]) for f in run["result"]["flags"]] == [
        ("Crescent Pharma Distributors", c)
        for c in ("MISSING_ITEM", "TOTAL_MISMATCH", "MISSING_PAYMENT_TERMS")]

    compared = api.get_db().get_request(PR)
    assert compared.status == "COMPARED"
    assert (compared.comparison.supplier, compared.comparison.total) == ("MedLine Surgical Supplies", 1071200)

    post(client, f"/api/runs/{run['run_id']}/approve?approver=Areeba")
    done = api.get_db().get_request(PR)
    assert (done.status, done.approval.approver) == ("PO_APPROVED", "Areeba")
    assert done.approval.at
    assert [h.status for h in done.history] == api.PIPELINE_STAGES
    assert client.get(f"/api/runs/{run['run_id']}/export.xlsx").status_code == 200


def test_steps_cannot_be_skipped(client):
    for step in ("sent", "collect", "compare"):
        post(client, f"/api/flow/{PR}/{step}", 409)
    post(client, "/api/runs/sample", 409)
    assert api.get_db().get_request(PR).status == "REQUEST_RECEIVED"


def test_only_current_run_can_be_approved(client):
    walk_to_quotes(client)
    old = post(client, f"/api/flow/{PR}/compare")
    new = post(client, f"/api/flow/{PR}/compare")
    post(client, f"/api/runs/{old['run_id']}/approve", 409)
    post(client, f"/api/runs/{new['run_id']}/approve")
    post(client, f"/api/flow/{PR}/compare", 409)


def test_imap_without_credentials_collects_nothing(client, monkeypatch):
    monkeypatch.delenv("IMAP_USER", raising=False)
    post(client, f"/api/flow/{PR}/draft")
    post(client, f"/api/flow/{PR}/sent")
    post(client, f"/api/flow/{PR}/collect?source=imap", 400)
    assert api.get_db().get_request(PR).number_of_quotes_received == 0


def test_no_code_can_send_email():
    sources = "".join(p.read_text(encoding="utf-8") for p in (api.ROOT / "app").rglob("*.py"))
    assert "smtplib" not in sources
