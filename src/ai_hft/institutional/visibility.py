"""Conservative decision-visible AND arrival-visible liquidity execution stress."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.final_project import read_frame
from ai_hft.institutional.data import CONFIG, ROOT, digest, load_config, paths_for
from ai_hft.institutional.execution import execute_parent
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig


def decision_bounded_quotes(frame: pd.DataFrame, quotes: pd.DataFrame) -> pd.DataFrame:
    result = quotes.copy()
    known = np.minimum(frame.nvda_bid_size.to_numpy(float), frame.nvda_ask_size.to_numpy(float))
    for column in ["bid_size", "ask_size"]:
        result[column] = np.minimum(result[column].to_numpy(float), known)
    return result


def replay(task):
    day, path_text, cfg = task
    path = Path(path_text)
    dst = ROOT / "private/visibility_checkpoints" / f"{day}.json"
    dst.parent.mkdir(exist_ok=True)
    signature = {
        "source": digest(Path(__file__)),
        "config": digest(CONFIG),
        "engine": digest(Path("src/ai_hft/institutional/execution.py")),
        "features": digest(path),
    }
    if dst.exists():
        assert json.loads(dst.read_text())["signature"] == signature, "Stale visibility checkpoint"
        return day
    f = read_frame(path)
    q = decision_bounded_quotes(f, pd.read_parquet(ROOT / "private/arrival500" / f"{day}.parquet"))
    strategy = OpeningRangeAcceptance(OpeningRangeConfig(**cfg["original"]["strategy"]))
    side, _ = strategy.generate(f, cfg["original"]["risk"]["liquidation_seconds"])
    sigma = strategy.minute_features(f).sizing_volatility.reindex(f.index, method="ffill")
    policies = [
        {
            "name": "front300_childfees_decisionbound",
            "schedule": "frontloaded",
            "entry_seconds": 300,
            "fee_mode": "child",
        },
        {
            "name": "pov180_parentfees_decisionbound",
            "schedule": "pov",
            "entry_seconds": 180,
            "fee_mode": "parent",
        },
    ]
    daily = []
    fills = []
    for policy in policies:
        for scale in [100, 500, 1000]:
            row, orders = execute_parent(
                f,
                q,
                side,
                sigma,
                cfg["original"],
                {**policy, "participation": cfg["venue_volume_pov"]},
                scale,
                day,
            )
            for order in orders:
                point = pd.Timestamp(order["decision_ns"], unit="ns", tz="UTC")
                assert (
                    order["shares"]
                    <= 0.25 * min(f.loc[point, "nvda_bid_size"], f.loc[point, "nvda_ask_size"])
                    + 1e-8
                )
            daily.append(row)
            fills.extend(orders)
    pd.DataFrame(
        fills,
        columns=list(fills[0])
        if fills
        else ["date", "method", "scale", "leg", "shares", "mid", "fill_ns"],
    ).to_parquet(dst.with_suffix(".parquet"), index=False)
    dst.write_text(
        json.dumps(
            {"signature": signature, "daily": daily},
            default=lambda v: v.item() if isinstance(v, np.generic) else str(v),
        )
    )
    return day


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    cfg = load_config()
    with ProcessPoolExecutor(max_workers=min(args.workers, 2)) as pool:
        for day in pool.map(
            replay, [(d, str(p), cfg) for d, p in paths_for(cfg).items()], chunksize=1
        ):
            print(day, flush=True)
    pd.DataFrame(
        [
            r
            for p in sorted((ROOT / "private/visibility_checkpoints").glob("*.json"))
            for r in json.loads(p.read_text())["daily"]
        ]
    ).to_csv(ROOT / "private/visibility_daily.csv", index=False)
    print("Conservative visibility-bounded execution completed.", flush=True)


if __name__ == "__main__":
    main()
