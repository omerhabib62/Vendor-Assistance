"""Generate synthetic demo data: 2 quote PDFs + expected (ground-truth) JSON.
All organisations are fictional. Run: python scripts/make_data.py
"""
import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

RFQ = {
    "rfq_ref": "RFQ-SWH-2026-014",
    "buyer": "Saahil Welfare Hospital",
    "rfq_date": "2026-12-01",
    "currency": "PKR",
    "items": [
        {"item_no": 1, "description": "Surgical gloves, latex, powder-free, size 7.5", "unit": "Box of 100", "quantity": 200},
        {"item_no": 2, "description": "Disposable syringe 5 ml with needle", "unit": "Box of 100", "quantity": 150},
        {"item_no": 3, "description": "Face mask, 3-ply, ear-loop", "unit": "Box of 50", "quantity": 300},
        {"item_no": 4, "description": "Hand sanitizer, 70% alcohol, 500 ml", "unit": "Bottle", "quantity": 120},
        {"item_no": 5, "description": "Gauze roll, 10 cm x 4 m", "unit": "Roll", "quantity": 400},
    ],
}


def li(n, desc, unit, qty, price, rfq_no=None):
    return {"line_no": n, "description": desc, "rfq_item_no": rfq_no or n, "quantity": qty,
            "unit": unit, "unit_price": price, "line_total": qty * price}


ALNOOR = {
    "supplier_name": "Al-Noor Medical Traders",
    "supplier_email": "sales@alnoor-medical.example",
    "quote_ref": "ANMT/Q/1187",
    "quote_date": "2026-12-03",
    "rfq_ref": "RFQ-SWH-2026-014",
    "currency": "PKR",
    "line_items": [
        li(1, "Latex surgical gloves PF 7.5 (100/box)", "Box", 200, 2450),
        li(2, "Syringe 5cc disposable w/ needle (100/box)", "Box", 150, 1850),
        li(3, "3-ply face mask earloop (50/box)", "Box", 300, 620),
        li(4, "Hand sanitizer 500ml 70% alcohol", "Bottle", 120, 780),
        li(5, "Gauze roll 10cm x 4m", "Roll", 400, 95),
    ],
    "tax_inclusive": True,
    "payment_terms": "30 days after delivery",
    "delivery_terms": "7 working days from PO",
    "validity": "30 days",
}
ALNOOR["stated_total"] = sum(l["line_total"] for l in ALNOOR["line_items"])

MEDLINE = {
    "supplier_name": "MedLine Surgical Supplies",
    "supplier_email": "quotes@medline-surgical.example",
    "quote_ref": "MSS-2026-0452",
    "quote_date": "2026-12-04",
    "rfq_ref": "RFQ-SWH-2026-014",
    "currency": "PKR",
    "line_items": [
        li(1, "Surgical Gloves Latex PF Size 7.5 - Box/100", "Box", 200, 2380),
        li(2, "Disposable Syringe 5ml with Needle - Box/100", "Box", 150, 1900),
        li(3, "Face Mask 3 Ply Ear Loop - Box/50", "Box", 300, 590),
        li(4, "Hand Sanitizer 500ml (70% Alcohol)", "Bottle", 120, 810),
        li(5, "Gauze Roll 10cm x 4m", "Roll", 400, 90),
    ],
    "tax_inclusive": True,
    "payment_terms": "50% advance, 50% on delivery",
    "delivery_terms": "10 days from PO",
    "validity": "15 days",
}
MEDLINE["stated_total"] = sum(l["line_total"] for l in MEDLINE["line_items"])

# Deliberate errors: no gauze (item 5), stated total wrong (digits transposed), no payment terms.
CRESCENT = {
    "supplier_name": "Crescent Pharma Distributors",
    "supplier_email": "info@crescent-pharma.example",
    "quote_ref": "CPD-Q-2291",
    "quote_date": "2026-12-04",
    "rfq_ref": "RFQ-SWH-2026-014",
    "currency": "PKR",
    "line_items": [
        li(1, "Gloves latex surgical PF size 7.5, box 100", "Box", 200, 2300),
        li(2, "Syringe 5 ml disposable, box 100", "Box", 150, 1800),
        li(3, "Mask 3-ply earloop, box 50", "Box", 300, 640),
        li(4, "Sanitizer 500 ml", "Bottle", 120, 760),
    ],
    "tax_inclusive": True,
    "payment_terms": None,
    "delivery_terms": "5 days",
    "validity": "30 days",
}
CRESCENT_TRUE = sum(l["line_total"] for l in CRESCENT["line_items"])  # 1,013,200
CRESCENT["stated_total"] = 1031200  # deliberate error


def fmt(n):
    return f"{n:,.0f}"


def draw_quote_pdf(path, q, header_lines, footer_lines, stated_total):
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    y = h - 50
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, y, q["supplier_name"].upper())
    y -= 18
    c.setFont("Helvetica", 9)
    for line in header_lines:
        c.drawString(50, y, line)
        y -= 13
    y -= 10
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "QUOTATION")
    y -= 20
    c.setFont("Helvetica", 9)
    for k, v in [("Quotation No:", q["quote_ref"]), ("Date:", q["quote_date"]),
                 ("Your Ref:", q["rfq_ref"]), ("To:", "Procurement Office, Saahil Welfare Hospital")]:
        c.drawString(50, y, k)
        c.drawString(140, y, v)
        y -= 13
    y -= 12
    cols = [50, 80, 330, 380, 440, 500]
    c.setFont("Helvetica-Bold", 9)
    for x, t in zip(cols, ["S.No", "Description", "Unit", "Qty", "Rate (PKR)", "Amount (PKR)"]):
        c.drawString(x, y, t)
    y -= 5
    c.line(50, y, 560, y)
    y -= 13
    c.setFont("Helvetica", 9)
    for l in q["line_items"]:
        c.drawString(cols[0], y, str(l["line_no"]))
        c.drawString(cols[1], y, l["description"][:48])
        c.drawString(cols[2], y, l["unit"])
        c.drawString(cols[3], y, str(l["quantity"]))
        c.drawString(cols[4], y, fmt(l["unit_price"]))
        c.drawString(cols[5], y, fmt(l["line_total"]))
        y -= 14
    c.line(50, y + 4, 560, y + 4)
    y -= 10
    c.setFont("Helvetica-Bold", 10)
    c.drawString(380, y, "Grand Total (PKR):")
    c.drawString(500, y, fmt(stated_total))
    y -= 14
    c.setFont("Helvetica", 8)
    c.drawString(380, y, "Prices inclusive of GST")
    y -= 28
    c.setFont("Helvetica-Bold", 9)
    c.drawString(50, y, "Terms & Conditions")
    y -= 14
    c.setFont("Helvetica", 9)
    for line in footer_lines:
        c.drawString(50, y, line)
        y -= 13
    c.setFont("Helvetica-Oblique", 7)
    c.drawString(50, 40, "Synthetic demo data. Organisation is fictional.")
    c.save()


def main():
    (DATA / "expected").mkdir(parents=True, exist_ok=True)
    (DATA / "quotes").mkdir(parents=True, exist_ok=True)

    draw_quote_pdf(
        DATA / "quotes" / "02_medline_quote.pdf", MEDLINE,
        ["Plot 14-C, Sector 23, Korangi Industrial Area, Karachi", "Tel: 021-0000000 | quotes@medline-surgical.example"],
        ["1. Payment: 50% advance, 50% on delivery", "2. Delivery: 10 days from PO",
         "3. Validity: 15 days", "4. Prices are inclusive of GST"],
        MEDLINE["stated_total"],
    )
    draw_quote_pdf(
        DATA / "quotes" / "03_crescent_quote.pdf", CRESCENT,
        ["Shop 7, Denso Hall Market, Saddar, Karachi", "Tel: 021-0000001 | info@crescent-pharma.example"],
        ["1. Delivery: 5 days", "2. Validity: 30 days", "3. Prices inclusive of GST"],
        CRESCENT["stated_total"],
    )

    out = {"rfq.json": RFQ, "01_alnoor.json": ALNOOR, "02_medline.json": MEDLINE, "03_crescent.json": CRESCENT}
    for name, obj in out.items():
        (DATA / "expected" / name).write_text(json.dumps(obj, indent=2), encoding="utf-8")

    print("Al-Noor total", fmt(ALNOOR["stated_total"]))
    print("MedLine total", fmt(MEDLINE["stated_total"]))
    print("Crescent true", fmt(CRESCENT_TRUE), "stated", fmt(CRESCENT["stated_total"]))


if __name__ == "__main__":
    main()
