"""Causal long-horizon CRWV dislocation features and directional hypotheses."""

from __future__ import annotations

import numpy as np
import pandas as pd

MECHANISMS = ("replenishment_reversal", "withdrawal_momentum")
HORIZONS = (1800, 3600, 7200)


def features(frame: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """Compute session-local diagnostics on completed minute intervals."""
    minutes = {"rule": "1min", "label": "right", "closed": "right"}
    trade = events.loc[
        events["action"].eq("T")
        & events["trade_price"].gt(0)
        & events["size"].gt(0)
        & (events["flags"].astype("int64") & (4 | 8 | 32)).eq(0)
        & events["available"].ge(frame.index[0] - pd.Timedelta(seconds=1))
        & events["available"].le(frame.index[-1]),
        ["available", "trade_price", "size"],
    ].set_index("available")
    volume = trade["size"].resample(**minutes).sum()
    notional = (trade["trade_price"] * trade["size"]).resample(**minutes).sum()
    mid = frame["crwv_mid"].resample(**minutes).last()
    nvda = frame["nvda_mid"].resample(**minutes).last()
    volume = volume.reindex(mid.index, fill_value=0).cumsum()
    vwap = notional.reindex(mid.index, fill_value=0).cumsum() / volume.where(volume > 0)
    depth = (frame["crwv_bid_size"] + frame["crwv_ask_size"]).resample(**minutes).median()
    spread = frame["crwv_spread_bps"].resample(**minutes).median()
    ofi = frame["crwv_ofi"].resample(**minutes).sum(min_count=1)
    log_mid = np.log(mid)
    prior = np.sqrt(log_mid.diff().pow(2).rolling(60, min_periods=45).sum()).shift(15)
    scale = (prior * np.sqrt(15 / 60)).clip(lower=0.001)
    return pd.DataFrame(
        {
            "dislocation": log_mid.diff(15) / scale,
            "vwap_gap": np.log(mid / vwap) / scale,
            "vwap": vwap,
            "sizing_rv_60s": np.sqrt(log_mid.diff().pow(2).rolling(60, min_periods=45).mean()),
            "depth_ratio": depth.rolling(3).median()
            / depth.shift(15).rolling(30, min_periods=20).median(),
            "spread_ratio": spread.rolling(3).median()
            / spread.shift(15).rolling(30, min_periods=20).median(),
            "replenishment": depth.rolling(3).median()
            / depth.shift(3).rolling(12, min_periods=8).min(),
            "prior_flow": ofi.shift(3).rolling(12, min_periods=8).sum(),
            "current_flow": ofi.rolling(3).sum(),
            "flow_persistence": np.sign(ofi).rolling(5).sum(),
            "nvda_return_15m": np.log(nvda).diff(15),
        }
    )


def direction(diagnostics: pd.DataFrame, mechanism: str, index: pd.DatetimeIndex) -> pd.Series:
    """Choose a trade direction under a fixed 15-minute shock and VWAP rule."""
    d = diagnostics
    move = np.sign(d["dislocation"])
    large = (d["dislocation"].abs() >= 2) & (move * d["vwap_gap"] >= 1)
    withdrawal = (d["depth_ratio"] <= 0.85) | (d["spread_ratio"] >= 1.20)
    if mechanism == "replenishment_reversal":
        signal = -move
        allowed = (
            (d["replenishment"] >= 1.15)
            & (move * d["prior_flow"] > 0)
            & (signal * d["current_flow"] > 0)
            & (withdrawal | (d["replenishment"] >= 1.35))
        )
    elif mechanism == "withdrawal_momentum":
        signal = move
        allowed = withdrawal & (move * d["current_flow"] > 0) & (move * d["flow_persistence"] >= 3)
    else:
        raise ValueError(f"Unknown dislocation mechanism: {mechanism}")
    return signal.where(large & allowed & (d.index.minute % 5 == 0)).reindex(index)


def calibrate(labels: pd.DataFrame, cutoff: pd.Timestamp) -> tuple[float, int, int]:
    """Purged, overlap-weighted daily mean with ten zero-return pseudo-sessions."""
    from ai_hft.strategy.path_returns import eligible_training

    selected = eligible_training(labels, cutoff)
    if selected.empty:
        return 0.0, 0, 0
    grouped = selected.assign(value=selected["net_bps"] * selected["uniqueness"]).groupby("date")
    days = grouped["value"].sum() / grouped["uniqueness"].sum()
    return float(days.sum() / (10 + len(days))), len(selected), len(days)
