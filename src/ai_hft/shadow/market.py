"""A single observed event contract shared by Databento live and Parquet replay."""

from __future__ import annotations

import math
from typing import NamedTuple

import pyarrow.parquet as pq

from .common import MS, PRIMARY, SAFETY, Instrument, Session, event_file


class Market(NamedTuple):
    exchange: int
    capture: int
    received: int
    processed: int
    sequence: int
    action: str
    flags: int
    side: str
    price: float
    size: int
    bid: float
    ask: float
    bid_size: int
    ask_size: int
    product: Instrument = PRIMARY


class Book:
    def __init__(self, product=PRIMARY):
        self.product = product
        self.bid = self.ask = self.mid = math.nan
        self.bid_size = self.ask_size = self.volume = 0
        self.time = self.exchange = self.capture = self.received = 0
        self.valid = False
        self.enabled = True
        self.removed = {}

    def update(self, m: Market):
        if m.product is not self.product and m.product != self.product:
            raise ValueError("Cross-instrument liquidity")
        if m.action == "T" and m.size > 0 and not m.flags & 40:
            self.volume += m.size
        good = (
            m.bid > 0
            and m.ask < (2**63 - 1) / 1e9
            and m.ask > m.bid
            and math.isfinite(m.ask)
            and m.bid_size > 0
            and m.ask_size > 0
            and not m.flags & 44
            and m.action != "R"
        )
        if m.action not in ("A", "C", "M", "R") and good:
            return False
        changed = (
            self.ask != m.ask
            or self.bid != m.bid
            or self.ask_size != m.ask_size
            or self.bid_size != m.bid_size
            or good != self.valid
        )
        if good and self.valid:
            if self.ask == m.ask and self.ask_size > m.ask_size:
                k = (1, m.ask)
                self.removed[k] = self.removed.get(k, 0) + self.ask_size - m.ask_size
            if self.bid == m.bid and self.bid_size > m.bid_size:
                k = (-1, m.bid)
                self.removed[k] = self.removed.get(k, 0) + self.bid_size - m.bid_size
        self.valid = good
        self.time = m.processed
        self.exchange = m.exchange
        self.capture = m.capture
        self.received = m.received
        self.ask = m.ask
        self.bid = m.bid
        self.ask_size = m.ask_size
        self.bid_size = m.bid_size
        self.mid = (m.bid + m.ask) / 2 if good else math.nan
        return changed

    def fresh(self, t):
        return (
            self.enabled
            and self.valid
            and self.time <= t
            and 0 <= t - self.exchange <= SAFETY["max_quote_age_ms"] * MS
        )

    def touch(self, side):
        return (self.ask, self.ask_size) if side > 0 else (self.bid, self.bid_size)

    def clocks(self):
        return {
            "quote_exchange_ns": self.exchange,
            "quote_capture_ns": self.capture,
            "quote_received_ns": self.received,
            "quote_processed_ns": self.time,
        }


def replay_events(day: Session, feed_delay_ms=0, batch_size=32768):
    """Stream only previously examined normalized MBP-1 events, in recorded arrival order."""
    if feed_delay_ms < 0:
        raise ValueError("Negative latency")
    yield from parquet_events(
        pq.ParquetFile(event_file(day.day)), PRIMARY, feed_delay_ms, batch_size
    )


def parquet_events(reader, product, feed_delay_ms=0, batch_size=32768):
    """Decode a single-instrument normalized stream without symbol-specific logic."""
    if feed_delay_ms < 0:
        raise ValueError("Negative latency")
    cols = [
        "ts_event",
        "ts_recv",
        "available",
        "sequence",
        "action",
        "flags",
        "side",
        "trade_price",
        "size",
        "bid",
        "ask",
        "bid_size",
        "ask_size",
        "symbol",
        "instrument_id",
    ]
    instrument = None
    for batch in reader.iter_batches(batch_size=batch_size, columns=cols):
        if batch.column("symbol").unique().to_pylist() != [product.symbol]:
            raise ValueError("Wrong symbol")
        ids = batch.column("instrument_id").unique().to_pylist()
        if len(ids) != 1 or instrument is not None and ids[0] != instrument:
            raise ValueError("Unexpected instrument mapping")
        instrument = ids[0]
        ex, recv, stamp = [batch.column(k).cast("int64").to_numpy() for k in cols[:3]]
        if (stamp < recv).any() or (stamp < ex).any():
            raise ValueError("Input predates capture or exchange")
        at = stamp + feed_delay_ms * MS
        fields = [x.tolist() for x in (ex, recv, at, at)]
        fields.extend(batch.column(k).to_numpy(zero_copy_only=False).tolist() for k in cols[3:-2])
        for values in zip(*fields, strict=True):
            yield Market(*values, product)
