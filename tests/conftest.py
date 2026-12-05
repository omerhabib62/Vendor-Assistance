import pytest

from app import api
from app.extract import extractor


@pytest.fixture
def sandbox(monkeypatch, tmp_path):
    """Fixture-mode API with its own mock DB, archive and runs folder."""
    monkeypatch.setattr(extractor, "MODE", "fixture")
    monkeypatch.setattr(api, "DB_PATH", tmp_path / "mock_db.json")
    monkeypatch.setattr(api, "ARCHIVE", tmp_path / "archive")
    monkeypatch.setattr(api, "RUNS", tmp_path / "runs")
    return tmp_path
