"""Stream raw-symbol XNAS.ITCH MBO in original normalized message order."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pandas as pd

from ai_hft.backtest.passive.queue import Batch, Event, UnreliableBook
from ai_hft.data.databento_loader import open_store

LAST = 128
UNDEF_TIMESTAMP = 2**64 - 1


def batches(path: Path, *, chunk_rows: int = 150_000) -> Iterator[Batch]:
    """Keep F_LAST groups intact across SDK chunks and retain integer prices and IDs."""
    store = open_store(path)
    if store.dataset != "XNAS.ITCH" or str(store.schema) != "mbo":
        raise ValueError("Queue replay requires XNAS.ITCH mbo DBN.")
    if str(store.stype_in) != "raw_symbol" or list(store.symbols) != ["CRWV"]:
        raise ValueError("Use a raw-symbol CRWV-only MBO batch.")
    fields = [
        "ts_recv",
        "ts_event",
        "publisher_id",
        "instrument_id",
        "channel_id",
        "sequence",
        "action",
        "side",
        "price",
        "size",
        "order_id",
        "flags",
    ]
    identity = None
    snapshot = False
    group = []
    stamps = []
    for frame in store.to_df(
        count=chunk_rows, map_symbols=False, pretty_ts=False, price_type="fixed"
    ):
        frame = frame.reset_index() if frame.index.name == "ts_recv" else frame
        for recv, event, pub, inst, chan, seq, action, side, px, sz, oid, flags in frame[
            fields
        ].itertuples(index=False, name=None):
            candidate = (pub, inst, chan)
            if identity is None:
                identity = candidate
            if candidate != identity:
                raise UnreliableBook("Multiple publisher, instrument or channel identities.")
            if group and snapshot and not flags & 32:
                yield Batch(max(stamps), tuple(group))
                group.clear()
                stamps.clear()
            snapshot = bool(flags & 32)
            clock = [
                int(value)
                for value in (recv, event)
                if pd.notna(value) and 0 < value < UNDEF_TIMESTAMP
            ]
            if not clock:
                raise UnreliableBook("No observable timestamp.")
            stamps.append(max(clock))
            group.append(
                Event(
                    action,
                    side,
                    int(px),
                    int(sz),
                    int(oid),
                    int(flags),
                    int(seq),
                    int(event),
                    int(recv),
                )
            )
            if flags & LAST:
                yield Batch(max(stamps), tuple(group))
                group.clear()
                stamps.clear()
    if group:
        raise UnreliableBook("Truncated normalized message.")
