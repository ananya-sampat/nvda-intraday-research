"""Build one-second observations using backward quote alignment and event buckets."""

from __future__ import annotations

import pandas as pd

from ai_hft.features.order_flow import quote_flow

BOOK = ["bid", "ask", "bid_size", "ask_size"]
FLOWS = ["trade_count", "volume", "buy_volume", "sell_volume", "unknown_volume", "ofi"]


def one_second(
    events: pd.DataFrame, opened: pd.Timestamp, closed: pd.Timestamp, max_age_ms: int
) -> pd.DataFrame:
    """Sample on [open + 1s, close), with flows over (t-1s, t] and the opening instant included."""
    grid = pd.date_range(opened + pd.Timedelta(seconds=1), closed, freq="s", inclusive="left")
    grid = grid.as_unit("ns").rename("decision_ts")
    max_age = pd.Timedelta(milliseconds=max_age_ms)
    events = events.loc[
        events["available"].ge(opened)
        & events["available"].lt(closed)
        & events["ts_event"].ge(opened)
        & events["ts_event"].lt(closed)
    ]
    # Trade-only messages do not refresh the age of the displayed book.
    book = events.loc[events["action"].isin(["A", "C", "M", "R"]) | ~events["quote_valid"]].copy()
    book["ofi"] = quote_flow(book, max_age)
    observations = pd.merge_asof(
        pd.DataFrame(index=grid).reset_index(),
        book[["available", "ts_event", "ts_recv", "quote_valid", *BOOK]],
        left_on="decision_ts",
        right_on="available",
    ).set_index("decision_ts")
    observations = observations.rename(
        columns={
            "available": "quote_available",
            "ts_event": "quote_ts_event",
            "ts_recv": "quote_ts_recv",
        }
    )
    age = observations.index.to_series() - observations["quote_ts_event"]
    observations["quote_age_ms"] = age.dt.total_seconds() * 1000
    observations["quote_valid"] = observations["quote_valid"].eq(True) & age.le(max_age)
    observations.loc[~observations["quote_valid"], BOOK] = float("nan")

    trade = events.loc[
        events["action"].eq("T")
        & events["size"].gt(0)
        & (events["flags"].astype("int64") & (8 | 32)).eq(0)
    ]
    totals = pd.DataFrame(
        {
            "trade_count": 1,
            "volume": trade["size"].astype("int64"),
            "buy_volume": trade["size"].where(trade["side"].eq("B"), 0),
            "sell_volume": trade["size"].where(trade["side"].eq("A"), 0),
            "unknown_volume": trade["size"].where(~trade["side"].isin(["B", "A"]), 0),
        }
    )
    first_decision = opened + pd.Timedelta(seconds=1)
    trade_bucket = trade["available"].dt.ceil("s").clip(lower=first_decision)
    volumes = totals.groupby(trade_bucket).sum()
    observations = observations.join(volumes.reindex(grid, fill_value=0))
    quote_bucket = book["available"].dt.ceil("s").clip(lower=first_decision)
    ofi = book["ofi"].groupby(quote_bucket).sum(min_count=1)
    observations["ofi"] = ofi.reindex(grid, fill_value=0).where(observations["quote_valid"])
    observations["signed_volume"] = observations["buy_volume"] - observations["sell_volume"]
    return observations
