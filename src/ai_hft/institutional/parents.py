"""Resumable parent execution experiments using cached causal arrival books."""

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
from ai_hft.institutional.impact import lagged_forecasts
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig


def forecasts(config: dict):
    rows = []
    for day, path in paths_for(config).items():
        frame = pd.read_parquet(path, columns=["nvda_volume", "nvda_ret_1s"])
        rows.append(
            {
                "date": day,
                "venue_volume": frame.nvda_volume.sum(),
                "daily_rv": np.sqrt(frame.nvda_ret_1s.pow(2).sum()),
            }
        )
    result = lagged_forecasts(
        pd.DataFrame(rows), config["history_days"], config["minimum_history_days"]
    )
    result.to_csv(ROOT / "private/lagged_forecasts.csv", index=False)
    return result


def parent_day(task: tuple) -> str:
    day, path_text, config = task
    path = Path(path_text)
    destination = ROOT / "private/parent_checkpoints" / f"{day}.json"
    destination.parent.mkdir(exist_ok=True)
    signature = {
        "config": digest(CONFIG),
        "runner": digest(Path(__file__)),
        "engine": digest(Path("src/ai_hft/institutional/execution.py")),
        "features": digest(path),
    }
    qpath = ROOT / "private/arrival500" / f"{day}.parquet"
    signature["arrival"] = digest(qpath)
    if destination.exists():
        old = json.loads(destination.read_text())
        if old["signature"] != signature:
            raise ValueError(
                f"Stale parent checkpoint {day}; preserve old results before revising research"
            )
        return day
    frame = read_frame(path)
    quotes = pd.read_parquet(qpath)
    strategy = OpeningRangeAcceptance(OpeningRangeConfig(**config["original"]["strategy"]))
    signal, diagnostics = strategy.generate(
        frame, config["original"]["risk"]["liquidation_seconds"]
    )
    sigma = strategy.minute_features(frame).sizing_volatility.reindex(frame.index, method="ffill")
    daily = []
    fills = []
    for policy in config["entry_policies"]:
        policy = {**policy, "participation": config["venue_volume_pov"]}
        for scale in config["parent_scales"]:
            row, orders = execute_parent(
                frame, quotes, signal, sigma, config["original"], policy, scale, day
            )
            row["signal_status"] = diagnostics["status"]
            daily.append(row)
            fills.extend(orders)
    pd.DataFrame(
        fills,
        columns=list(fills[0])
        if fills
        else ["date", "method", "scale", "leg", "shares", "mid", "fill_ns"],
    ).to_parquet(destination.with_suffix(".parquet"), index=False)
    destination.write_text(
        json.dumps(
            {"signature": signature, "daily": daily},
            default=lambda v: v.item() if isinstance(v, np.generic) else str(v),
        )
    )
    return day


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    config = load_config()
    assert json.loads((ROOT / "baseline_audit.json").read_text())["status"] == "passed"
    assert (ROOT / "capacity_replay_audit.json").exists(), (
        "Characterize original capacity before parent experiments"
    )
    forecasts(config)
    with ProcessPoolExecutor(max_workers=min(args.workers, 2)) as pool:
        for day in pool.map(
            parent_day, [(d, str(p), config) for d, p in paths_for(config).items()], chunksize=1
        ):
            print(day, flush=True)
    rows = [
        r
        for p in sorted((ROOT / "private/parent_checkpoints").glob("*.json"))
        for r in json.loads(p.read_text())["daily"]
    ]
    daily = pd.DataFrame(rows)
    daily.to_csv(ROOT / "private/parent_daily.csv", index=False)
    print(
        "Parent rows:",
        len(daily),
        "unresolved:",
        int(daily.unresolved_shares.ne(0).sum()),
        flush=True,
    )


if __name__ == "__main__":
    main()
