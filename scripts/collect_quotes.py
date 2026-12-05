#!/usr/bin/env python3
"""Convenience entrypoint for Step 3a: Collect quotes.
Runs scripts/email_collector.py.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.email_collector import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
