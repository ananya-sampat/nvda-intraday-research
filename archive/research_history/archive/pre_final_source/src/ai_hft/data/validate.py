"""Normalize event time and validate Nasdaq top-of-book observations."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ai_hft.data.databento_loader import SYMBOLS

FIELDS = {
    "bid_px_00": "bid",
    "ask_px_00": "ask",
    "bid_sz_00": "bid_size",
    "ask_sz_00": "ask_size",
    "price": "trade_price",
}
IDENTITY = [
    "publisher_id",
    "instrument_id",
    "ts_event",
    "ts_recv",
    "sequence",
    "action",
    "side",
    "depth",
    "flags",
    "trade_price",
    "size",
    "bid",
    "ask",
    "bid_size",
    "ask_size",
]


def normalize(raw: pd.DataFrame, clock: str, processing_ms: int) -> pd.DataFrame:
    """Restrict to mapped symbols and compute the earliest observable timestamp."""
    if clock not in {"receive", "exchange"} or processing_ms < 0:
        raise ValueError("Use clock=receive or exchange and a nonnegative processing delay.")
    events = raw.reset_index() if raw.index.name in {"ts_event", "ts_recv"} else raw
    if "symbol" not in events:
        raise ValueError("Missing Databento symbol mapping. Download raw-symbol DBN batches.")
    events = events.loc[events["symbol"].isin(SYMBOLS)].rename(columns=FIELDS).copy()
    for column in ("ts_event", "ts_recv"):
        if column not in events:
            events[column] = pd.NaT
        events[column] = pd.to_datetime(events[column], utc=True).dt.as_unit("ns")
    events = events.dropna(subset=["ts_event"])
    observed = events["ts_event"].copy()
    if clock == "receive":
        if events["ts_recv"].isna().any():
            raise ValueError("Missing receive timestamps. Review the batch or set clock=exchange.")
        observed = observed.where(observed >= events["ts_recv"], events["ts_recv"])
    events["available"] = observed + pd.Timedelta(milliseconds=processing_ms)
    return events[["symbol", "available", *IDENTITY]]


def clean_session(events: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Sort merged batches, remove duplicate records and mark invalid quote states."""
    duplicates = events.duplicated(IDENTITY)
    clean = (
        events.loc[~duplicates]
        .sort_values(["available", "ts_recv", "ts_event", "sequence"], kind="stable")
        .reset_index(drop=True)
    )
    prices = clean[["bid", "ask"]]
    clean["quote_valid"] = (
        np.isfinite(prices).all(axis=1)
        & prices.gt(0).all(axis=1)
        & clean["ask"].gt(clean["bid"])
        & clean["bid_size"].gt(0)
        & clean["ask_size"].gt(0)
        & (clean["flags"].astype("int64") & (4 | 8 | 32)).eq(0)
        & clean["action"].ne("R")
    )
    stats = {
        "source_rows": len(events),
        "duplicates": int(duplicates.sum()),
        "invalid_quotes": int((~clean["quote_valid"]).sum()),
        "instrument_ids": int(clean["instrument_id"].nunique()),
    }
    return clean, stats
