import io
import zipfile
from xml.etree import ElementTree

from app import api
from app.export.xlsx import build_comparative_workbook
from app.extract import extractor


def test_workbook_matches_run(monkeypatch, tmp_path):
    monkeypatch.setattr(extractor, "MODE", "fixture")
    monkeypatch.setattr(api, "RUNS", tmp_path)
    run = api.run_pipeline(api.SAMPLE)
    z = zipfile.ZipFile(io.BytesIO(build_comparative_workbook(run)))
    for name in z.namelist():
        ElementTree.fromstring(z.read(name))  # every part is well-formed
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    for expected in ("<v>1071200.0</v>", "<v>1085100.0</v>", "Rank 1", "Not eligible"):
        assert expected in sheet
    assert "MISSING_ITEM" in z.read("xl/worksheets/sheet2.xml").decode()
