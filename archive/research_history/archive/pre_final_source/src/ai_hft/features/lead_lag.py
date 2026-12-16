"""Cross-stock features with explicit, backward-looking lags."""

from __future__ import annotations

import pandas as pd


def cross_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Compare stock responses and estimate correlations on trailing paired returns."""
    frame = frame.copy()
    nvda, crwv = frame["nvda_ret_1s"], frame["crwv_ret_1s"]
    frame["relative_ret_5s"] = frame["crwv_ret_5s"] - frame["nvda_ret_5s"]
    for lag in (0, 1, 5, 10, 30, 60):
        lagged_nvda = nvda.shift(lag)
        frame[f"nvda_lead_corr_{lag}s"] = crwv.rolling(300, min_periods=120).corr(lagged_nvda)
        frame[f"nvda_lagged_ret_{lag}s"] = lagged_nvda
    return frame
