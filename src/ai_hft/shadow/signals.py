"""Incremental one-second states, completed minute endpoints and sequential exercise."""

from __future__ import annotations

import hashlib
import math
import struct

import numpy as np
import pandas as pd

from ai_hft.institutional.data import risk_quantity
from ai_hft.optimal_stopping import _rv_bps

from .common import NS, ORIGINAL, native


class Observations:
    def __init__(self, session):
        self.session = session
        n = (session.end - session.start) // NS - 1
        self.buffer = np.full((n, 6), np.nan)
        self.count = self.volume = 0
        self.prefix = hashlib.sha256()
        self.low = self.high = None
        self.breakout = 0
        self.signal = None
        self.status = "opening"
        self.marks = []

    def observe(self, t, book):
        if t != self.session.start + (self.count + 1) * NS:
            raise ValueError("Missing or out-of-order bar")
        valid = book.fresh(t)
        mid = book.mid if valid else math.nan
        age = (t - book.exchange) / 1e6 if book.time else math.nan
        spread = 10000 * (book.ask - book.bid) / mid if valid else math.nan
        imb = (
            (book.bid_size - book.ask_size) / (book.bid_size + book.ask_size) if valid else math.nan
        )
        vol = book.volume - self.volume
        self.volume = book.volume
        self.buffer[self.count] = (mid, valid, age, spread, imb, vol)
        self.count += 1
        self.prefix.update(struct.pack(">q6d", t, mid, valid, age, spread, imb, vol))
        if self.count % 60 == 0:
            self.marks.append(mid)
        return mid

    def minute(self, t):
        """Return a new decision only at a completed minute. Each opportunity is consumed once."""
        n = len(self.marks)
        if not n or self.count != n * 60 or self.status in ("abandoned", "accepted"):
            return None
        mid = self.marks[-1]
        if n == 15:
            if not np.isfinite(self.marks).all():
                self.status = "abandoned"
                return "missing_range"
            self.low = min(self.marks)
            self.high = max(self.marks)
            if 1e4 * math.log(self.high / self.low) < 10:
                self.status = "abandoned"
                return "narrow_range"
            self.status = "armed"
            return "range"
        if self.status == "armed":
            if n <= 120 and (mid > self.high or mid < self.low):
                self.breakout = 1 if mid > self.high else -1
                self.status = "confirming"
                return "breakout"
            if n >= 120:
                self.status = "abandoned"
                return "no_breakout"
        elif self.status == "confirming":
            boundary = self.high if self.breakout > 0 else self.low
            if not math.isfinite(mid) or self.breakout * (mid - boundary) <= 0:
                self.status = "abandoned"
                return "acceptance_failed"
            returns = np.diff(np.log(self.marks[-31:]))
            sigma = (
                float(np.sqrt(np.nanmean(returns**2)))
                if np.isfinite(returns).sum() >= 10
                else math.nan
            )
            risk = risk_quantity(mid, sigma, 1000, ORIGINAL)
            self.signal = {
                "signal_ns": t,
                "direction": self.breakout,
                "boundary": boundary,
                "width": self.high - self.low,
                "risk_qty": int(risk),
                "volume": self.volume,
                "mid": mid,
                "sigma": native(sigma),
            }
            self.status = "accepted"
            return "confirmed"
        return None

    def state(self, t):
        signal = self.signal
        delta = t - signal["signal_ns"]
        if (
            not 0 <= delta <= 600 * NS
            or delta % (60 * NS)
            or t != self.session.start + self.count * NS
        ):
            raise ValueError("Outside decision clock")
        step = delta // (60 * NS)
        mid = self.buffer[: self.count, 0]
        current, prior = mid[-1], mid[-61]
        side = signal["direction"]
        if not np.isfinite(current):
            return np.full(6, np.nan)
        return np.asarray(
            [
                float(step),
                side * (current - signal["boundary"]) / current * 1e4,
                side * (current / prior - 1) * 1e4,
                _rv_bps(mid, self.count - 1),
                *self.buffer[self.count - 1, 3:5],
            ],
            dtype=float,
        )

    def frame(self):
        """Only populated rows are materialized, and only at the post-session boundary."""
        index = pd.date_range(
            pd.Timestamp(self.session.start + NS, unit="ns", tz="UTC"), periods=self.count, freq="s"
        )
        names = [
            "mid",
            "quote_valid",
            "quote_age_ms",
            "spread_bps",
            "imbalance",
            "volume",
        ]
        df = pd.DataFrame(self.buffer[: self.count], columns=names, index=index)
        df["quote_valid"] = df.quote_valid.astype(bool)
        return df
