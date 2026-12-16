"""Map order arrivals to the first subsequent Nasdaq quote observation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Execution:
    latency_ms: int = 100
    max_wait_ms: int = 500
    max_age_ms: int = 2000
    depth_fraction: float = 0.25
    fee_per_share: float = 0.005
    slippage_bps: float = 1.0
    short_allowed: bool = True
    minimum_order_fee: float = 0.0
    short_borrow_annual: float = 0.0

    def __post_init__(self) -> None:
        if min(self.latency_ms, self.max_wait_ms, self.max_age_ms) < 0:
            raise ValueError("Execution times must be nonnegative.")
        if not 0 < self.depth_fraction <= 1 or min(self.fee_per_share, self.slippage_bps, self.minimum_order_fee, self.short_borrow_annual) < 0:
            raise ValueError("Invalid execution costs or displayed-depth participation.")


def ns(values: pd.DatetimeIndex | pd.Series) -> np.ndarray:
    """Convert UTC timestamps to integer nanoseconds regardless of pandas storage unit."""
    return pd.DatetimeIndex(values).as_unit("ns").asi8


def quote_grid(
    events: pd.DataFrame, decisions: pd.DatetimeIndex, close: pd.Timestamp, execution: Execution
) -> pd.DataFrame:
    """Sample the first book observation at or after arrival, including invalidations."""
    # Exchange capture time is used for the order simulator's venue observation clock.
    # Keep feature-processing latency separate from order latency.
    observed = events["ts_event"].where(
        events["ts_recv"].isna() | events["ts_event"].ge(events["ts_recv"]), events["ts_recv"]
    )
    observed = observed.dt.as_unit("ns")
    in_session = (
        (events["action"].isin(["A", "C", "M", "R"]) | ~events["quote_valid"])
        & events["ts_event"].ge(decisions[0] - pd.Timedelta(seconds=1))
        & observed.lt(close)
    )
    book = events.loc[in_session].assign(observed=observed.loc[in_session])
    if not book["observed"].is_monotonic_increasing:
        book = book.sort_values("observed", kind="stable")
    arrival = decisions.as_unit("ns") + pd.Timedelta(milliseconds=execution.latency_ms)
    quotes = pd.merge_asof(
        pd.DataFrame({"arrival": arrival}),
        book[["observed", "ts_event", "quote_valid", "bid", "ask", "bid_size", "ask_size"]],
        left_on="arrival",
        right_on="observed",
        direction="forward",
        tolerance=pd.Timedelta(milliseconds=execution.max_wait_ms),
    )
    eligible = quotes["quote_valid"].eq(True) & (quotes["observed"] - quotes["ts_event"]).le(
        pd.Timedelta(milliseconds=execution.max_age_ms)
    )
    quotes.loc[~eligible, ["bid", "ask", "bid_size", "ask_size"]] = np.nan
    return quotes.set_axis(decisions)
