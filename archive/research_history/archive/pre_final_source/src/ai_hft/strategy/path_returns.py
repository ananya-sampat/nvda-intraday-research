"""Executable, same-session labels for the existing CRWV reversal setup."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, ns
from ai_hft.strategy.risk import Risk

HORIZON = 900
FEATURES = (
    "side",
    "shock",
    "aligned_ofi_1s",
    "aligned_ofi_5s",
    "aligned_imbalance",
    "volatility_bps",
    "volatility_rank",
    "log_depth",
    "spread_bps",
    "aligned_return_30s_bps",
)


def predictors(frame: pd.DataFrame, direction: pd.Series) -> pd.DataFrame:
    """Use only the book and price history available when the signal fires."""
    depth = frame["crwv_bid_size"] + frame["crwv_ask_size"]
    return (
        pd.DataFrame(
            {
                "side": direction,
                "shock": frame["crwv_return_shock_5s"].abs(),
                "aligned_ofi_1s": direction * frame["crwv_ofi"] / depth,
                "aligned_ofi_5s": direction * frame["crwv_ofi_5s"] / depth,
                "aligned_imbalance": direction * frame["crwv_imbalance"],
                "volatility_bps": 10_000 * frame["crwv_rv_60s"],
                "volatility_rank": frame["crwv_volatility_percentile"],
                "log_depth": np.log1p(depth),
                "spread_bps": frame["crwv_spread_bps"],
                "aligned_return_30s_bps": 10_000 * direction * frame["crwv_ret_30s"],
            }
        )
        .loc[direction.notna(), list(FEATURES)]
        .replace([np.inf, -np.inf], np.nan)
    )


def outcomes(
    frame: pd.DataFrame,
    quotes: pd.DataFrame,
    direction: pd.Series,
    day: str,
    execution: Execution,
    risk: Risk,
    *,
    horizon: int = HORIZON,
) -> pd.DataFrame:
    """Replay each candidate from a flat account while preserving session boundaries."""
    records = []
    opportunity = np.full(len(frame), np.nan)
    for i in np.flatnonzero(direction.notna().to_numpy()):
        # Force submission through the forecast gate only. Every physical/risk gate is live.
        opportunity[i] = float(direction.iloc[i]) * 1_000_000
        trips, audit = simulate(
            frame,
            quotes,
            pd.Series(opportunity, index=frame.index),
            day,
            horizon,
            execution,
            risk,
            signal_exits=False,
            net_edge=True,
        )
        opportunity[i] = np.nan
        trip = trips[0] if trips else {}
        status = (
            "completed"
            if trip
            else "unresolved"
            if audit["entries"]
            else "arrival_rejected"
            if audit["entry_order_rejected"]
            else "liquidity_rejected"
            if audit["liquidity_rejected"]
            else "risk_rejected"
        )
        records.append(
            {
                "timestamp": frame.index[i],
                "status": status,
                "decision_ns": int(frame.index[i].value),
                "exit_fill_ns": trip.get("exit_fill_ns"),
                "exit_reason": trip.get("exit_reason"),
                "shares": trip.get("shares"),
                "net_bps": (
                    10_000 * trip["net_pnl"] / (trip["shares"] * trip["price"]) if trip else np.nan
                ),
                "gross_pnl": trip.get("gross_pnl"),
                "net_pnl": trip.get("net_pnl"),
                "spread_cost": trip.get("spread_cost"),
                "fees": trip.get("fees"),
                "slippage": trip.get("slippage"),
            }
        )
    if not records:
        return pd.DataFrame(
            index=frame.index[:0],
            columns=[
                "status",
                "decision_ns",
                "exit_fill_ns",
                "exit_reason",
                "shares",
                "net_bps",
                "gross_pnl",
                "net_pnl",
                "spread_cost",
                "fees",
                "slippage",
                "uniqueness",
            ],
        )
    labels = pd.DataFrame.from_records(records).set_index("timestamp")
    labels["exit_fill_ns"] = pd.array([row["exit_fill_ns"] for row in records], dtype="Int64")
    labels["uniqueness"] = np.nan
    if labels["status"].eq("completed").any():
        filled = labels.loc[labels["status"].eq("completed")]
        labels.loc[filled.index, "uniqueness"] = uniqueness(
            ns(frame.index),
            filled["decision_ns"].to_numpy(),
            filled["exit_fill_ns"].to_numpy(dtype="int64"),
        )
    return labels


def uniqueness(clock: np.ndarray, start: np.ndarray, end: np.ndarray) -> np.ndarray:
    """Mean inverse label concurrency over each realized decision-to-exit interval."""
    lo = np.searchsorted(clock, start, side="left")
    hi = np.searchsorted(clock, end, side="right")
    delta = np.bincount(lo, minlength=len(clock) + 1) - np.bincount(hi, minlength=len(clock) + 1)
    concurrency = delta.cumsum()[:-1]
    inverse = np.divide(1.0, concurrency, out=np.zeros(len(clock)), where=concurrency > 0)
    area = np.r_[0.0, inverse.cumsum()]
    return (area[hi] - area[lo]) / (hi - lo)


def eligible_training(labels: pd.DataFrame, evaluation_start: pd.Timestamp) -> pd.DataFrame:
    """Purge every label ending at or beyond the first evaluation decision."""
    return labels.loc[
        labels["status"].eq("completed")
        & labels["decision_ns"].lt(evaluation_start.value)
        & labels["exit_fill_ns"].lt(evaluation_start.value)
    ]
