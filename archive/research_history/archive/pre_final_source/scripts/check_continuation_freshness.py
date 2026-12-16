"""Replay the same rule with stricter two-second price anchors on both symbols."""

import argparse
import json
from pathlib import Path

import pandas as pd

from ai_hft.backtest.continuation_audit import arrival_ioc
from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.research import VALID, partitions, summarize
from ai_hft.strategy.continuation import features, session_eligible, signal
from ai_hft.strategy.risk import Risk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("results/backtests/continuation-audit"))
    out = parser.parse_args().run
    archive = json.loads(Path("results/backtests/continuation/freeze.json").read_text())
    risk = Risk(**archive["risk"])
    rule, h = archive["candidate"].rsplit("_", 1)
    horizon = int(h)
    ages = pd.read_csv(out / "minute-anchor-ages.csv")
    stale = ages.loc[ages["age_ms"].gt(2_000) | ages["age_ms"].isna(), "decision_ns"].unique()
    daily, trades = [], []
    for day, path in partitions(Path("data/processed/research"), *VALID).items():
        frame = pd.read_parquet(path)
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
        diag = features(frame)
        frozen = session_eligible(
            signal(diag, rule, nvda=True), frame.index[-1], horizon, risk.liquidation_seconds
        )
        eligible = frozen.where(
            ~frozen.index.as_unit("ns").isin(pd.to_datetime(stale, utc=True, unit="ns"))
        )
        edge = (eligible * diag["impulse"].abs() * 2500).reindex(frame.index)
        frame["crwv_rv_60s"] = diag["sizing_volatility"].reindex(frame.index, method="ffill")
        close = frame.index[-1] + pd.Timedelta(seconds=1)
        for delay in (100, 500):
            e = Execution(**archive["scenarios"][f"latency_{delay}"])
            for name, grid in (
                ("wait", quote_grid(events, frame.index, close, e)),
                ("ioc", arrival_ioc(events, frame.index, e)),
            ):
                trade, row = simulate(
                    frame,
                    grid,
                    edge,
                    day,
                    horizon,
                    e,
                    risk,
                    signal_exits=False,
                    candidate=eligible.notna().reindex(frame.index, fill_value=False),
                )
                tags = {
                    "recipe": archive["candidate"] + "_nvda",
                    "scenario": f"fresh_{name}_{delay}",
                }
                daily.append(
                    {**tags, **row, "stale_signals_removed": int(frozen.count() - eligible.count())}
                )
                trades.extend({**tags, **trip} for trip in trade)
    d, t = pd.DataFrame(daily), pd.DataFrame(trades)
    summarize(d, t, risk.capital).to_csv(out / "strict-anchor-metrics.csv", index=False)
    print(
        d.groupby("scenario")[["net_pnl", "stale_signals_removed", "completed_trades"]]
        .sum()
        .to_string()
    )


if __name__ == "__main__":
    main()
