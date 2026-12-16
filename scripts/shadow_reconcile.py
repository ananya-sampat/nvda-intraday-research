"""Compare completed v2 journals to read-only v1 archives."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ai_hft.shadow.validation import reconcile

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Require both complete runs and export aggregate results",
    )
    stats, report = reconcile(write=parser.parse_args().write)
    print(report)
    print(
        stats[
            ["execution", "strategy", "sessions", "trades", "net_usd", "y05_usd", "k25_usd"]
        ].to_string(index=False)
    )
