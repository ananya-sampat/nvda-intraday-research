"""Classify rejected top-of-book attempts and validate signal anchor ages."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.research import VALID, partitions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("results/backtests/continuation-audit"))
    output = parser.parse_args().run
    archive = Path("results/backtests/continuation/validation")
    signals = pd.read_parquet(archive / "signals.parquet").query('recipe == "order_flow_3600_nvda"')
    attempts = pd.read_csv(output / "order-traces.csv").query(
        'recipe == "order_flow_3600_nvda" and scenario in ("latency_100", "latency_500") '
        'and disposition == "arrival_quote_rejected"'
    )
    fill_ns = pd.read_csv(archive / "trades.csv").query(
        'recipe == "order_flow_3600_nvda" and scenario in ("latency_100", "latency_500")'
    )["decision_ns"]
    anchors, rejected = [], []
    for day, path in partitions(Path("data/processed/research"), *VALID).items():
        fields = [f"{s}_{name}" for s in ("crwv", "nvda") for name in ("mid", "quote_ts_event")]
        frame = pd.read_parquet(path, columns=fields)
        for symbol in ("crwv", "nvda"):
            observed = frame[f"{symbol}_quote_ts_event"].where(frame[f"{symbol}_mid"].notna())
            minute = observed.resample("1min", label="right", closed="right").last()
            for time in signals.loc[signals["date"].eq(day)].index:
                for lag in (0, 10):
                    endpoint = time - pd.Timedelta(minutes=lag)
                    age = (endpoint - minute.loc[endpoint]).total_seconds() * 1_000
                    anchors.append(
                        {
                            "date": day,
                            "decision_ns": time.value,
                            "symbol": symbol,
                            "anchor_minutes_ago": lag,
                            "age_ms": age,
                            "traded_either_latency": time.value in fill_ns.values,
                        }
                    )
        day_attempts = attempts.loc[attempts["date"].eq(day)]
        if day_attempts.empty:
            continue
        events = pd.read_parquet(
            path.parents[1] / "events" / day / "CRWV.parquet",
            columns=[
                "ts_event",
                "ts_recv",
                "action",
                "quote_valid",
                "bid",
                "ask",
                "bid_size",
                "ask_size",
            ],
        )
        close = frame.index[-1] + pd.Timedelta(seconds=1)
        for scenario, rows in day_attempts.groupby("scenario"):
            execution = Execution(latency_ms=int(scenario.split("_")[-1]))
            grid = quote_grid(events, frame.index, close, execution)
            q = grid.loc[pd.to_datetime(rows["decision_ns"], utc=True, unit="ns")]
            reasons = np.select(
                [q["observed"].isna(), ~q["quote_valid"].eq(True)],
                ["no update by deadline", "first update invalid"],
                default="first update stale",
            )
            rejected.extend(rows.assign(quote_rejection_cause=reasons).to_dict("records"))
    ages = pd.DataFrame(anchors)
    assert ages["age_ms"].ge(0).all()
    ages.to_csv(output / "minute-anchor-ages.csv", index=False)
    pd.DataFrame(rejected).to_csv(output / "quote-rejection-causes.csv", index=False)
    print(ages.groupby(["symbol", "traded_either_latency"]).age_ms.agg(["count", "max"]))
    print(
        pd.DataFrame(rejected)
        .groupby(["scenario", "order", "quote_rejection_cause"])
        .size()
        .to_string()
    )


if __name__ == "__main__":
    main()
