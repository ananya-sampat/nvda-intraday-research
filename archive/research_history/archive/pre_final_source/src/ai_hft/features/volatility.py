"""Trailing, session-local realized volatility and shocks."""

from __future__ import annotations

import numpy as np
import pandas as pd


def volatility_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Use prior volatility when standardizing a current return."""
    squared = frame["ret_1s"].pow(2)
    rv = np.sqrt(squared.rolling(60).sum())
    prior = rv.shift(5)
    frame = frame.assign(rv_60s=rv)
    frame["return_shock_5s"] = frame["ret_5s"] / (prior.where(prior > 0) * np.sqrt(5 / 60))
    prior_median = rv.shift().rolling(1800, min_periods=300).median()
    frame["volatility_shock"] = rv / prior_median.where(prior_median > 0)
    # Trailing rank including the observation being ranked, with averaged ties.
    frame["volatility_percentile"] = rv.rolling(1801, min_periods=301).rank(pct=True)
    return frame
