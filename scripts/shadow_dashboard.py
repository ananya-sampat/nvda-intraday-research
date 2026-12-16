"""Display one local simulated session. This process never connects to a feed."""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_hft.shadow.common import historical
from ai_hft.shadow.dashboard import export
from ai_hft.shadow.protocol import LIVE, live_day, load_enrollment
from ai_hft.shadow.replay import directory


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("day")
    p.add_argument("--mode", choices=["primary", "stress", "live"], default="primary")
    p.add_argument("--watch", action="store_true")
    a = p.parse_args()
    if a.mode == "live":
        body, _ = load_enrollment(online=False)
        live_day(body, a.day)
        path = LIVE / a.day / "ledger.sqlite"
    else:
        historical(a.day)
        folder = directory(a.mode, a.day)
        files = sorted(folder.glob("attempt-*.sqlite"))
        path = files[-1] if files else folder / "attempt-001.sqlite"
    export(path, a.watch)


if __name__ == "__main__":
    main()
