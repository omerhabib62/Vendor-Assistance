"""Thin demo CLI.

Usage::

    python -m vendor_assist.cli rfq tests/fixtures/requisition.txt
    python -m vendor_assist.cli quotes --rfq rfq.json A.txt B.txt C.pdf
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .llm import GeminiClient
from .review import list_review_fields
from .schemas import Quote, QuoteExtractionError, QuoteInput, RFQ
from .step1_rfq import extract_rfq
from .step2_quotes import extract_quotes


def _print_rfq(rfq: RFQ) -> None:
    print(f"{'ITEM':8} {'QTY':>8} {'UNIT':10} DESCRIPTION")
    print("-" * 78)
    for item in rfq.items:
        quantity = str(item.quantity) if item.quantity is not None else "?"
        unit = item.unit or "?"
        print(f"{item.item_id:8} {quantity:>8} {unit:10} {item.description}")
        if item.specs:
            print(f"{'':28}specs: {item.specs}")
    print()
    print(f"required_by: {rfq.required_by}")
    print(f"delivery_location: {rfq.delivery_location}")
    print(f"notes: {rfq.notes}")
    review = list_review_fields(rfq)
    print(f"needs_review: {review if review else 'none'}")


def _print_quotes(results: list[Quote | QuoteExtractionError]) -> None:
    for index, result in enumerate(results, start=1):
        print("=" * 78)
        if isinstance(result, QuoteExtractionError):
            print(f"QUOTE {index}: EXTRACTION ERROR")
            print(f"  supplier: {result.supplier_name}  source: {result.source}")
            print(f"  error: {result.error}")
            continue

        print(
            f"QUOTE {index}: {result.supplier_name or 'unknown supplier'} "
            f"({result.source}, {result.currency or 'currency ?'})"
        )
        print(
            f"  stated_total={result.stated_total} "
            f"payment_terms={result.payment_terms!r} "
            f"delivery={result.delivery_time!r} validity={result.validity!r}"
        )
        for line in result.lines:
            match = line.matched_item_id or line.match_status
            print(
                f"  {line.line_no:>2}. {line.description} | "
                f"qty={line.quantity} unit_price={line.unit_price} "
                f"line_total={line.stated_line_total} -> {match}"
            )
            if line.match_reason:
                print(f"      reason: {line.match_reason}")
            if line.needs_review:
                print(f"      review: {line.needs_review}")
        print(f"  needs_review: {list_review_fields(result) or 'none'}")


def _cmd_rfq(args: argparse.Namespace) -> int:
    text = Path(args.input).read_text(encoding="utf-8")
    rfq = extract_rfq(text, GeminiClient())
    _print_rfq(rfq)
    out = Path(args.out)
    out.write_text(rfq.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nwrote {out}")
    return 0


def _cmd_quotes(args: argparse.Namespace) -> int:
    rfq = RFQ.model_validate_json(Path(args.rfq).read_text(encoding="utf-8"))
    inputs = [
        QuoteInput(
            source="pdf" if Path(name).suffix.lower() == ".pdf" else "text",
            path=name,
        )
        for name in args.files
    ]
    results = extract_quotes(
        inputs,
        rfq,
        GeminiClient(),
        allow_unresolved=args.allow_unresolved,
    )
    _print_quotes(results)
    payload = [result.model_dump(mode="json") for result in results]
    out = Path(args.out)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nwrote {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vendor_assist")
    sub = parser.add_subparsers(dest="command", required=True)

    rfq_parser = sub.add_parser("rfq", help="extract an RFQ from a requisition email")
    rfq_parser.add_argument("input", help="path to the pasted requisition text")
    rfq_parser.add_argument("--out", default="rfq.json", help="output JSON path")
    rfq_parser.set_defaults(func=_cmd_rfq)

    quotes_parser = sub.add_parser("quotes", help="extract supplier quotes")
    quotes_parser.add_argument("--rfq", required=True, help="path to rfq.json")
    quotes_parser.add_argument("files", nargs="+", help="quote .txt/.pdf files")
    quotes_parser.add_argument("--out", default="quotes.json", help="output JSON path")
    quotes_parser.add_argument(
        "--allow-unresolved",
        action="store_true",
        help="run even if RFQ item quantity/description is still flagged",
    )
    quotes_parser.set_defaults(func=_cmd_quotes)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
