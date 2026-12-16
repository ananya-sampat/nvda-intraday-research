"""Top-of-book order-flow imbalance and observed aggressor volume."""

from __future__ import annotations

import numpy as np
import pandas as pd


def quote_flow(book: pd.DataFrame, max_age: pd.Timedelta) -> pd.Series:
    """Compute signed OFI in shares between consecutive valid book states."""
    bid, ask = book["bid"], book["ask"]
    bid_size, ask_size = book["bid_size"].astype(float), book["ask_size"].astype(float)
    previous_bid, previous_ask = bid.shift(), ask.shift()
    flow = (
        np.where(bid >= previous_bid, bid_size, 0)
        - np.where(bid <= previous_bid, bid_size.shift(), 0)
        - np.where(ask <= previous_ask, ask_size, 0)
        + np.where(ask >= previous_ask, ask_size.shift(), 0)
    )
    comparable = (
        book["quote_valid"]
        & book["quote_valid"].shift(fill_value=False)
        & book["available"].diff().le(max_age)
    )
    return pd.Series(flow, index=book.index).where(comparable)
