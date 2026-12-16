"""Causal minute-scale continuation signals using Nasdaq CRWV prints and quotes."""

from __future__ import annotations

import numpy as np
import pandas as pd

RULES = ("price", "order_flow", "liquidity")
HOLD_SECONDS = (600, 1800, 3600)


def features(frame: pd.DataFrame) -> pd.DataFrame:
    """Build right-closed minute features from the prepared one-second stream."""
    minute = {"rule": "1min", "closed": "right", "label": "right"}
    mid = frame[["crwv_mid", "nvda_mid"]].resample(**minute).last()
    delta = np.log(mid["crwv_mid"]).diff()
    squared = delta.pow(2)
    prior = np.sqrt(squared.shift(10).rolling(30, min_periods=24).mean())
    recent = np.sqrt(squared.rolling(10, min_periods=8).mean())
    depth = (frame["crwv_bid_size"] + frame["crwv_ask_size"]).resample(**minute).median()
    spread = frame["crwv_spread_bps"].resample(**minute).median()
    buy = frame["crwv_buy_volume"].resample(**minute).sum()
    sell = frame["crwv_sell_volume"].resample(**minute).sum()
    signed = buy - sell
    known = (buy + sell).rolling(5).sum()
    vol = frame["crwv_volume"].resample(**minute).sum().rolling(5).sum()
    return pd.DataFrame(
        {
            "impulse": np.log(mid["crwv_mid"]).diff(10),
            "shock": np.log(mid["crwv_mid"]).diff(10) / (prior * np.sqrt(10)).clip(lower=0.001),
            "expansion": recent / prior.where(prior > 0),
            "sizing_volatility": np.sqrt(squared.rolling(60, min_periods=30).mean()),
            "aggressive_imbalance": signed.rolling(5).sum() / known.where(known > 0),
            "aggressive_persistence": np.sign(signed).rolling(5).sum(),
            "known_fraction": known / vol.where(vol > 0),
            "depth_ratio": depth.rolling(3).median()
            / depth.shift(10).rolling(20, min_periods=15).median(),
            "spread_ratio": spread.rolling(3).median()
            / spread.shift(10).rolling(20, min_periods=15).median(),
            "nvda_impulse": np.log(mid["nvda_mid"]).diff(10),
        }
    )


def signal(diag: pd.DataFrame, rule: str, *, nvda: bool = False) -> pd.Series:
    """Set direction on fixed five-minute decision times. NVDA is a sign overlay."""
    direction = np.sign(diag["impulse"])
    ok = (diag["shock"].abs() >= 1.25) & (diag["impulse"].abs() >= 0.0015)
    if rule in {"order_flow", "liquidity"}:
        ok &= (
            (direction * diag["aggressive_imbalance"] >= 0.10)
            & (direction * diag["aggressive_persistence"] >= 3)
            & (diag["known_fraction"] >= 0.25)
        )
    if rule == "liquidity":
        ok &= ((diag["depth_ratio"] <= 0.85) | (diag["spread_ratio"] >= 1.15)) & (
            diag["expansion"] >= 1.15
        )
    if rule not in RULES:
        raise ValueError(f"Unknown rule {rule}")
    if nvda:
        ok &= direction * diag["nvda_impulse"] > 0
    return direction.where(ok & (diag.index.minute % 5 == 0))


def session_eligible(
    signal_: pd.Series, final_decision: pd.Timestamp, horizon: int, liquidation_buffer: int
) -> pd.Series:
    """Choose only decisions whose entire hold fits before the engine cutoff."""
    return signal_.where(
        signal_.index < final_decision - pd.Timedelta(seconds=horizon + liquidation_buffer)
    )
