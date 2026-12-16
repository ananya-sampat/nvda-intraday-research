"""Single-equity XNAS live adapter. No broker, historical backfill, or strategy selection."""

from __future__ import annotations

import os
import queue
import struct
import threading
import time
from pathlib import Path

import databento as db
import pandas as pd

from .common import CONFIG, MS, NS, PRIMARY, SAFETY, file_hash
from .market import Market


class FeedError(RuntimeError):
    pass


class DatabentoAdapter:
    """Consume the SDK callback stream on a single writer, recording local clocks."""

    def __init__(self, engine):
        self.engine = engine
        self.product = engine.product
        self.instrument = None
        self.status_seen = False
        self.trading = None
        self.status_recv = 0
        self.acknowledgments = 0
        self.connected = True
        self.last_seq = None

    def inbound(self, record, received, processed):
        e = self.engine
        if processed >= e.day.end:
            return
        if isinstance(record, db.ErrorMsg):
            e.control(processed, "feed_integrity")
            raise FeedError("Provider returned an error")
        if isinstance(record, db.SystemMsg):
            if record.code == db.SystemCode.SLOW_READER_WARNING:
                e.control(processed, "gap")
            elif record.code == db.SystemCode.SUBSCRIPTION_ACK:
                self.acknowledgments += 1
            return
        if isinstance(record, db.SymbolMappingMsg):
            if record.stype_in_symbol != self.product.symbol or (
                self.instrument is not None and self.instrument != record.instrument_id
            ):
                e.control(processed, "feed_integrity")
                raise FeedError("Unrecognized live symbol mapping")
            self.instrument = record.instrument_id
            if processed > e.current:
                e.advance(processed - 1)
            e.log.record(
                "mapping",
                max(e.current, processed),
                {
                    "instrument": self.instrument,
                    "symbol": self.product.symbol,
                    "received": received,
                    "processed": processed,
                },
            )
            return
        if not isinstance(record, (db.MBP1Msg, db.StatusMsg)):
            raise FeedError("Unexpected live record type")
        if (
            record.instrument_id != self.instrument
            or record.publisher_id != db.Publisher.XNAS_ITCH_XNAS.to_int()
        ):
            e.control(processed, "feed_integrity")
            raise FeedError("Unmapped or unexpected publisher/instrument")
        if isinstance(record, db.StatusMsg):
            if record.ts_recv < self.status_recv or max(record.ts_recv, record.ts_event) > received:
                e.control(processed, "late_event")
                return
            self.status_recv = record.ts_recv
            self.status_seen = True
            # SDK returns optional booleans for tri-state fields.
            closed = record.action in (
                db.StatusAction.HALT,
                db.StatusAction.PAUSE,
                db.StatusAction.SUSPEND,
                db.StatusAction.CLOSE,
                db.StatusAction.NOT_AVAILABLE_FOR_TRADING,
            )
            active = record.is_trading is True or record.action == db.StatusAction.TRADING
            if closed or record.is_trading is False:
                self.trading = False
            elif active:
                self.trading = True
            pre = processed < e.day.start
            when = max(e.current, processed)
            if not pre:
                e.advance(when - 1 if when > e.current else when)
            e.log.record(
                "venue_status",
                when,
                {
                    "exchange": record.ts_event,
                    "capture": record.ts_recv,
                    "received": received,
                    "processed": processed,
                    "action": record.action.name,
                    "is_trading": record.is_trading,
                    "ssr": record.is_short_sell_restricted,
                },
            )
            if pre:
                if record.is_short_sell_restricted is not None:
                    e.short_restricted = bool(record.is_short_sell_restricted)
                return
            if self.trading is False and not e.halted:
                e.control(when, "halt")
            elif self.trading and (e.halted or not e.book.enabled):
                e.control(when, "resume")
            if (
                record.is_short_sell_restricted is not None
                and record.is_short_sell_restricted != e.short_restricted
            ):
                e.control(when, "ssr_on" if record.is_short_sell_restricted else "ssr_off")
            return
        if processed < e.day.start or record.ts_event < e.day.start:
            return
        if self.last_seq is not None and record.sequence < self.last_seq:
            e.control(processed, "late_event")
            return
        self.last_seq = record.sequence
        if self.trading is not True:
            # Stay fail-closed until the status stream positively establishes availability.
            if processed >= e.day.start + 5 * NS and not e.failures:
                e.control(processed, "feed_integrity")
            return
        if received - record.ts_recv > SAFETY["max_feed_gap_ms"] * MS:
            e.control(processed, "gap")
            return
        # Undefined DBN prices are int64 sentinels. A one-sided book cannot trade.
        if record.bid_px_00 == db.UNDEF_PRICE or record.ask_px_00 == db.UNDEF_PRICE:
            bid = ask = 0.0
        else:
            bid, ask = record.bid_px_00 / 1e9, record.ask_px_00 / 1e9
        m = Market(
            record.ts_event,
            record.ts_recv,
            received,
            processed,
            record.sequence,
            str(record.action),
            int(record.flags),
            str(record.side),
            record.price / 1e9,
            record.size,
            bid,
            ask,
            record.bid_sz_00,
            record.ask_sz_00,
            self.product,
        )
        e.market(m)

    def lost(self, now):
        if self.connected:
            self.engine.control(now, "disconnect")
        self.connected = False
        self.instrument = None
        self.trading = None
        self.status_seen = False
        self.last_seq = None

    def reconnected(self, now):
        self.lost(now)
        self.connected = True
        self.engine.control(now, "reconnect")


class Inbox:
    """The SDK callback never trades or waits on disk. Queue overflow is terminal evidence."""

    def __init__(self, capacity):
        self.records = queue.Queue(capacity)
        self.dropped = threading.Event()

    def callback(self, record):
        try:
            self.records.put_nowait((time.time_ns(), record))
        except queue.Full:
            self.dropped.set()

    def reconnect(self, *_):
        self.callback("reconnected")

    def error(self, *_):
        self.dropped.set()


def subscribe(client, inbox, output, day, product=PRIMARY):
    """Caller must gate this function before the first subscribe, which connects."""
    client.add_callback(inbox.callback, inbox.error)
    client.add_reconnect_callback(inbox.reconnect, inbox.error)
    client.add_stream(output, exception_callback=inbox.error)
    for schema in CONFIG["schemas"]:
        kwargs = {
            "dataset": product.dataset,
            "schema": schema,
            "symbols": [product.symbol],
            "stype_in": "raw_symbol",
        }
        if schema == "status":
            # Request today's prior status only. Never replay MBP into the live decision loop.
            kwargs["start"] = pd.Timestamp(day.day, tz="UTC")
        client.subscribe(**kwargs)
    client.start()


def pump(
    client, engine, inbox, clocks, kill_file, *, clock=time.time_ns, monotonic=time.monotonic_ns
):
    """Time advances even on a silent feed. UTC drift is checked against a monotonic clock."""
    adapter = DatabentoAdapter(engine)
    started = clock()
    mono = monotonic()
    last = started
    next_health = 0
    n = 0
    last_timer = 0
    while True:
        now = clock()
        if (
            now < last
            or abs((now - started) - (monotonic() - mono)) > SAFETY["max_clock_skew_ms"] * MS
        ):
            engine.control(max(engine.current, last), "clock_error")
            raise FeedError("Host clock changed")
        last = now
        if inbox.dropped.is_set():
            engine.control(now, "overflow")
            raise FeedError("Delivery dropped or callback failed")
        if now >= next_health:
            if kill_file.exists() and "operator_kill" not in engine.failures:
                engine.control(now, "operator_kill")
            if not client.is_connected():
                adapter.lost(now)
            if (
                not adapter.connected
                and not client.is_connected()
                and now - max(started, engine.last_receive) > 10 * NS
            ):
                raise FeedError("Unable to restore delivery")
            next_health = now + 50 * MS
        if now >= engine.day.end:
            break
        # Poll more frequently than the next risk/order tick. No quote-wait fill.
        wait = min(0.02, max(0.0, (engine.next_wake - now) / NS))
        try:
            received, record = inbox.records.get(timeout=wait)
        except queue.Empty:
            stamp = clock()
            if stamp >= engine.day.start and stamp >= engine.current:
                engine.advance(stamp)
            continue
        processed = clock()
        if processed < received or processed < last:
            raise FeedError("Invalid local delivery clock")
        if processed >= engine.day.end:
            break
        n += 1
        clocks.write(struct.pack(">QQQ", n, received, processed))
        if record == "reconnected":
            adapter.reconnected(processed)
        else:
            adapter.inbound(record, received, processed)
        if processed >= last_timer + NS:
            clocks.flush()
            last_timer = processed
    if not adapter.status_seen or adapter.instrument is None or not adapter.connected:
        engine.control(engine.day.end - 1, "feed_integrity")
    if inbox.dropped.is_set():
        engine.control(engine.day.end - 1, "overflow")
    return n


def run_authorized(engine, folder: Path, kill_file: Path, *, authorized=False):
    if engine.product != PRIMARY:
        raise PermissionError("Only the approved primary instrument may connect")
    if not authorized or not engine.live or not engine.log.witness:
        raise PermissionError(
            "Live data require approval, a verified enrollment and an independent witness"
        )
    if kill_file.exists() or time.time_ns() >= engine.day.start:
        raise PermissionError("Kill switch or missed start. Do not replay a partial day as live.")
    if not os.environ.get("DATABENTO_API_KEY"):
        raise PermissionError("Supply the API key via a private secret provider")
    inbox = Inbox(SAFETY["queue_capacity"])
    data = folder / "stream.dbn"
    timing = folder / "callback-clocks.bin"
    with data.open("xb") as output, timing.open("xb") as clocks:
        client = db.Live(
            heartbeat_interval_s=5,
            reconnect_policy="reconnect",
            slow_reader_behavior="warn",
            ts_out=True,
        )
        try:
            subscribe(client, inbox, output, engine.day, engine.product)
            if time.time_ns() >= engine.day.start:
                raise FeedError("Subscription not ready before the open")
            count = pump(client, engine, inbox, clocks, kill_file)
        finally:
            client.terminate()
        if count <= 0 or inbox.dropped.is_set():
            raise FeedError("Empty or incomplete stream")
        for f in (output, clocks):
            if not f.closed:
                f.flush()
                os.fsync(f.fileno())
    if timing.stat().st_size != count * 24 or not data.stat().st_size:
        raise FeedError("Incomplete capture")
    engine.advance(engine.day.end - 1)
    engine.log.record(
        "capture",
        engine.day.end - 1,
        {"raw_sha256": file_hash(data), "clock_sha256": file_hash(timing), "callbacks": count},
    )
    return engine.finish()
