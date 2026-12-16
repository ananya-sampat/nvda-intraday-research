"""Reusable Phase 1 data-quality tables."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def coverage_table(run: Path) -> pd.DataFrame:
    """Flatten manifest coverage diagnostics for use in exploratory notebooks."""
    manifest = json.loads((run / "manifest.json").read_text())
    rows = [
        {"date": day, "symbol": symbol, **quality}
        for day, session in manifest["sessions"].items()
        for symbol, quality in session["coverage"].items()
    ]
    coverage = pd.DataFrame(rows)
    if "grid_seconds" in coverage:
        coverage["quote_coverage"] = coverage["valid_quote_seconds"] / coverage["grid_seconds"]
    return coverage


def lead_lag_diagnostics(paths: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Estimate signed-lag correlation and candidate midpoint decay without overnight pairs."""
    from ai_hft.strategy.signals import CANDIDATES, scores

    pairs, responses = [], []
    for path in paths:
        frame = pd.read_parquet(path)
        leader, follower = frame["nvda_ret_1s"], frame["crwv_ret_1s"]
        regime = frame["crwv_volatility_percentile"].ge(0.67)
        for label, mask in (
            ("All", regime.notna()),
            ("High CRWV volatility", regime & frame["crwv_volatility_percentile"].notna()),
        ):
            for lag in (-60, -30, -10, -5, -1, 0, 1, 5, 10, 30, 60):
                lagged = leader.shift(lag)
                valid = mask & lagged.notna() & follower.notna()
                corr = (
                    lagged.loc[valid].corr(follower.loc[valid])
                    if valid.sum() >= 120
                    else float("nan")
                )
                pairs.append(
                    {"date": path.stem, "regime": label, "lag_seconds": lag, "correlation": corr}
                )
        for candidate in CANDIDATES:
            direction = scores(frame, candidate)
            direction = direction / direction.abs()
            for horizon in (5, 10, 30, 60, 120, 300):
                future = 10_000 * (frame["crwv_mid"].shift(-horizon) / frame["crwv_mid"] - 1)
                move = direction * future
                for label, mask in (("All", move.notna()), ("High CRWV volatility", regime)):
                    selected = move.loc[mask].dropna()
                    responses.append(
                        {
                            "date": path.stem,
                            "candidate": candidate,
                            "regime": label,
                            "horizon_seconds": horizon,
                            "mean_bps": selected.mean(),
                            "n": len(selected),
                        }
                    )
    return pd.DataFrame(pairs), pd.DataFrame(responses)
