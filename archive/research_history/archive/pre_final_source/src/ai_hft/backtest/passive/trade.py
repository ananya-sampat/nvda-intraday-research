"""Risk-sized passive opportunity with a latency-aware marketable liquidation."""

from __future__ import annotations

from ai_hft.compat import strict_zip

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ai_hft.backtest.execution import Execution, ns
from ai_hft.backtest.passive.queue import PRICE_SCALE, Batch, Book, Request, replay_entry
from ai_hft.strategy.risk import Risk

SECOND = 1_000_000_000


@dataclass(frozen=True)
class Passive:
    rest_ms: int = 3_000
    cancel_latency_ms: int = 100
    fee_per_share: float = 0.005

    def __post_init__(self) -> None:
        if self.rest_ms <= 0 or self.cancel_latency_ms < 0 or self.fee_per_share < 0:
            raise ValueError("Invalid passive duration, cancel latency or fee.")


def simulate_opportunity(
    frame: pd.DataFrame,
    quotes: pd.DataFrame,
    batches: Iterable[Batch],
    decision: pd.Timestamp,
    side: int,
    *,
    verified_start: bool,
    initial_book: Book | None = None,
    execution: Execution,
    risk: Risk,
    passive: Passive = Passive(),
    realized_today: float = 0.0,
    horizon: int = 900,
) -> dict:
    """Apply the existing exposure and stop policy to one flat-account candidate."""
    if side not in {-1, 1} or horizon <= 0 or not frame.index.equals(quotes.index):
        raise ValueError("Invalid side, horizon or exit grid.")
    row = frame.loc[decision]
    clock = ns(frame.index)
    cutoff = int(clock[-1]) - risk.liquidation_seconds * SECOND
    buffers = (execution.latency_ms + passive.rest_ms + passive.cancel_latency_ms) * 1_000_000
    if (
        decision.value < clock[0] + risk.entry_open_seconds * SECOND
        or decision.value + buffers + horizon * SECOND >= cutoff
        or realized_today <= -risk.daily_loss
        or (side < 0 and not execution.short_allowed)
    ):
        return {"status": "risk_rejected"}
    mid, rv, spread = row[["crwv_mid", "crwv_rv_60s", "crwv_spread_bps"]]
    depth = min(row["crwv_bid_size"], row["crwv_ask_size"])
    if not np.isfinite([mid, rv, spread, depth]).all() or spread > risk.max_spread_bps:
        return {"status": "liquidity_rejected"}
    if mid <= 0 or rv < 0 or spread <= 0 or depth <= 0:
        return {"status": "liquidity_rejected"}
    distance = max(risk.stop_bps / 10_000, rv * math.sqrt(horizon / 60))
    shares = math.floor(
        min(
            risk.max_shares,
            risk.exposure / mid,
            risk.risk_per_trade / (mid * distance),
            depth * execution.depth_fraction,
        )
    )
    if not shares:
        return {"status": "risk_rejected"}
    limit = float(row["crwv_bid" if side > 0 else "crwv_ask"])
    if not np.isfinite(limit) or limit <= 0:
        return {"status": "liquidity_rejected"}
    entry = replay_entry(
        batches,
        Request(
            decision.value,
            "B" if side > 0 else "A",
            round(limit * PRICE_SCALE),
            shares,
            execution.latency_ms,
            passive.cancel_latency_ms,
            passive.rest_ms,
        ),
        verified_start=verified_start,
        initial_book=initial_book,
        marks=strict_zip(clock, frame["crwv_mid"], strict=True),
        stop_bps=risk.stop_bps,
        target_bps=risk.target_bps,
    )
    filled = sum(fill.shares for fill in entry.fills)
    result = {
        "status": entry.status,
        "requested": shares,
        "filled": filled,
        "queue_ahead": entry.ahead_at_arrival,
        "entry_done_ns": entry.done_ns,
        "entry_fills": [
            {"time_ns": f.time_ns, "shares": f.shares, "price": f.price / PRICE_SCALE}
            for f in entry.fills
        ],
    }
    if not filled or entry.status == "ambiguous_cross":
        return result
    first_fill = entry.fills[0].time_ns
    result["first_fill_ns"] = first_fill
    reference_mid = entry.fills[0].reference_mid
    reason = entry.risk_trigger
    failed = 0
    pending = entry.done_ns + 1
    exit_side = "bid" if side > 0 else "ask"
    for decision_ns, at, quote, size, mark, observed in strict_zip(
        clock,
        ns(quotes["arrival"]),
        quotes[exit_side],
        quotes[f"{exit_side}_size"],
        frame["crwv_mid"],
        ns(quotes["observed"]),
        strict=True,
    ):
        if decision_ns < pending:
            continue
        if reason is None:
            move = side * (mark / reference_mid - 1) * 10_000
            if decision_ns >= cutoff:
                reason = "session"
            elif move <= -risk.stop_bps:
                reason = "stop"
            elif move >= risk.target_bps:
                reason = "target"
            elif decision_ns - first_fill >= horizon * SECOND:
                reason = "time"
        if reason is None:
            continue
        if not np.isfinite([quote, size]).all() or filled > size * execution.depth_fraction:
            pending = at + execution.max_wait_ms * 1_000_000
            failed += 1
            continue
        exit_price = quote * (1 - side * execution.slippage_bps / 10_000)
        fees = filled * (passive.fee_per_share + execution.fee_per_share)
        # Signed markout is measured from the passive fill price; it includes spread capture.
        return {
            **result,
            "status": "completed",
            "entry_status": entry.status,
            "exit_fill_ns": int(observed),
            "exit_reason": reason,
            "exit_price": exit_price,
            "fees": fees,
            "exit_rejections": failed,
            "net_pnl": side * filled * (exit_price - limit) - fees,
            "markout_bps": {
                str(seconds): (
                    float(side * (frame["crwv_mid"].iloc[idx] / limit - 1) * 10_000)
                    if (idx := int(np.searchsorted(clock, first_fill + seconds * SECOND)))
                    < len(clock)
                    and np.isfinite(frame["crwv_mid"].iloc[idx])
                    else None
                )
                for seconds in (1, 5, 30)
            },
        }
    return {**result, "status": "unresolved", "exit_rejections": failed, "net_pnl": None}
