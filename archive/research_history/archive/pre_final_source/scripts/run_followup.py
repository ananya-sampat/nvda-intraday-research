"""Compare fixed microstructure mechanisms on the original development and validation only."""

import json
import logging
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.research import DEV, VALID, data_provenance, partitions, provenance, summarize
from ai_hft.strategy.followup import MECHANISMS, fit_buckets, setup
from ai_hft.strategy.risk import Risk

LOG = logging.getLogger(__name__)
HORIZONS = (300, 600, 900)
COLUMNS = [
    "crwv_return_shock_5s",
    "crwv_imbalance",
    "crwv_ofi",
    "crwv_ret_30s",
    "crwv_ofi_5s",
    "crwv_volatility_percentile",
    "crwv_rv_60s",
    "nvda_return_shock_5s",
    "crwv_mid",
]


def target(frame: pd.DataFrame, horizon: int) -> pd.Series:
    return 10_000 * np.log(frame["crwv_mid"].shift(-horizon) / frame["crwv_mid"])


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    out = Path("results/backtests/followup")
    if out.exists():
        raise FileExistsError(out)
    root = Path("data/processed/research")
    dev, val = partitions(root, *DEV), partitions(root, *VALID)
    archive = json.loads(Path("results/backtests/validation/run.json").read_text())
    exe_values, risk_values = archive["settings"]["latency_100"]
    base, risk = Execution(**exe_values), Risk(**risk_values)
    settings = {
        "latency_100": base,
        "latency_500": replace(base, latency_ms=500),
        "double_cost": replace(
            base, fee_per_share=2 * base.fee_per_share, slippage_bps=2 * base.slippage_bps
        ),
    }
    recipes = [(m, h) for m in MECHANISMS for h in HORIZONS]
    cache = {}
    for day, path in {**dev, **val}.items():
        frame = pd.read_parquet(path, columns=COLUMNS)
        # Cache setup and future labels separately. The fit below selects earlier dates only.
        cache[day] = (
            {m: setup(frame, m) for m in MECHANISMS},
            {h: target(frame, h) for h in HORIZONS},
        )
    daily, trades, diagnostics, coefficients = [], [], [], []
    for month in ("2026-08", "2026-09"):
        train = [day for day in cache if day[:7] < month]
        models = {}
        for m, h in recipes:
            model = fit_buckets([(*cache[day][0][m], cache[day][1][h]) for day in train])
            models[m, h] = model
            coefficients.extend(
                {
                    "fold": month,
                    "mechanism": m,
                    "horizon": h,
                    "side": side,
                    "bucket": bucket,
                    "expected_bps": mean,
                }
                for (side, bucket), mean in model.expected_bps.items()
            )
        for day, path in val.items():
            if not day.startswith(month):
                continue
            frame = pd.read_parquet(path)
            events = pd.read_parquet(path.parents[1] / "events" / day / "CRWV.parquet")
            close = frame.index[-1] + pd.Timedelta(seconds=1)
            grids = {
                ms: quote_grid(events, frame.index, close, replace(base, latency_ms=ms))
                for ms in (100, 500)
            }
            for (m, h), model in models.items():
                direction, bucket = cache[day][0][m]
                realized = cache[day][1][h]
                edge = model.predict(direction, bucket)
                name = f"{m}_{h}"
                signed = direction * realized
                diagnostics.append(
                    {
                        "date": day,
                        "recipe": name,
                        "labeled_signals": int(signed.count()),
                        "mean_signed_mid_bps": signed.mean(),
                        "mean_when_forecast_available": signed.where(edge.notna()).mean(),
                    }
                )
                for scenario, execution in settings.items():
                    fills, info = simulate(
                        frame,
                        grids[execution.latency_ms],
                        edge,
                        day,
                        h,
                        execution,
                        risk,
                        candidate=direction.notna(),
                        signal_exits=False,
                    )
                    tags = {"recipe": name, "scenario": scenario}
                    daily.append({**tags, **info})
                    trades.extend({**tags, **trade} for trade in fills)
            LOG.info("session=%s evaluated=%d", day, len(models))
    out.mkdir()
    days, fills = pd.DataFrame(daily), pd.DataFrame(trades)
    for name, table in (
        ("daily", days),
        ("trades", fills),
        ("metrics", summarize(days, fills, risk.capital)),
        ("signed_midpoint", pd.DataFrame(diagnostics)),
        ("models", pd.DataFrame(coefficients)),
    ):
        table.to_csv(out / f"{name}.csv", index=False)
    (out / "run.json").write_text(
        json.dumps(
            {
                "development": data_provenance(dev),
                "validation": data_provenance(val),
                "provenance": provenance(),
                "horizons": HORIZONS,
                "mechanisms": MECHANISMS,
                "risk": asdict(risk),
                "signal_exits": False,
                "execution": {name: asdict(execution) for name, execution in settings.items()},
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
