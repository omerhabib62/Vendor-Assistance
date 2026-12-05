"""Run the local model on the sample files and diff against ground truth.
Usage (cmd):  python scripts\\check_extraction.py
Prints every field where the model differs from data/expected/*.json. Fix the prompt until clean.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.extract.extractor import EXPECTED, extract_quote, extract_rfq  # noqa: E402

PAIRS = [("data/quotes/01_alnoor_email.txt", "01_alnoor.json"),
         ("data/quotes/02_medline_quote.pdf", "02_medline.json"),
         ("data/quotes/03_crescent_quote.pdf", "03_crescent.json")]

NUMERIC = {"quantity", "unit_price", "line_total", "stated_total", "rfq_item_no"}
SKIP = {"description", "unit", "supplier_email"}  # free text; not used by the engine


def diff(got, exp, path=""):
    out = []
    if isinstance(exp, dict):
        for k, v in exp.items():
            if k in SKIP:
                continue
            out += diff(got.get(k) if isinstance(got, dict) else None, v, f"{path}.{k}")
    elif isinstance(exp, list):
        if not isinstance(got, list) or len(got) != len(exp):
            return [f"{path}: expected {len(exp)} items, got {len(got) if isinstance(got, list) else got}"]
        for i, (g, e) in enumerate(zip(got, exp)):
            out += diff(g, e, f"{path}[{i}]")
    else:
        key = path.rsplit(".", 1)[-1]
        if key in NUMERIC and got is not None and exp is not None:
            if abs(float(got) - float(exp)) > 0.01:
                out.append(f"{path}: expected {exp}, got {got}")
        elif key in {"payment_terms", "delivery_terms", "validity"}:
            if (got is None) != (exp is None):
                out.append(f"{path}: expected {exp!r}, got {got!r}")
        elif key == "supplier_name" and isinstance(got, str) and got.lower() == exp.lower():
            pass  # letter case only (PDF letterheads are often ALL CAPS)
        elif got != exp:
            out.append(f"{path}: expected {exp!r}, got {got!r}")
    return out


def main():
    log = []
    rfq = extract_rfq(ROOT / "data/rfq/rfq_email.txt", log)
    exp_rfq = json.loads((EXPECTED / "rfq.json").read_text(encoding="utf-8"))
    problems = diff(rfq.model_dump(), exp_rfq, "rfq")
    for f, e in PAIRS:
        q = extract_quote(ROOT / f, rfq, [])
        problems += diff(q.model_dump(), json.loads((EXPECTED / e).read_text(encoding="utf-8")), Path(f).stem)
    print("\n".join(problems) if problems else "All fields match ground truth.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
