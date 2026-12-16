"""Economically motivated scores for the same CRWV execution and risk rules."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

CANDIDATES = ("lead_lag", "order_flow", "liquidity_reversion")


@dataclass(frozen=True)
class SignalRules:
    nvda_shock: float = 1.5
    response_ratio: float = 0.5
    flow_threshold: float = 0.5
    flow_clip: float = 4.0
    flow_imbalance: float = 0.10
    reversion_shock: float = 2.0
    reversion_imbalance: float = 0.15
    reversion_fraction: float = 0.5


def scores(frame: pd.DataFrame, candidate: str, settings: SignalRules = SignalRules()) -> pd.Series:
    """Return a signed directional score in basis points before calibration."""
    volatility = frame["crwv_rv_60s"] * np.sqrt(5 / 60)
    ret = frame["crwv_ret_5s"]
    flow = frame["crwv_ofi_5s"] / (frame["crwv_bid_size"] + frame["crwv_ask_size"])
    imbalance = frame["crwv_imbalance"]
    if candidate == "lead_lag":
        shock = frame["nvda_return_shock_5s"]
        direction = np.sign(shock)
        residual = (settings.response_ratio * frame["nvda_ret_5s"] - ret) * direction
        return (10_000 * residual * direction).where(
            shock.abs().ge(settings.nvda_shock) & (flow * direction).gt(0) & residual.gt(0)
        )
    if candidate == "order_flow":
        direction = np.sign(flow)
        return (10_000 * volatility * flow.clip(-settings.flow_clip, settings.flow_clip)).where(
            flow.abs().ge(settings.flow_threshold)
            & (imbalance * direction).gt(settings.flow_imbalance)
        )
    if candidate == "liquidity_reversion":
        direction = -np.sign(ret)
        return (-10_000 * settings.reversion_fraction * ret).where(
            frame["crwv_return_shock_5s"].abs().ge(settings.reversion_shock)
            & (imbalance * direction).gt(settings.reversion_imbalance)
            & (frame["crwv_ofi"] * direction).gt(0)
        )
    raise ValueError(f"Unknown candidate: {candidate}")


def estimated_cost(frame: pd.DataFrame, fee: float, slippage_bps: float) -> pd.Series:
    """Approximate two marketable fills, holding spread and price constant."""
    return frame["crwv_spread_bps"] + 20_000 * fee / frame["crwv_mid"] + 2 * slippage_bps
