"""Develop and freeze one CRWV dislocation candidate, then validate without refitting."""

import argparse
import json
import logging
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.research import DEV, VALID, data_provenance, partitions, provenance, summarize
from ai_hft.strategy.dislocation import HORIZONS, MECHANISMS, calibrate, direction, features
from ai_hft.strategy.path_returns import outcomes
from ai_hft.strategy.risk import Risk

LOG = logging.getLogger(__name__)
RISK = replace(Risk(), stop_bps=65, target_bps=125)
BASE = Execution()
EXECUTION = {
    "latency_100": BASE,
    "latency_500": replace(BASE, latency_ms=500),
    "double_cost": replace(BASE, fee_per_share=0.010, slippage_bps=2.0),
}
RECIPES = tuple((mechanism, horizon) for mechanism in MECHANISMS for horizon in HORIZONS)
EVENT_COLUMNS = [
    "ts_event",
    "ts_recv",
    "available",
    "action",
    "flags",
    "trade_price",
    "size",
    "quote_valid",
    "bid",
    "ask",
    "bid_size",
    "ask_size",
]


def evaluate(day, frame, grids, signals, recipe, mean):
    """Run one fixed rule across the same execution stress settings."""
    mechanism, horizon = recipe
    signal = signals[mechanism]
    daily, trades = [], []
    for scenario, execution in EXECUTION.items():
        extra = 20_000 * (execution.fee_per_share - BASE.fee_per_share) / frame["crwv_mid"]
        extra += 2 * (execution.slippage_bps - BASE.slippage_bps)
        net = mean - extra
        edge = signal * net.where(net > 0)
        fills, info = simulate(
            frame,
            grids[execution.latency_ms],
            edge,
            day,
            horizon,
            execution,
            RISK,
            candidate=signal.notna(),
            signal_exits=False,
            net_edge=True,
        )
        tags = {"recipe": f"{mechanism}_{horizon}", "scenario": scenario}
        peak = max((row["shares"] * row["price"] for row in fills), default=0.0)
        duration = (frame.index[-1] - frame.index[0]).total_seconds() + 2
        daily.append(
            {
                **tags,
                **info,
                "session_seconds": duration,
                "peak_entry_notional": peak,
                "invested_seconds": sum(row["holding_seconds"] for row in fills),
            }
        )
        trades.extend({**tags, **trade} for trade in fills)
    return daily, trades


def run_session(path):
    frame = pd.read_parquet(path)
    events = pd.read_parquet(
        path.parents[1] / "events" / path.stem / "CRWV.parquet", columns=EVENT_COLUMNS
    )
    diagnostics = features(frame, events)
    # Engine scales a one-minute volatility by sqrt(holding minutes).
    # Minute sampling avoids using a stale-sensitive one-second estimator for hour-scale risk.
    frame["crwv_rv_60s"] = diagnostics["sizing_rv_60s"].reindex(frame.index, method="ffill")
    close = frame.index[-1] + pd.Timedelta(seconds=1)
    grids = {
        exec_.latency_ms: quote_grid(events, frame.index, close, exec_)
        for exec_ in (BASE, EXECUTION["latency_500"])
    }
    return (
        frame,
        grids,
        {m: direction(diagnostics, m, frame.index) for m in MECHANISMS},
        diagnostics,
    )


def fit_all(history, cutoff, recipes):
    return {recipe: calibrate(pd.concat(history[recipe]), cutoff) for recipe in recipes}


def write_results(destination, daily, trades):
    destination.mkdir(exist_ok=False)
    days, fills = pd.DataFrame(daily), pd.DataFrame(trades)
    if fills.empty:
        fills = pd.DataFrame(columns=["recipe", "scenario", "date", "net_pnl"])
    result = summarize(days, fills, RISK.capital)
    days.to_csv(destination / "daily.csv", index=False)
    fills.to_csv(destination / "trades.csv", index=False)
    result.to_csv(destination / "metrics.csv", index=False)
    return result


def select(metrics):
    """Rank only June–July outcomes; zero-activity recipes cannot become a strategy."""
    options = []
    for recipe, rows in metrics.groupby("recipe"):
        net = rows.pivot(index="scenario", columns="period", values="net_pnl")
        primary = rows.loc[rows["period"].eq("all") & rows["scenario"].eq("latency_100")].iloc[0]
        if primary["trades"] == 0 or rows["unresolved_sessions"].any():
            continue
        months = net.loc["latency_100", ["2026-06", "2026-07"]]
        stress = net.loc[["latency_500", "double_cost"], "all"]
        gate = bool(
            (months > 0).all()
            and (stress > 0).all()
            and primary["trades"] >= 20
            and primary["max_drawdown"] >= -0.01
        )
        options.append((gate, float(months.min()), float(primary["net_pnl"]), recipe))
    return max(options) if options else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/backtests/dislocation"))
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=False)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path("data/processed/research")
    development = partitions(root, *DEV)
    history = {recipe: [] for recipe in RECIPES}
    train_info = {}
    daily, trades, diagnostics = [], [], []
    forecasts = {}
    for day, path in development.items():
        frame, grids, signals, diag = run_session(path)
        month = day[:7]
        if month in {"2026-06", "2026-07"}:
            if month not in forecasts:
                forecasts[month] = fit_all(history, frame.index[0], RECIPES)
                train_info[month] = {f"{m}_{h}": info for (m, h), info in forecasts[month].items()}
            for recipe, (mean, _, _) in forecasts[month].items():
                rows, fills = evaluate(day, frame, grids, signals, recipe, mean)
                daily.extend(rows)
                trades.extend(fills)
        for recipe in RECIPES:
            m, h = recipe
            labels = outcomes(frame, grids[100], signals[m], day, BASE, RISK, horizon=h)
            history[recipe].append(labels.assign(date=day))
            if h == HORIZONS[0]:
                count = int(signals[m].notna().sum())
                nvda = signals[m] * diag["nvda_return_15m"].reindex(frame.index)
                diagnostics.append(
                    {
                        "date": day,
                        "mechanism": m,
                        "candidates": count,
                        "nvda_aligned_count": int(nvda.gt(0).sum()),
                    }
                )
        LOG.info("development date=%s", day)
    metrics = write_results(out / "development", daily, trades)
    choice = select(metrics)
    if choice is None:
        selected = ("replenishment_reversal", 3600)
        gate, key = False, "replenishment_reversal_3600"
        selection_basis = "Independent diagnostic fallback: neutral horizon and economic reversal."
    else:
        gate, _, _, key = choice
        mechanism, horizon = key.rsplit("_", 1)
        selected = mechanism, int(horizon)
        selection_basis = "Ranked by worst month then total active development P&L."
    mean, labels, days = fit_all(history, pd.Timestamp("2026-08-01", tz="UTC"), [selected])[
        selected
    ]
    frozen = {
        "candidate": key,
        "mechanism": selected[0],
        "horizon": selected[1],
        "development_gate_passed": gate,
        "net_forecast_bps": mean,
        "training_labels": labels,
        "effective_training_days": days,
        "selection_basis": selection_basis,
        "sizing": "Root mean square one-minute returns from the latest 60 minutes.",
    }
    frozen.update(
        {
            "provenance": provenance(),
            "development": data_provenance(development),
            "risk": asdict(RISK),
            "execution": {k: asdict(v) for k, v in EXECUTION.items()},
            "development_fits": train_info,
            "selection": "Both months positive, both stresses positive, >=20 trades and drawdown <=1%; "
            "otherwise diagnostic only. Rank active resolved variants by worst month then total.",
        }
    )
    (out / "freeze.json").write_text(json.dumps(frozen, indent=2) + "\n")
    pd.DataFrame(diagnostics).to_csv(out / "development" / "signals.csv", index=False)
    labels = [
        table.assign(recipe=f"{m}_{h}")
        for (m, h), group in history.items()
        for table in group
        if len(table)
    ]
    pd.concat(labels).to_parquet(out / "development" / "path-labels.parquet")
    LOG.info("frozen=%s", frozen["candidate"])

    validation = partitions(root, *VALID)
    daily, trades = [], []
    for day, path in validation.items():
        frame, grids, signals, _ = run_session(path)
        rows, fills = evaluate(day, frame, grids, signals, selected, frozen["net_forecast_bps"])
        daily.extend(rows)
        trades.extend(fills)
        LOG.info("validation date=%s", day)
    write_results(out / "validation", daily, trades)
    (out / "validation" / "run.json").write_text(
        json.dumps(
            {
                "frozen_candidate": frozen["candidate"],
                "validation": data_provenance(validation),
                "fit_through": DEV[1],
                "refitted": False,
                "provenance": provenance(),
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
