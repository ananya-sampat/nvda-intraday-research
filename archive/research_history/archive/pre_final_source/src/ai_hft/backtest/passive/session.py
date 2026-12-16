"""Single-pass Nasdaq book audit and capture of short queue replay windows."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

import pandas as pd

from ai_hft.backtest.passive.queue import PRICE_SCALE, SNAPSHOT, Batch, Book, UnreliableBook


@dataclass
class Window:
    arrival: int
    end: int
    book: Book | None = None
    batches: list[Batch] = field(default_factory=list)


def scan(
    events: Iterable[Batch], frame: pd.DataFrame, windows: list[Window], *, audit_stride: int = 1
) -> dict:
    """Rebuild the entire book, reconcile decision quotes and capture pre-arrival state."""
    book = Book()
    sample = frame.iloc[::audit_stride]
    clock = sample.index.as_unit("ns").asi8
    bid, ask = sample["crwv_bid"].to_numpy(), sample["crwv_ask"].to_numpy()
    bid_size, ask_size = sample["crwv_bid_size"].to_numpy(), sample["crwv_ask_size"].to_numpy()
    valid = sample["crwv_quote_valid"].to_numpy()
    counts = Counter()
    order = sorted(windows, key=lambda w: w.arrival)
    cursor = 0
    active: list[Window] = []
    previous_sequence = previous_receive = previous_event = 0
    first_batch = last_batch = None
    initial_snapshot = False
    i = 0
    regular_start = int(frame.index[0].value) - PRICE_SCALE
    regular_end = int(frame.index[-1].value) + PRICE_SCALE
    for batch in events:
        now = batch.available_ns
        if first_batch is None:
            first_batch = now
            initial_snapshot = bool(
                batch.events[0].flags & SNAPSHOT and batch.events[0].action == "R"
            )
            if batch.events[0].action != "R":
                raise UnreliableBook("Missing initial clear or clear-and-snapshot state.")
        if last_batch is not None and now < last_batch:
            raise UnreliableBook("Normalized availability timestamps regressed.")
        last_batch = now
        while i < len(clock) and clock[i] < now:
            if valid[i]:
                counts["quotes_compared"] += 1
                top = book.bbo()
                if top is not None and (
                    top[0] == round(bid[i] * PRICE_SCALE) and top[1] == round(ask[i] * PRICE_SCALE)
                ):
                    counts["prices_agree"] += 1
                    if (
                        book.depth["B"][top[0]] == bid_size[i]
                        and book.depth["A"][top[1]] == ask_size[i]
                    ):
                        counts["prices_and_depth_agree"] += 1
            i += 1
        while cursor < len(order) and order[cursor].arrival < now:
            window = order[cursor]
            window.book = book.copy()
            active.append(window)
            cursor += 1
        if active:
            for window in active:
                window.batches.append(batch)
            active = [window for window in active if now <= window.end]
        fills = {}
        for event in batch.events:
            counts[event.action] += 1
            if not event.flags & SNAPSHOT:
                sequence = event.sequence or 0
                receive = event.receive_ns or 0
                timestamp = event.event_ns or 0
                if regular_start <= now < regular_end:
                    counts["regular_rows"] += 1
                    counts["sequence_regressions"] += int(sequence < previous_sequence)
                    counts["event_time_regressions"] += int(timestamp < previous_event)
                    counts["receive_time_regressions"] += int(receive < previous_receive)
                    counts["gap_flags"] += int(bool(event.flags & 4))
                    counts["bad_receive_flags"] += int(bool(event.flags & 8))
                    counts["regular_resets"] += int(event.action == "R")
                previous_sequence, previous_event, previous_receive = sequence, timestamp, receive
            else:
                counts["snapshot_rows"] += 1
            old = book.orders.get(event.order_id) if event.action in {"C", "F"} else None
            if event.action == "F":
                if old is None or not 0 < event.size <= old[2]:
                    raise UnreliableBook("Execution without matching displayed quantity.")
                counts["partial_executions"] += int(event.size < old[2])
                fills[(event.order_id, event.sequence)] = event.size
            if event.action == "C":
                counts["partial_cancels"] += int(old is not None and event.size < old[2])
                expected = fills.pop((event.order_id, event.sequence), None)
                if expected is not None:
                    counts["paired_execution_cancels"] += 1
                    if expected != event.size:
                        raise UnreliableBook("Execution/cancel quantity mismatch.")
            book.apply(event)
        if fills:
            raise UnreliableBook("Execution lacks same-sequence display reduction.")
    if (
        first_batch is None
        or last_batch is None
        or first_batch >= regular_start
        or last_batch < regular_end
    ):
        raise UnreliableBook("Input does not cover the complete regular session.")
    if cursor != len(order) or active:
        raise UnreliableBook("Input ended before a replay window resolved.")
    return {
        **counts,
        "first_available_ns": first_batch,
        "last_available_ns": last_batch,
        "initial_snapshot": initial_snapshot,
        "ending_orders": len(book.orders),
    }
