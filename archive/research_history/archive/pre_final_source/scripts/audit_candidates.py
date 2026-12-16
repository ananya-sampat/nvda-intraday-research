"""Replay archived validation forecasts and verify that instrumentation preserves trades."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.models.baseline import CalibratedRule
from ai_hft.models.linear import RidgeForecast
from ai_hft.research import VALID, label, partitions
from ai_hft.strategy.risk import Risk
from ai_hft.strategy.signals import estimated_cost, scores
from ai_hft.strategy.trading_strategy import Recipe, predict


def main() -> None:
    run = Path("results/backtests/validation")
    metadata = json.loads((run / "run.json").read_text())
    recipes = [Recipe.from_dict(item) for item in metadata["recipes"]]
    weights = {}
    for params in metadata["models"]:
        model = params.copy()
        key = (model.pop("recipe"), model.pop("train_end"))
        weights[key] = CalibratedRule(**model) if "multiplier" in model else RidgeForecast(**model)
    execution, risk = metadata["settings"]["latency_100"]
    execution, risk = Execution(**execution), Risk(**risk)
    rows = []
    for day, path in partitions(Path("data/processed/research"), *VALID).items():
        frame = pd.read_parquet(path)
        events = pd.read_parquet(path.parents[1] / "events" / day / "CRWV.parquet")
        grid = quote_grid(events, frame.index, frame.index[-1] + pd.Timedelta(seconds=1), execution)
        cutoff = "2026-07-31" if day.startswith("2026-08") else "2026-08-31"
        cost = estimated_cost(frame, execution.fee_per_share, execution.slippage_bps)
        for recipe in recipes:
            key = label(recipe)
            edge, _ = predict(frame, recipe, weights[(key, cutoff)])
            proposal = scores(frame, recipe.candidate, recipe.signal_rules).notna()
            _, info = simulate(
                frame, grid, edge, day, recipe.horizon, execution, risk, candidate=proposal
            )
            below_cost = int((edge.notna() & cost.notna() & edge.abs().le(cost)).sum())
            rows.append(
                {
                    "recipe": key,
                    **info,
                    "below_raw_cost": below_cost,
                    "below_safety_margin_only": info["cost_rejected"] - below_cost,
                }
            )
    daily = pd.DataFrame(rows)
    original = pd.read_csv(run / "daily.csv").query('scenario == "latency_100"')
    matched = daily.merge(original, on=["date", "recipe"], validate="one_to_one")
    assert len(matched) == len(original) == len(daily)
    for column in ("net_pnl", "rejected_orders", "unresolved_shares"):
        np.testing.assert_allclose(matched[f"{column}_x"], matched[f"{column}_y"], atol=1e-9)
    dispositions = [
        "forecast_rejected",
        "cost_rejected",
        "liquidity_rejected",
        "pending_rejected",
        "risk_rejected",
        "position_rejected",
        "entry_order_rejected",
        "entries",
    ]
    np.testing.assert_array_equal(daily[dispositions].sum(axis=1), daily["candidates"])
    daily.to_csv("results/tables/first-study-funnel-daily.csv", index=False)
    summary = daily.groupby("recipe")[["candidates", *dispositions, "completed_trades"]].sum()
    summary.to_csv("results/tables/first-study-funnel.csv")
    print(summary.to_string())
    print(daily[["below_raw_cost", "below_safety_margin_only"]].sum().to_string())
    print("Validated original daily P&L, order rejections and closing inventory.")


if __name__ == "__main__":
    main()
