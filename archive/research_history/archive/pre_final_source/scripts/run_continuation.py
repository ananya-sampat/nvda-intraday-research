"""Develop and validate a small CRWV continuation family using executable prices."""

import argparse
import json
import logging
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.backtest.metrics import block_interval, selection_adjusted_probability
from ai_hft.research import DEV, VALID, data_provenance, partitions, provenance, summarize
from ai_hft.strategy.continuation import HOLD_SECONDS, RULES, features, session_eligible, signal
from ai_hft.strategy.risk import Risk

BASE = Execution()
RISK = replace(Risk(), stop_bps=65, target_bps=125)
STRESS = {
    "latency_100": BASE,
    "latency_500": replace(BASE, latency_ms=500),
    "double_cost": replace(BASE, fee_per_share=0.01, slippage_bps=2.0),
}
LOG = logging.getLogger(__name__)


def run_window(paths, recipes):
    daily, trades, signals = [], [], []
    for day, path in paths.items():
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
        close = frame.index[-1] + pd.Timedelta(seconds=1)
        quotes = {
            s.latency_ms: quote_grid(events, frame.index, close, s)
            for s in (BASE, STRESS["latency_500"])
        }
        diag = features(frame)
        frame["crwv_rv_60s"] = diag["sizing_volatility"].reindex(frame.index, method="ffill")
        midpoint = frame["crwv_mid"]
        for label, rule, horizon, nvda in recipes:
            initial = signal(diag, rule, nvda=nvda)
            direction = session_eligible(
                initial, frame.index[-1], horizon, RISK.liquidation_seconds
            )
            projected = direction * diag["impulse"].abs() * 2500
            future = np.log(midpoint.shift(-horizon) / midpoint)
            mask = direction.notna()
            sample = pd.DataFrame(
                {
                    "side": direction[mask],
                    "expansion": diag["expansion"][mask],
                    "opening_time": direction.index[mask]
                    .tz_convert("America/New_York")
                    .strftime("%H:%M"),
                    "signed_midpoint_bps": 10_000
                    * direction[mask]
                    * future.reindex(direction.index[mask]),
                }
            ).assign(recipe=label, date=day)
            # Keep a deterministic first-eligible nonoverlapping sample for exploratory inference.
            next_allowed = pd.Timestamp(0, tz="UTC")
            chosen = []
            for time, value in sample["signed_midpoint_bps"].items():
                chosen.append(time >= next_allowed and np.isfinite(value))
                if chosen[-1]:
                    next_allowed = time + pd.Timedelta(seconds=horizon)
            signals.append(sample.assign(nonoverlap=chosen))
            for scenario, execution in STRESS.items():
                completed, info = simulate(
                    frame,
                    quotes[execution.latency_ms],
                    projected.reindex(frame.index),
                    day,
                    horizon,
                    execution,
                    RISK,
                    candidate=direction.notna().reindex(frame.index, fill_value=False),
                    signal_exits=False,
                )
                tags = {"recipe": label, "scenario": scenario}
                daily.append(
                    {
                        **tags,
                        **info,
                        "late_excluded": int(initial.notna().sum() - mask.sum()),
                        "invested_seconds": sum(t["holding_seconds"] for t in completed),
                        "session_seconds": len(frame) + 1,
                    }
                )
                trades.extend({**tags, **t} for t in completed)
        LOG.info("session=%s", day)
    return pd.DataFrame(daily), pd.DataFrame(trades), pd.concat(signals)


def write(out, bundle):
    out.mkdir()
    daily, trades, signals = bundle
    if trades.empty:
        trades = pd.DataFrame(columns=["recipe", "scenario", "date", "net_pnl"])
    metrics = summarize(daily, trades, RISK.capital)
    for name, table in (("daily", daily), ("trades", trades), ("metrics", metrics)):
        table.to_csv(out / f"{name}.csv", index=False)
    signals.to_parquet(out / "signals.parquet")
    sample = signals.loc[signals["nonoverlap"].eq(True)].copy()
    sample["month"] = sample["date"].str[:7]
    sample["volatility"] = np.where(sample["expansion"] >= 1.15, "Expansion", "Other")
    sample["time"] = np.select(
        [sample["opening_time"] < "11:30", sample["opening_time"] < "14:00"],
        ["Before 11:30", "11:30–14:00"],
        default="After 14:00",
    )
    tables = []
    for breakdown in ("month", "volatility", "time"):
        for (recipe, level), rows in sample.groupby(["recipe", breakdown], observed=True):
            values = rows.groupby("date")["signed_midpoint_bps"].mean()
            low, high = block_interval(values.to_numpy())
            tables.append(
                {
                    "recipe": recipe,
                    "breakdown": breakdown,
                    "level": level,
                    "paths": len(rows),
                    "days": len(values),
                    "mean_bps": values.mean(),
                    "ci_low": low,
                    "ci_high": high,
                }
            )
    pd.DataFrame(tables).to_csv(out / "signal-diagnostics.csv", index=False)
    return metrics


def select(metrics):
    ranking = []
    for recipe, rows in metrics.loc[~metrics["recipe"].str.startswith("price_")].groupby("recipe"):
        base = rows.query('scenario == "latency_100"')
        all_ = base.loc[base["period"].eq("all")].iloc[0]
        if all_["trades"] == 0 or rows["unresolved_sessions"].any():
            continue
        months = base.loc[base["period"].ne("all"), "net_pnl"]
        stress = rows.query('scenario != "latency_100" and period == "all"')["net_pnl"]
        gate = bool(
            (months > 0).all()
            and (stress > 0).all()
            and all_["trades"] >= 30
            and all_["max_drawdown"] >= -0.01
        )
        ranking.append((gate, float(months.min()), float(all_["net_pnl"]), recipe))
    return max(ranking) if ranking else (False, 0.0, 0.0, "order_flow_1800")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, default=Path("results/backtests/continuation"))
    out = p.parse_args().output
    out.mkdir(parents=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path("data/processed/research")
    dev = partitions(root, *DEV)
    recipes = [(f"{rule}_{h}", rule, h, False) for rule in RULES for h in HOLD_SECONDS]
    development = run_window(dev, recipes)
    stats = write(out / "development", development)
    adjusted = development[0].query('scenario == "latency_100"')
    selection_adjusted_probability(adjusted).to_csv(
        out / "development" / "selection-adjustment.csv"
    )
    gate, _, _, choice = select(stats)
    rule, period = choice.rsplit("_", 1)
    h = int(period)
    (out / "freeze.json").write_text(
        json.dumps(
            {
                "candidate": choice,
                "development_gate": gate,
                "development": data_provenance(dev),
                "provenance": provenance(),
                "risk": asdict(RISK),
                "scenarios": {s: asdict(e) for s, e in STRESS.items()},
                "selection": "Active resolved non-price candidates ranked by gate, worst month then total base P&L.",
                "gross_move_budget": "One quarter of observed absolute ten-minute CRWV log return.",
                "comparators": [
                    "price at frozen horizon",
                    "frozen rule with NVDA sign confirmation",
                ],
            },
            indent=2,
        )
        + "\n"
    )
    val = partitions(root, *VALID)
    frozen_design = [
        (choice, rule, h, False),
        (f"price_{h}", "price", h, False),
        (choice + "_nvda", rule, h, True),
    ]
    write(out / "validation", run_window(val, frozen_design))
    (out / "validation" / "run.json").write_text(
        json.dumps(
            {
                "frozen": choice,
                "validation": data_provenance(val),
                "refitted": False,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
