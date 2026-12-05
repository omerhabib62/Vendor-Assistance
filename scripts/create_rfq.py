"""Draft an RFQ email from a purchase request (cmd):
  python scripts\\create_rfq.py --pr PR-2026-101
  python scripts\\create_rfq.py --mark-sent PR-2026-101    (after you have sent it yourself)
  python scripts\\create_rfq.py --reset-mock
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.mock_db import MockDatabase, StatusError  # noqa: E402
from app.rfq.draft import create_draft, draft_path, mark_sent  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    action = ap.add_mutually_exclusive_group(required=True)
    action.add_argument("--pr")
    action.add_argument("--mark-sent", metavar="PR")
    action.add_argument("--reset-mock", action="store_true")
    a = ap.parse_args()
    db = MockDatabase()
    try:
        if a.reset_mock:
            db.reset()
            print("Mock database reset.")
        elif a.pr:
            record = create_draft(db, a.pr)
            print(f"Draft saved: {draft_path(record)}\n")
            print(draft_path(record).read_text(encoding="utf-8"))
        else:
            record = mark_sent(db, a.mark_sent)
            print(f"{record.rfq_id} -> {record.status}")
    except StatusError as e:
        print(f"[!] {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
