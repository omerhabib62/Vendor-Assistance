import io
import zipfile
from xml.etree import ElementTree

from app import api
from app.export.xlsx import build_comparative_workbook


def test_workbook_matches_run(sandbox):
    api.flow_draft("PR-2026-101")
    api.flow_sent("PR-2026-101")
    api.flow_collect("PR-2026-101", "sample")
    run = api.flow_compare("PR-2026-101")
    z = zipfile.ZipFile(io.BytesIO(build_comparative_workbook(run)))
    for name in z.namelist():
        ElementTree.fromstring(z.read(name))  # every part is well-formed
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    for expected in ("<v>1071200.0</v>", "<v>1085100.0</v>", "Rank 1", "Not eligible"):
        assert expected in sheet
    assert "MISSING_ITEM" in z.read("xl/worksheets/sheet2.xml").decode()
