"""Session-local price, spread and depth features."""

from __future__ import annotations

import numpy as np
import pandas as pd

HORIZONS = (1, 5, 10, 30, 60)


def price_features(observations: pd.DataFrame) -> pd.DataFrame:
    """Calculate backward log returns and reject windows spanning quote gaps."""
    frame = observations.copy()
    frame["mid"] = (frame["bid"] + frame["ask"]) / 2
    frame["spread"] = frame["ask"] - frame["bid"]
    frame["spread_bps"] = 10_000 * frame["spread"] / frame["mid"]
    depth = frame["bid_size"] + frame["ask_size"]
    frame["imbalance"] = (frame["bid_size"] - frame["ask_size"]) / depth
    frame["bid_depth_change"] = frame["bid_size"].astype(float).diff()
    frame["ask_depth_change"] = frame["ask_size"].astype(float).diff()
    mid_log = np.log(frame["mid"])
    for horizon in HORIZONS:
        complete = frame["quote_valid"].rolling(horizon + 1).sum().eq(horizon + 1)
        frame[f"ret_{horizon}s"] = mid_log.diff(horizon).where(complete)
        frame[f"mid_change_{horizon}s"] = frame["mid"].diff(horizon).where(complete)
    frame["ofi_5s"] = frame["ofi"].rolling(5).sum()
    frame["ofi_persistence_30s"] = np.sign(frame["ofi"]).rolling(30).mean()
    volume = frame["volume"].rolling(10).sum()
    signed_volume = frame["signed_volume"].rolling(10).sum()
    frame["trade_pressure_10s"] = signed_volume / volume.where(volume > 0)
    return frame
