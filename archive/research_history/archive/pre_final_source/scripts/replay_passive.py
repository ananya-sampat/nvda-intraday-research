"""Replay one CRWV candidate with verified full-session XNAS.ITCH MBO coverage."""

import argparse
import json
from itertools import chain, pairwise
from pathlib import Path

import pandas as pd

from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.backtest.passive.databento import batches
from ai_hft.backtest.passive.trade import Passive, simulate_opportunity
from ai_hft.data.databento_loader import open_store
from ai_hft.research import DEV, VALID, partitions
from ai_hft.strategy.followup import setup
from ai_hft.strategy.risk import Risk


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mbo", type=Path, nargs="+", required=True)
    parser.add_argument(
        "--decision", required=True, help="ISO timestamp with an explicit time zone"
    )
    parser.add_argument(
        "--verified-coverage",
        action="store_true",
        help=(
            "Attest continuous Nasdaq session lifecycle and status coverage, a known initial book, "
            "and no halt, auction or feed gap in the replay window."
        ),
    )
    args = parser.parse_args()
    if not args.verified_coverage:
        parser.error(
            "Verify session lifecycle, continuous-trading status and initialization first."
        )
    decision = pd.Timestamp(args.decision)
    if decision.tzinfo is None:
        parser.error("--decision requires a timezone.")
    day = decision.tz_convert("America/New_York").date().isoformat()
    if not DEV[0] <= day <= VALID[1]:
        parser.error("This research command is limited to April–September 2026.")
    archive = json.loads(Path("results/backtests/followup/run.json").read_text())
    execution = Execution(**archive["execution"]["latency_100"])
    risk = Risk(**archive["risk"])
    path = partitions(Path("data/processed/research"), day, day)[day]
    frame = pd.read_parquet(path)
    direction, _ = setup(frame, "liquidity_reversal")
    if decision not in direction.index or pd.isna(direction.loc[decision]):
        parser.error("No original liquidity reversal candidate at that exact decision time.")
    close = frame.index[-1] + pd.Timedelta(seconds=1)
    headers = [(path, open_store(path)) for path in args.mbo]
    headers.sort(key=lambda pair: pair[1].start)
    if any(store.end is None for _, store in headers):
        parser.error("Every MBO part must provide an exclusive end timestamp.")
    if any(left.end != right.start for (_, left), (_, right) in pairwise(headers)):
        parser.error("MBO parts must have contiguous, nonoverlapping header intervals.")
    if headers[0][1].start > frame.index[0] - pd.Timedelta(seconds=1) or headers[-1][1].end < close:
        parser.error(
            "Files do not span the regular session. Verify coverage back to the book start."
        )
    events = pd.read_parquet(path.parents[1] / "events" / day / "CRWV.parquet")
    quotes = quote_grid(events, frame.index, close, execution)
    result = simulate_opportunity(
        frame,
        quotes,
        chain.from_iterable(batches(path) for path, _ in headers),
        decision,
        int(direction.loc[decision]),
        verified_start=args.verified_coverage,
        execution=execution,
        risk=risk,
        passive=Passive(fee_per_share=execution.fee_per_share),
    )
    print(
        json.dumps(
            {
                "decision": decision.isoformat(),
                "mode": "isolated candidate diagnostic",
                "mbo_sources": [str(path) for path, _ in headers],
                **result,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
