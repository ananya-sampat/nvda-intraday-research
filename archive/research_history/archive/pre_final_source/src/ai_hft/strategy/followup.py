"""Conditional empirical forecasts for prespecified microstructure mechanisms."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MECHANISMS = ("liquidity_reversal", "volatility_momentum", "nvda_momentum")


def setup(frame: pd.DataFrame, mechanism: str) -> tuple[pd.Series, pd.Series]:
    """Return candidate direction and an observable strength bucket."""
    local = frame["crwv_return_shock_5s"]
    depth = frame["crwv_imbalance"]
    ofi = frame["crwv_ofi"]
    if mechanism == "liquidity_reversal":
        direction = -np.sign(local)
        allowed = (local.abs() >= 2) & (direction * depth > 0.10) & (direction * ofi > 0)
        strength = local.abs()
    elif mechanism == "volatility_momentum":
        direction = np.sign(frame["crwv_ret_30s"])
        flow = frame["crwv_ofi_5s"]
        allowed = (
            (frame["crwv_volatility_percentile"] >= 0.67)
            & (direction * flow > 0)
            & (direction * depth > 0.10)
        )
        strength = (
            frame["crwv_ret_30s"].abs()
            / frame["crwv_rv_60s"].where(frame["crwv_rv_60s"] > 0)
            * np.sqrt(2)
        )
    elif mechanism == "nvda_momentum":
        shock = frame["nvda_return_shock_5s"]
        direction = np.sign(shock)
        allowed = (shock.abs() >= 2) & (direction * depth > 0.10)
        strength = shock.abs()
    else:
        raise ValueError(f"Unknown mechanism: {mechanism}")
    return direction.where(allowed & (strength >= 1)), pd.Series(
        np.searchsorted([2.0, 3.0, 4.0], strength), index=frame.index
    )


@dataclass(frozen=True)
class BucketForecast:
    expected_bps: dict[tuple[int, int], float]

    def predict(self, direction: pd.Series, bucket: pd.Series) -> pd.Series:
        """Preserve the economic direction and abstain when its fitted mean is nonpositive."""
        edge = pd.Series(np.nan, index=direction.index)
        for (side, strength), estimate in self.expected_bps.items():
            if estimate > 0:
                edge.loc[direction.eq(side) & bucket.eq(strength)] = side * estimate
        return edge


def fit_buckets(sessions: list[tuple[pd.Series, pd.Series, pd.Series]]) -> BucketForecast:
    """Shrink signed training means toward zero and weight sessions equally."""
    records = []
    for direction, bucket, returns in sessions:
        sample = pd.DataFrame({"side": direction, "bucket": bucket, "move": direction * returns})
        records.append(sample.dropna().groupby(["side", "bucket"])["move"].mean())
    table = pd.concat(records, axis=1)
    # Twenty pseudo-sessions with a zero expected return, applied separately by bucket.
    means = table.sum(axis=1) / (20 + table.count(axis=1))
    return BucketForecast(means.to_dict())
