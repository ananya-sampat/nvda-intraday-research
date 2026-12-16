"""Independent arrival-state sensitivity and exact trade matching for continuation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ai_hft.backtest.execution import Execution


def arrival_ioc(
    events: pd.DataFrame, decisions: pd.DatetimeIndex, execution: Execution
) -> pd.DataFrame:
    """Cross only the valid Nasdaq quote observable on arrival, with no waiting."""
    observed = events[["ts_event", "ts_recv"]].max(axis=1).dt.as_unit("ns")
    book = events.loc[events["action"].isin(["A", "C", "M", "R"]) | ~events["quote_valid"]].copy()
    book["observed"] = observed.reindex(book.index)
    arrival = decisions.as_unit("ns") + pd.Timedelta(milliseconds=execution.latency_ms)
    quotes = pd.merge_asof(
        pd.DataFrame({"arrival": arrival}),
        book.sort_values("observed", kind="stable"),
        left_on="arrival",
        right_on="observed",
        direction="backward",
    )
    age = quotes["arrival"] - quotes["ts_event"]
    good = quotes["quote_valid"].eq(True) & age.le(pd.Timedelta(milliseconds=execution.max_age_ms))
    quotes.loc[~good, ["bid", "ask", "bid_size", "ask_size"]] = np.nan
    quotes["quote_observed"] = quotes["observed"]
    quotes["observed"] = quotes["arrival"].where(good)
    close = decisions[-1] + pd.Timedelta(seconds=1)
    outside = quotes["arrival"].ge(close)
    quotes.loc[outside, ["bid", "ask", "bid_size", "ask_size"]] = np.nan
    quotes.loc[outside, "observed"] = pd.NaT
    return quotes.set_axis(decisions)


def decompose(fast: pd.DataFrame, slow: pd.DataFrame) -> pd.DataFrame:
    """Match on the signal and split exact fast-minus-slow P&L without repricing."""
    keys = ["date", "decision_ns", "side"]
    timestamps = ["fill_ns", "exit_decision_ns", "exit_fill_ns"]
    fast = fast.astype({key: "Int64" for key in timestamps})
    slow = slow.astype({key: "Int64" for key in timestamps})
    pairs = fast.merge(
        slow,
        on=keys,
        how="outer",
        suffixes=("_fast", "_slow"),
        indicator="match",
        validate="one_to_one",
    )
    avg_qty = (pairs["shares_fast"] + pairs["shares_slow"]) / 2
    side = pairs["side"]
    pairs["entry_price_effect"] = side * avg_qty * (pairs["price_slow"] - pairs["price_fast"])
    pairs["exit_price_effect"] = (
        side * avg_qty * (pairs["exit_price_fast"] - pairs["exit_price_slow"])
    )
    pps_fast = pairs["net_pnl_fast"] / pairs["shares_fast"]
    pps_slow = pairs["net_pnl_slow"] / pairs["shares_slow"]
    fixed_qty_fee = avg_qty * (
        pairs["fees_slow"] / pairs["shares_slow"] - pairs["fees_fast"] / pairs["shares_fast"]
    )
    pairs["size_fee_effect"] = (pairs["shares_fast"] - pairs["shares_slow"]) * (
        pps_fast + pps_slow
    ) / 2 + fixed_qty_fee
    pairs["net_delta"] = pairs["net_pnl_fast"].fillna(0) - pairs["net_pnl_slow"].fillna(0)
    pairs["unmatched_effect"] = pairs["net_delta"].where(pairs["match"].ne("both"), 0)
    return pairs
