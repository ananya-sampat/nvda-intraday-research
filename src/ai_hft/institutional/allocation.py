"""Exploratory chronological capital gate with joint block-bootstrap lower bounds."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ai_hft.institutional.data import ROOT


def simultaneous_lower_bounds(training: np.ndarray, seed: int = 20261211) -> np.ndarray:
    training = np.asarray(training, float)
    if training.ndim != 2 or len(training) < 60 or not np.isfinite(training).all():
        raise ValueError("Sixty complete prior sessions required")
    n = len(training)
    block = 5
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(2000, int(np.ceil(n / block))))
    indices = (starts[..., None] + np.arange(block)).reshape(2000, -1)[:, :n]
    centered = training - training.mean(axis=0)
    means = centered[indices].mean(axis=1)
    std = means.std(axis=0, ddof=1)
    safe = np.where(std > 1e-12, std, 1.0)
    critical = max(0, float(np.quantile((means / safe).max(axis=1), 0.95)))
    return training.mean(axis=0) - critical * std


def walkforward(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Decisions at the first session of a month use at most 60 strictly prior rows."""
    panel = panel.sort_index()
    scales = list(panel.columns)
    chosen = 0
    decisions = []
    days = []
    prior_month = None
    for day, row in panel.iterrows():
        month = str(day)[:7]
        if month != prior_month:
            past = panel.loc[panel.index < day].dropna().tail(60)
            chosen = 0
            bounds = [np.nan] * len(scales)
            if len(past) >= 60:
                bounds = simultaneous_lower_bounds(past.to_numpy())
                feasible = [
                    scale
                    for scale, lower in zip(scales, bounds, strict=True)
                    if lower > 25000 * float(scale) * 0.03 / 252
                ]
                chosen = min(feasible) if feasible else 0
            decisions.append(
                {
                    "date": str(day),
                    "history_sessions": len(past),
                    "chosen_scale": chosen,
                    **{
                        f"joint_daily_lcb_scale_{s}": v for s, v in zip(scales, bounds, strict=True)
                    },
                }
            )
            prior_month = month
        net = float(row[chosen]) if chosen and np.isfinite(row[chosen]) else 0.0
        days.append(
            {"date": str(day), "scale": chosen, "allocated_capital": 25000 * chosen, "net_pnl": net}
        )
    return pd.DataFrame(decisions), pd.DataFrame(days)


def main():
    stressed = pd.read_csv(ROOT / "private/impact_daily.csv")
    data = stressed.query(
        "method == 'front300_childfees_decisionbound' and impact_model == 'square_root' and impact_y == 0.5"
    )
    panel = data.pivot(index="date", columns="scale", values="net_pnl").reindex(
        columns=[100, 500, 1000]
    )
    all_days = pd.read_csv(ROOT / "private/baseline_daily.csv").date
    panel = panel.reindex(all_days)
    decisions, daily = walkforward(panel)
    decisions.to_csv(ROOT / "tables/allocation_decisions.csv", index=False)
    daily.to_csv(ROOT / "private/walkforward_allocation_daily.csv", index=False)
    summary = {
        "net_pnl": float(daily.net_pnl.sum()),
        "allocated_sessions": int(daily.scale.gt(0).sum()),
        "max_scale": float(daily.scale.max()),
        "minimum_training_sessions": 60,
        "training_window": 60,
        "capital_hurdle_annual": 0.03,
        "joint_confidence": 0.95,
        "candidate_scales": [100, 500, 1000],
        "method": "fixed conservative front schedule, sqrt impact Y=.5; smallest passing scale",
        "status": "adaptive_exploratory_all_history_reused",
        "zero_when_uncertain": "cash allocation, not imputed stock returns",
        "selection_correction": "joint five-session block-bootstrap bounds across three scales; not entire research-program correction",
    }
    pd.DataFrame([summary]).to_csv(ROOT / "tables/walkforward_allocation.csv", index=False)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
