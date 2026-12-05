"""Comparative statement as .xlsx (sheets: Comparative Statement, Flags).

Layout ported from the comparitive-statement branch. Values are copied from the saved run;
nothing is recalculated here. Written with the standard library, so no extra package is needed.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape, quoteattr

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006"

# fonts: 0 normal, 1 bold, 2 title, 3 green bold, 4 red bold, 5 amber bold
FONTS = [("1D2433", False, 10), ("1D2433", True, 10), ("1D2433", True, 13),
         ("166534", True, 10), ("B42318", True, 10), ("B45309", True, 10)]
FILLS = [None, "F2F4F7", "DCFCE7", "FEE4E2", "FEF3C7"]  # none, header, green, red, amber
# style name -> (font, fill, border, number format)
STYLES = {
    "plain": (0, 0, 0, 0), "title": (2, 0, 0, 0), "head": (1, 1, 1, 0),
    "text": (0, 0, 1, 0), "int": (0, 0, 1, 3), "dec": (0, 0, 1, 4),
    "bold_int": (1, 0, 1, 3), "bold_dec": (1, 0, 1, 4),
    "low_int": (3, 2, 1, 3), "low_dec": (3, 2, 1, 4),
    "ok": (3, 2, 1, 0), "block": (4, 3, 1, 0), "warn": (5, 4, 1, 0),
}
ORDER = list(STYLES)


def _col(n: int) -> str:
    name = ""
    while n:
        n, r = divmod(n - 1, 26)
        name = chr(65 + r) + name
    return name


class Sheet:
    def __init__(self, name: str, widths: list[float]):
        self.name, self.widths = name, widths
        self.cells: dict[tuple[int, int], tuple[object, str]] = {}
        self.merges: list[str] = []

    def put(self, row, col, value, style="text", span=1, down=1):
        if value is None or value == "":
            value = "-"
        if isinstance(value, (int, float)) and style in ("text", "bold", "low"):
            prefix = "" if style == "text" else style + "_"
            style = prefix + ("int" if float(value).is_integer() else "dec")
        elif style == "bold":
            style = "text"
        elif style == "low":
            style = "ok"
        self.cells[(row, col)] = (value, style)
        if span > 1 or down > 1:
            for r in range(row, row + down):
                for c in range(col, col + span):
                    self.cells.setdefault((r, c), (None, style))
            self.merges.append(f"{_col(col)}{row}:{_col(col + span - 1)}{row + down - 1}")

    def xml(self) -> str:
        rows: dict[int, list[str]] = {}
        for (r, c), (value, style) in sorted(self.cells.items()):
            ref, s = f"{_col(c)}{r}", ORDER.index(style)
            if value is None:
                cell = f'<c r="{ref}" s="{s}"/>'
            elif isinstance(value, (int, float)):
                cell = f'<c r="{ref}" s="{s}"><v>{value}</v></c>'
            else:  # inline string: supplier text is never read as a formula
                clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))
                cell = (f'<c r="{ref}" s="{s}" t="inlineStr"><is><t xml:space="preserve">'
                        f'{escape(clean)}</t></is></c>')
            rows.setdefault(r, []).append(cell)
        cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                       for i, w in enumerate(self.widths, 1))
        data = "".join(f'<row r="{r}">{"".join(v)}</row>' for r, v in sorted(rows.items()))
        merges = "".join(f'<mergeCell ref="{m}"/>' for m in self.merges)
        if merges:
            merges = f'<mergeCells count="{len(self.merges)}">{merges}</mergeCells>'
        return f'<worksheet xmlns="{NS}"><cols>{cols}</cols><sheetData>{data}</sheetData>{merges}</worksheet>'


def _styles_xml() -> str:
    fonts = "".join(f'<font>{"<b/>" if b else ""}<sz val="{size}"/><color rgb="FF{rgb}"/>'
                    f'<name val="Calibri"/></font>' for rgb, b, size in FONTS)
    fills = '<fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    fills += "".join(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{c}"/></patternFill></fill>'
                     for c in FILLS[1:])
    side = '<{0} style="thin"><color rgb="FFD0D5DD"/></{0}>'
    borders = ("<border/><border>" +
               "".join(side.format(n) for n in ("left", "right", "top", "bottom")) + "</border>")
    xfs = "".join(
        f'<xf numFmtId="{fmt}" fontId="{font}" fillId="{fill + 1 if fill else 0}" borderId="{border}" '
        f'applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        f'<alignment vertical="top" wrapText="{0 if name == "title" else 1}"/></xf>'
        for name, (font, fill, border, fmt) in STYLES.items())
    return (f'<styleSheet xmlns="{NS}"><fonts count="{len(FONTS)}">{fonts}</fonts>'
            f'<fills count="{len(FILLS) + 1}">{fills}</fills><borders count="2">{borders}</borders>'
            '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
            f'<cellXfs count="{len(STYLES)}">{xfs}</cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>')


def _package(sheets: list[Sheet]) -> bytes:
    main = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    types = (f'<Types xmlns="{PKG}/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             f'<Override PartName="/xl/workbook.xml" ContentType="{main}.sheet.main+xml"/>'
             f'<Override PartName="/xl/styles.xml" ContentType="{main}.styles+xml"/>')
    rels, entries = "", ""
    for i, sheet in enumerate(sheets, 1):
        types += f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{main}.worksheet+xml"/>'
        rels += f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        entries += f'<sheet name={quoteattr(sheet.name)} sheetId="{i}" r:id="rId{i}"/>'
    rels += f'<Relationship Id="rId{len(sheets) + 1}" Type="{REL}/styles" Target="styles.xml"/>'
    parts = {
        "[Content_Types].xml": types + "</Types>",
        "_rels/.rels": (f'<Relationships xmlns="{PKG}/relationships"><Relationship Id="rId1" '
                        f'Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        "xl/workbook.xml": f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>{entries}</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PKG}/relationships">{rels}</Relationships>',
        "xl/styles.xml": _styles_xml(),
        **{f"xl/worksheets/sheet{i}.xml": s.xml() for i, s in enumerate(sheets, 1)},
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + body)
    return out.getvalue()


def build_comparative_workbook(run: dict) -> bytes:
    result, rfq = run["result"], run["rfq"]["parsed"]
    suppliers = result["suppliers"]
    names = [s["supplier"] for s in suppliers]

    ws = Sheet("Comparative Statement", [7, 42, 14, 10] + [15, 16] * len(names))
    ws.put(1, 1, "Vendor Assistance - Comparative Statement", "title")
    ws.put(2, 1, f'{rfq["rfq_ref"]} | {rfq["buyer"]} | Currency: {result["currency"]} | '
                 f'{len(names)} quotes | Run {run["run_id"]}', "plain")
    for col, label in enumerate(["S.No", "Item", "Unit", "Qty"], 1):
        ws.put(4, col, label, "head", down=2)
    for i, name in enumerate(names):
        col = 5 + i * 2
        ws.put(4, col, name, "head", span=2)
        ws.put(5, col, "Rate", "head")
        ws.put(5, col + 1, "Amount", "head")

    r = 6
    for row in result["rows"]:
        ws.put(r, 1, row["item_no"])
        ws.put(r, 2, row["description"])
        ws.put(r, 3, row["unit"])
        ws.put(r, 4, row["quantity"])
        for i, name in enumerate(names):
            cell = row["cells"].get(name, {})
            ws.put(r, 5 + i * 2, cell.get("unit_price"), "low" if cell.get("is_lowest") else "text")
            ws.put(r, 6 + i * 2, cell.get("amount"))
        r += 1

    summary = [
        ("Total (recomputed)", lambda s: s["recomputed_total"], lambda s: "bold"),
        ("Total (as quoted)", lambda s: s["stated_total"], lambda s: "text"),
        ("Payment terms", lambda s: s["payment_terms"], lambda s: "text"),
        ("Delivery", lambda s: s["delivery_terms"], lambda s: "text"),
        ("Validity", lambda s: s["validity"], lambda s: "text"),
        ("Result", lambda s: f'Rank {s["rank"]}' if s["eligible"] else "Not eligible",
         lambda s: "ok" if s["eligible"] else "block"),
    ]
    for label, value, style in summary:
        ws.put(r, 1, label, "head", span=4)
        for i, s in enumerate(suppliers):
            ws.put(r, 5 + i * 2, value(s), style(s), span=2)
        r += 1

    flags = Sheet("Flags", [30, 12, 26, 9, 16, 70])
    flags.put(1, 1, f'Flags - {rfq["rfq_ref"]} ({len(result["flags"])})', "title")
    for col, label in enumerate(["Supplier", "Severity", "Code", "Item", "Field", "Message"], 1):
        flags.put(3, col, label, "head")
    for n, f in enumerate(result["flags"], 4):
        flags.put(n, 1, f["supplier"])
        flags.put(n, 2, f["severity"], "block" if f["severity"] == "blocking" else "warn")
        flags.put(n, 3, f["code"])
        flags.put(n, 4, f["item_no"])
        flags.put(n, 5, f["field"])
        flags.put(n, 6, f["message"])
    if not result["flags"]:
        flags.put(4, 1, "No issues found.", "plain")

    return _package([ws, flags])
