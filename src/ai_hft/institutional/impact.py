"""Causal scenario impact: never empirically calibrated from non-executed orders."""

from __future__ import annotations

import numpy as np
import pandas as pd


def incremental_impact(
    previous: int,
    quantity: int,
    price: float,
    sigma: float,
    volume: float,
    coefficient: float,
    model: str,
) -> float:
    if min(previous, quantity) < 0 or volume <= 0 or sigma < 0 or coefficient < 0:
        raise ValueError("Invalid impact inputs")
    if model not in {"square_root", "linear"}:
        raise ValueError("Unknown impact model")
    power = 0.5 if model == "square_root" else 1.0
    return (
        price
        * coefficient
        * sigma
        * ((previous + quantity) ** (1 + power) - previous ** (1 + power))
        / volume**power
    )


def impact_cost(
    fills: pd.DataFrame, sigma: float, volume: float, coefficient: float, model: str
) -> float:
    if not np.isfinite(sigma) or not np.isfinite(volume) or volume <= 0:
        return np.nan
    total = 0.0
    power = 0.5 if model == "square_root" else 1.0
    if model not in {"square_root", "linear"}:
        raise ValueError("Unknown impact model")
    for _, leg in fills.groupby("leg", sort=False):
        ordered = leg.sort_values("fill_ns")
        quantity = ordered.shares.to_numpy(float)
        cumulative = np.cumsum(quantity)
        total += float(
            np.sum(
                ordered.mid.to_numpy(float)
                * coefficient
                * sigma
                * (cumulative ** (1 + power) - (cumulative - quantity) ** (1 + power))
                / volume**power
            )
        )
    return total


def lagged_forecasts(daily: pd.DataFrame, window: int = 20, minimum: int = 5) -> pd.DataFrame:
    daily = daily.sort_values("date").set_index("date")
    result = pd.DataFrame(index=daily.index)
    for name in ["venue_volume", "daily_rv"]:
        result[name + "_forecast"] = (
            daily[name].shift(1).rolling(window, min_periods=minimum).mean()
        )
    result["history_sessions"] = np.minimum(np.arange(len(daily)), window)
    return result.reset_index()
