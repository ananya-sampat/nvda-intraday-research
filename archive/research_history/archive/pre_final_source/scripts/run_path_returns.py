"""Evaluate executable path-return selection on the archived April–September splits."""

import argparse
import json
import logging
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.research import DEV, VALID, data_provenance, partitions, provenance, summarize
from ai_hft.strategy.followup import BucketForecast, setup
from ai_hft.strategy.path_returns import FEATURES, HORIZON, eligible_training, outcomes, predictors
from ai_hft.strategy.risk import Risk

LOG = logging.getLogger(__name__)
BASELINE = "midpoint_reversal"
NET_MODELS = ("path_bucket", "path_ridge")


def prepare(frame, path, day, execution, risk):
    direction, bucket = setup(frame, "liquidity_reversal")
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
    grid = quote_grid(events, frame.index, close, execution)
    labels = outcomes(frame, grid, direction, day, execution, risk)
    table = predictors(frame, direction).join(labels)
    table["bucket"] = bucket.reindex(table.index)
    return table.assign(date=day), events, grid, direction, bucket


def train(labels, start):
    sample = eligible_training(labels, start)
    weight = sample["uniqueness"].to_numpy()
    x = sample[list(FEATURES)]
    model = make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        Ridge(alpha=100.0),
    )
    model.fit(x, sample["net_bps"], ridge__sample_weight=weight * len(weight) / weight.sum())
    weighted = sample.assign(weighted_return=sample["net_bps"] * sample["uniqueness"])
    cells = weighted.groupby(["side", "bucket"])[["weighted_return", "uniqueness"]].sum()
    bucket = (cells["weighted_return"] / (cells["uniqueness"] + 20)).to_dict()
    return model, bucket, sample


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/backtests/path-returns"))
    out = parser.parse_args().output
    if out.exists():
        parser.error(f"Output already exists: {out}")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path("data/processed/research")
    dev, val = partitions(root, *DEV), partitions(root, *VALID)
    previous = Path("results/backtests/followup")
    archive = json.loads((previous / "run.json").read_text())
    base = Execution(**archive["execution"]["latency_100"])
    risk = Risk(**archive["risk"])
    settings = {
        "latency_100": base,
        "latency_500": replace(base, latency_ms=500),
        "double_cost": replace(
            base, fee_per_share=2 * base.fee_per_share, slippage_bps=2 * base.slippage_bps
        ),
    }
    old_parameters = pd.read_csv(previous / "models.csv").query(
        'mechanism == "liquidity_reversal" and horizon == 900'
    )
    history, days, trades, forecasts, parameters = [], [], [], [], []
    for day, path in dev.items():
        frame = pd.read_parquet(path)
        table, *_ = prepare(frame, path, day, base, risk)
        history.append(table)
        LOG.info(
            "development_labels date=%s candidates=%d completed=%d",
            day,
            len(table),
            table["status"].eq("completed").sum(),
        )
    for month in ("2026-08", "2026-09"):
        current = {day: path for day, path in val.items() if day.startswith(month)}
        first_day, first_file = next(iter(current.items()))
        cutoff = pd.read_parquet(first_file, columns=[]).index[0]
        training = pd.concat(history, ignore_index=False)
        ridge, net_bucket, sample = train(training, cutoff)
        archived = old_parameters.loc[old_parameters["fold"].eq(month)]
        benchmark = BucketForecast(
            {(row.side, row.bucket): row.expected_bps for row in archived.itertuples()}
        )
        parameters.append(
            {
                "fold": month,
                "evaluation_first_session": first_day,
                "training_last_session": str(sample["date"].max()),
                "completed_training_labels": len(sample),
                "effective_label_weight": float(sample["uniqueness"].sum()),
                "raw_training_candidates": len(training),
                "net_bucket": [
                    [int(side), int(cell), float(mean)] for (side, cell), mean in net_bucket.items()
                ],
                "ridge": {
                    "median": ridge[0].statistics_.tolist(),
                    "mean": ridge[1].mean_.tolist(),
                    "scale": ridge[1].scale_.tolist(),
                    "coefficients": ridge[2].coef_.tolist(),
                    "intercept": float(ridge[2].intercept_),
                    "alpha": 100.0,
                },
            }
        )
        for day, path in current.items():
            frame = pd.read_parquet(path)
            table, events, grid, direction, bucket = prepare(frame, path, day, base, risk)
            history.append(table)
            close = frame.index[-1] + pd.Timedelta(seconds=1)
            grids = {
                100: grid,
                500: quote_grid(events, frame.index, close, settings["latency_500"]),
            }
            net_predictions = pd.DataFrame(index=table.index)
            net_predictions["path_bucket"] = [
                net_bucket.get((side, cell), np.nan)
                for side, cell in zip(table["side"], table["bucket"], strict=True)
            ]
            net_predictions["path_ridge"] = (
                ridge.predict(table[list(FEATURES)]) if len(table) else np.array([])
            )
            forecasts.append(table.join(net_predictions))
            for scenario, execution in settings.items():
                for recipe in (BASELINE, *NET_MODELS):
                    if recipe == BASELINE:
                        edge = benchmark.predict(direction, bucket)
                    else:
                        # Transport the 100 ms net forecast; only known incremental costs are deducted.
                        extra = 20_000 * (execution.fee_per_share - base.fee_per_share) / frame[
                            "crwv_mid"
                        ].reindex(table.index) + 2 * (execution.slippage_bps - base.slippage_bps)
                        net = net_predictions[recipe] - extra
                        edge = (net.where(net > 0) * table["side"]).reindex(frame.index)
                    fills, info = simulate(
                        frame,
                        grids[execution.latency_ms],
                        edge,
                        day,
                        HORIZON,
                        execution,
                        risk,
                        candidate=direction.notna(),
                        signal_exits=False,
                        net_edge=recipe != BASELINE,
                    )
                    tags = {"recipe": recipe, "scenario": scenario}
                    days.append({**tags, **info})
                    trades.extend({**tags, **trade} for trade in fills)
            LOG.info(
                "validation date=%s candidates=%d completed_labels=%d",
                day,
                len(table),
                table["status"].eq("completed").sum(),
            )
    daily = pd.DataFrame(days)
    fills = pd.DataFrame(trades)
    old = pd.read_csv(previous / "daily.csv").query('recipe == "liquidity_reversal_900"')
    matched = daily.query("recipe == @BASELINE").merge(
        old, on=["date", "scenario"], validate="one_to_one"
    )
    assert len(matched) == len(old) == len(val) * len(settings)
    for field in ("net_pnl", "completed_trades", "rejected_orders", "unresolved_shares"):
        np.testing.assert_allclose(matched[f"{field}_x"], matched[f"{field}_y"], atol=1e-9)
    out.mkdir(parents=True)
    for name, table in (
        ("daily", daily),
        ("trades", fills),
        ("metrics", summarize(daily, fills, risk.capital)),
    ):
        table.to_csv(out / f"{name}.csv", index=False)
    pd.concat(forecasts).to_parquet(out / "validation-opportunities.parquet")
    pd.concat(history).to_parquet(out / "all-path-labels.parquet")
    (out / "run.json").write_text(
        json.dumps(
            {
                "development": data_provenance(dev),
                "validation": data_provenance(val),
                "provenance": provenance(),
                "features": FEATURES,
                "horizon_seconds": HORIZON,
                "risk": asdict(risk),
                "execution": {name: asdict(e) for name, e in settings.items()},
                "parameters": parameters,
                "benchmark_replayed": True,
                "label": "Net bps relative to simulated entry notional, conditional on completed trade",
                "overlap": "purge at fold boundary; training weight mean inverse interval concurrency",
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
