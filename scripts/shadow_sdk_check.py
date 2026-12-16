"""Offline Databento decode and execution check. No live connection."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ai_hft.shadow.sdk_rehearsal import DAYS, check_one

if __name__ == "__main__":
    os.umask(0o077)
    for day in DAYS:
        print(day, dict(check_one(day)), flush=True)
