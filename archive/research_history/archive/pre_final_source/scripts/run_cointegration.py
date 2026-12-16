"""Test a frozen NVDA–CRWV equilibrium on development and validation only."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.metrics import block_interval
from ai_hft.research import DEV, VALID, data_provenance, partitions, provenance
from ai_hft.strategy.cointegration import (
    adf,
    break_scan,
    equilibrium,
    fit_correction,
    kpss,
    unit_root_bootstrap,
)

HORIZONS = (30, 60, 120)
NAMES = {"linear": (False, False), "threshold": (False, True), "hinge_threshold": (True, True)}
COLUMNS = ["crwv_mid", "nvda_mid", "crwv_spread_bps", "nvda_spread_bps"]


def sample(paths):
    daily, intervals = [], []
    for day, path in paths.items():
        frame = pd.read_parquet(path, columns=COLUMNS)
        close = frame.iloc[-60:][COLUMNS[:2]].dropna().iloc[-1]
        daily.append({"date": day, **close.to_dict()})
        # A fixed within-session grid; retain missing rows so a lag cannot jump a missing quote.
        timestamp = frame.index
        grid = frame.loc[(timestamp.minute % 30 == 0) & (timestamp.second == 0)].copy()
        grid["date"] = day
        intervals.append(grid)
    return pd.DataFrame(daily).set_index("date"), pd.concat(intervals)


def pairs(frame, horizon):
    """Use nonoverlapping paths on a horizon-specific grid with same-session exits."""
    stride = horizon // 30
    starts = frame.groupby("date").cumcount() % stride == 0
    closes = frame.groupby("date")[COLUMNS[:2]].shift(-stride).add_suffix("_exit")
    table = frame.join(closes).loc[starts].dropna()
    return table


def values(frame, *, exit_=False):
    suffix = "_exit" if exit_ else ""
    return np.log(frame[[c + suffix for c in COLUMNS[:2]]].to_numpy())


def fit(development, daily):
    roots = {}
    log_daily = values(daily)
    for name, price in zip(COLUMNS[:2], log_daily.T, strict=True):
        roots[name] = {
            "level_adf": adf(price),
            "return_adf": adf(np.diff(price)),
            "level_kpss": kpss(price),
            "return_kpss": kpss(np.diff(price)),
        }
    inference = unit_root_bootstrap(log_daily)
    split, gain, break_p = break_scan(log_daily)
    break_diagnostics = {
        "first_session_after_break": daily.index[split],
        "sse_gain": gain,
        "bootstrap_p": break_p,
        "left_beta": equilibrium(log_daily[:split]).left,
        "right_beta": equilibrium(log_daily[split:]).left,
        "monthly_betas": {
            month: equilibrium(values(rows)).left
            for month, rows in daily.groupby(daily.index.str[:7])
        },
    }
    models = {}
    for name, (hinge, threshold) in NAMES.items():
        level = equilibrium(log_daily, nonlinear=hinge)
        models[name] = (level, {})
        for h in HORIZONS:
            table = pairs(development, h)
            start = level.residual(values(table))
            finish = level.residual(values(table, exit_=True))
            models[name][1][h] = fit_correction(start, finish - start, threshold=threshold)
    return roots, inference, break_diagnostics, models


def diagnostics(frame, models):
    individual, summary = [], []
    for name, (level, corrections) in models.items():
        for h, correction in corrections.items():
            table = pairs(frame, h)
            start = values(table)
            finish = values(table, exit_=True)
            residual = level.residual(start)
            change = level.residual(finish) - residual
            prediction = correction.predict(residual)
            side = np.sign(prediction)
            active = side != 0
            crwv_move = 10_000 * side * (finish[:, 0] - start[:, 0])
            pair_move = 10_000 * side * change
            beta = np.where(start[:, 1] <= level.knot, level.left, level.right)
            linear_hedged = crwv_move - 10_000 * side * beta * (finish[:, 1] - start[:, 1])
            # Indicative round-trip cost using entry spreads for both legs, not fill simulation.
            fees = 100 / np.exp(start)
            crwv_cost = table["crwv_spread_bps"].to_numpy() + fees[:, 0] + 2
            pair_cost = crwv_cost + np.abs(beta) * (
                table["nvda_spread_bps"].to_numpy() + fees[:, 1] + 2
            )
            implied = pd.DataFrame(
                {
                    "date": table["date"].to_numpy(),
                    "residual": residual,
                    "change": change,
                    "prediction": prediction,
                    "active": active,
                    "correction_bps": pair_move,
                    "indicative_pair_net_bps": linear_hedged - pair_cost,
                    "indicative_crwv_net_bps": crwv_move - crwv_cost,
                },
                index=table.index,
            ).assign(model=name, horizon_minutes=h)
            individual.append(implied)
            for month, sample in {
                "all": implied,
                **dict(tuple(implied.groupby(implied.date.str[:7]))),
            }.items():
                used = sample.loc[sample["active"]]
                by_day = used.groupby("date")["correction_bps"].mean()
                lower, upper = block_interval(by_day.to_numpy())
                denominator = np.square(sample["change"]).sum()
                summary.append(
                    {
                        "model": name,
                        "horizon_minutes": h,
                        "period": month,
                        "observations": len(sample),
                        "active": len(used),
                        "active_days": len(by_day),
                        "r2_vs_no_correction": 1
                        - np.square(sample["change"] - sample["prediction"]).sum() / denominator,
                        "correct_direction_fraction": used["correction_bps"].gt(0).mean(),
                        "daily_mean_convergence_bps": by_day.mean(),
                        "convergence_ci_low": lower,
                        "convergence_ci_high": upper,
                        "indicative_pair_net_bps": used["indicative_pair_net_bps"].mean(),
                        "indicative_crwv_net_bps": used["indicative_crwv_net_bps"].mean(),
                    }
                )
    return pd.concat(individual), pd.DataFrame(summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=Path("results/backtests/cointegration"), type=Path)
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=False)
    root = Path("data/processed/research")
    dev_paths = partitions(root, *DEV)
    dev_day, dev = sample(dev_paths)
    roots, inference, breaks, models = fit(dev, dev_day)
    # Prespecified gate: one of two hypotheses at Bonferroni 2.5%, with no detected break.
    eligible = (
        min(inference[key]["bootstrap_p"] for key in ("linear_eg", "threshold_search")) < 0.025
    )
    frozen = {
        "roots": roots,
        "inference": inference,
        "breaks": breaks,
        "development_gate": bool(eligible and breaks["bootstrap_p"] >= 0.05),
        "development": data_provenance(dev_paths),
        "provenance": provenance(),
        "models": {
            name: {
                "equilibrium": asdict(level),
                "correction": {h: asdict(c) for h, c in cs.items()},
            }
            for name, (level, cs) in models.items()
        },
        "gate": "Linear EG or nonlinear threshold search p<.025 and break diagnostic p>=.05. "
        "Primary validation 60m must improve zero forecast and show positive convergence "
        "interval and indicative margins in both months before any execution experiment.",
    }
    (out / "freeze.json").write_text(json.dumps(frozen, indent=2) + "\n")
    val_paths = partitions(root, *VALID)
    val_day, val = sample(val_paths)
    observations, metrics = diagnostics(val, models)
    diagnostics(dev, models)[1].to_csv(out / "development-fit.csv", index=False)
    observations.to_parquet(out / "validation-paths.parquet")
    metrics.to_csv(out / "validation-convergence.csv", index=False)
    daily = pd.concat([dev_day, val_day])
    for name, (level, _) in models.items():
        daily[name] = level.residual(values(daily))
    daily.to_csv(out / "daily-residuals.csv")
    rows = []
    for label, subset in (("development", dev), ("validation", val)):
        one = subset.groupby("date")[COLUMNS[:2]].transform(lambda x: np.log(x).diff())
        rows.append({"window": label, "return_correlation_30m": one.corr().iloc[0, 1]})
    pd.DataFrame(rows).to_csv(out / "return-correlation.csv", index=False)
    (out / "validation.json").write_text(
        json.dumps(
            {
                "validation": data_provenance(val_paths),
                "refitted": False,
                "orders_simulated": False,
            },
            indent=2,
        )
        + "\n"
    )
    print(
        json.dumps(
            {key: frozen[key] for key in ("roots", "inference", "breaks", "development_gate")},
            indent=2,
        )
    )
    print(metrics.query("horizon_minutes == 60").to_string(index=False))


if __name__ == "__main__":
    main()
