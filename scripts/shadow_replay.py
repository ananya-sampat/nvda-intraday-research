"""Rehearse the frozen NVDA policies using previously examined sessions."""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.umask(0o077)
from ai_hft.shadow.replay import run, scored_days


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--day", action="append")
    g.add_argument("--all", action="store_true")
    p.add_argument("--mode", choices=["primary", "stress", "both"], default="primary")
    p.add_argument("--workers", default=1, type=int)
    p.add_argument(
        "--monitor", action="store_true", help="Publish each simulated second for the local UI"
    )
    a = p.parse_args()
    run(
        ["primary", "stress"] if a.mode == "both" else [a.mode],
        scored_days() if a.all else a.day,
        a.workers,
        a.monitor,
    )


if __name__ == "__main__":
    main()
