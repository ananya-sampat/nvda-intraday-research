"""Bounded adaptive execution diagnostics; no new signal parameters or alpha search."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.final_project import read_frame
from ai_hft.institutional.data import CONFIG, ROOT, digest, load_config, paths_for
from ai_hft.institutional.execution import execute_parent
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig

SPECS = [
    {
        "name": "pov300_parentfees",
        "schedule": "pov",
        "entry_seconds": 300,
        "fee_mode": "parent",
        "haircut": 1.0,
        "cost_multiplier": 1,
    },
    {
        "name": "front300_childfees",
        "schedule": "frontloaded",
        "entry_seconds": 300,
        "fee_mode": "child",
        "haircut": 1.0,
        "cost_multiplier": 1,
    },
    {
        "name": "front300_childfees_depth10",
        "schedule": "frontloaded",
        "entry_seconds": 300,
        "fee_mode": "child",
        "haircut": 0.4,
        "cost_multiplier": 1,
    },
    {
        "name": "front300_childfees_depth10_double",
        "schedule": "frontloaded",
        "entry_seconds": 300,
        "fee_mode": "child",
        "haircut": 0.4,
        "cost_multiplier": 2,
    },
]
SCALES = [100, 500, 1000]


def day_replay(task):
    day, path_text, config = task
    path = Path(path_text)
    dst = ROOT / "private/followup_checkpoints" / f"{day}.json"
    dst.parent.mkdir(exist_ok=True)
    signature = {
        "source": digest(Path(__file__)),
        "config": digest(CONFIG),
        "engine": digest(Path("src/ai_hft/institutional/execution.py")),
        "features": digest(path),
    }
    if dst.exists():
        assert json.loads(dst.read_text())["signature"] == signature, "Stale follow-up checkpoint"
        return day
    frame = read_frame(path)
    quotes = pd.read_parquet(ROOT / "private/arrival500" / f"{day}.parquet")
    strategy = OpeningRangeAcceptance(OpeningRangeConfig(**config["original"]["strategy"]))
    signal, _ = strategy.generate(frame, config["original"]["risk"]["liquidation_seconds"])
    sigma = strategy.minute_features(frame).sizing_volatility.reindex(frame.index, method="ffill")
    daily = []
    fills = []
    for spec in SPECS:
        original = deepcopy(config["original"])
        mult = spec["cost_multiplier"]
        for name in ["fee_per_share", "minimum_order_fee", "slippage_bps"]:
            original["execution"][name] *= mult
        accessible = quotes.copy()
        accessible[["bid_size", "ask_size"]] *= spec["haircut"]
        for scale in SCALES:
            row, orders = execute_parent(
                frame,
                accessible,
                signal,
                sigma,
                original,
                {**spec, "participation": config["venue_volume_pov"]},
                scale,
                day,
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    config = load_config()
    assert (ROOT / "private/parent_daily.csv").exists()
    (ROOT / "private/followup_design.json").write_text(
        json.dumps(
            {
                "specifications": SPECS,
                "scales": SCALES,
                "adaptive": True,
                "motivation": "Isolate schedule/duration/minima and stress liquidity access and costs after initial execution study.",
            },
            indent=2,
        )
    )
    with ProcessPoolExecutor(max_workers=min(2, args.workers)) as pool:
        for day in pool.map(
            day_replay, [(d, str(p), config) for d, p in paths_for(config).items()], chunksize=1
        ):
            print(day, flush=True)
    rows = [
        r
        for p in sorted((ROOT / "private/followup_checkpoints").glob("*.json"))
        for r in json.loads(p.read_text())["daily"]
    ]
    pd.DataFrame(rows).to_csv(ROOT / "private/followup_daily.csv", index=False)
    print("Finished adaptive execution diagnostics; no alpha parameters changed.", flush=True)


if __name__ == "__main__":
    main()
