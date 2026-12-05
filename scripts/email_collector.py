#!/usr/bin/env python3
"""Email collector script for Step 3a – Collect quotes.

Suppliers reply to the RFQ by email (text or PDF attachment).
This script picks up the replies and saves them in the archive under the RFQ number
(e.g. archive\\RFQ-SWH-2026-014\\).
It then updates the mock database:
  status -> QUOTES_RECEIVED
  number of quotes received -> <count>

Pipeline flow:
REQUEST_RECEIVED → RFQ_DRAFTED → RFQ_SENT → QUOTES_RECEIVED → COMPARED → PO_APPROVED

Usage (cmd):
  python scripts\\email_collector.py --sample
  python scripts\\email_collector.py --imap
  python scripts\\email_collector.py --status
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.intake.collector import (  # noqa: E402
    ARCHIVE_DIR,
    DEFAULT_RFQ,
    collect_quotes_from_imap,
    collect_quotes_from_sample,
)
from app.mock_db import RFQStatus, db  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(
        description="Step 3a: Collect supplier quotes from email and update mock database."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--sample",
        action="store_true",
        help="Collect quotes from sample data (data/quotes/) [Default if no IMAP credentials]",
    )
    group.add_argument(
        "--imap",
        action="store_true",
        help="Collect quotes from live Gmail IMAP inbox (requires IMAP_USER & IMAP_PASSWORD)",
    )
    group.add_argument(
        "--source",
        type=Path,
        help="Collect quotes from a specified local directory",
    )
    group.add_argument(
        "--status",
        action="store_true",
        help="Print current RFQ status and quotes in mock database without collecting",
    )
    parser.add_argument(
        "--rfq",
        type=str,
        default=DEFAULT_RFQ,
        help=f"RFQ reference identifier (default: {DEFAULT_RFQ})",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        default=ARCHIVE_DIR,
        help="Base archive directory (default: archive/)",
    )
    return parser.parse_args()


def print_db_status():
    print("=" * 60)
    print("MOCK DATABASE - RFQ STATUS")
    print("Pipeline: REQUEST_RECEIVED → RFQ_DRAFTED → RFQ_SENT → QUOTES_RECEIVED → COMPARED → PO_APPROVED")
    print("=" * 60)
    rfqs = db.list_rfqs()
    if not rfqs:
        print("No RFQ records in database.")
        return
    for r in rfqs:
        print(f"RFQ ID:                    {r.rfq_id}")
        print(f"Title:                     {r.title}")
        print(f"Buyer:                     {r.buyer}")
        print(f"Status:                    {r.status}")
        print(f"Number of quotes received: {r.number_of_quotes_received}")
        if r.quotes:
            print("Archived Quotes:")
            for i, q in enumerate(r.quotes, 1):
                supplier_str = f" ({q.supplier_name})" if q.supplier_name else ""
                print(f"  {i}. [{q.file_type.upper()}] {q.filename}{supplier_str} -> {q.file_path}")
        print("-" * 60)


def main():
    args = parse_args()

    if args.status:
        print_db_status()
        return 0

    print("=" * 60)
    print("Step 3a – Collect quotes")
    print("Pipeline: REQUEST_RECEIVED → RFQ_DRAFTED → RFQ_SENT → QUOTES_RECEIVED → COMPARED → PO_APPROVED")
    print("=" * 60)

    # Determine collection mode
    use_imap = args.imap or (
        not args.sample
        and not args.source
        and os.getenv("IMAP_USER")
        and os.getenv("IMAP_PASSWORD")
    )

    if use_imap:
        print(f"[*] Mode: IMAP inbox collection ({os.getenv('IMAP_USER', 'configured user')})")
        try:
            result = collect_quotes_from_imap(archive_base=args.archive, database=db)
            print(f"[+] Total emails processed: {result['total_emails_processed']}")
            print(f"[+] Total files archived:   {result['total_files_archived']}")
            for rfq_ref, info in result["rfqs"].items():
                print(f"[+] RFQ:                     {rfq_ref}")
                print(f"[+] Status updated to:       {info['status']}")
                print(f"[+] Quotes received count:   {info['number_of_quotes_received']}")
                print(f"[+] Archive folder:          {info['archive_directory']}")
        except Exception as e:
            print(f"[!] IMAP collection failed: {e}")
            print("[*] Falling back to sample quotes...")
            result = collect_quotes_from_sample(
                archive_base=args.archive,
                database=db,
                rfq_id=args.rfq,
            )
            print(f"[+] RFQ:                   {result['rfq_id']}")
            print(f"[+] Status updated to:     {result['status']}")
            print(f"[+] Quotes received count: {result['number_of_quotes_received']}")
            print(f"[+] Archive folder:        {result['archive_directory']}")
    else:
        sample_path = args.source if args.source else (ROOT / "data" / "quotes")
        print(f"[*] Mode: Local source collection from {sample_path}")
        result = collect_quotes_from_sample(
            sample_dir=sample_path,
            archive_base=args.archive,
            database=db,
            rfq_id=args.rfq,
        )
        print(f"[+] RFQ:                   {result['rfq_id']}")
        print(f"[+] Status updated to:     {result['status']}")
        print(f"[+] Quotes received count: {result['number_of_quotes_received']}")
        print(f"[+] Archive folder:        {result['archive_directory']}")
        print("[+] Collected files:")
        for p in result["collected_files"]:
            print(f"    - {p}")

    print("\nUpdated Mock Database Record:")
    print_db_status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
