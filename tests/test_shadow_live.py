"""Real SDK record types and a disconnected transport fixture. No vendor calls."""

from __future__ import annotations

import inspect
import io

import databento as db
import pytest
from test_shadow_engine import DAY, LAG, Trace, drive, event, model

from ai_hft.shadow import protocol
from ai_hft.shadow.common import MS, NS, Session
from ai_hft.shadow.engine import Engine
from ai_hft.shadow.live import DatabentoAdapter, FeedError, Inbox, pump, run_authorized, subscribe
from ai_hft.shadow.sdk_rehearsal import locate

OPEN = DAY.start


def mapping(t, symbol="NVDA"):
    return db.SymbolMappingMsg(
        2, 887, t, db.SType.RAW_SYMBOL, symbol, db.SType.INSTRUMENT_ID, "887", 0, 2**64 - 1
    )


def status(
    t, action=db.StatusAction.TRADING, active=db.TriState.YES, short=db.TriState.NOT_AVAILABLE
):
    return db.StatusMsg(
        2, 887, t, t + 2, action=action, is_trading=active, is_short_sell_restricted=short
    )


def quote(t, seq=100, id_=887, ask=100010000000, flags=0):
    return db.MBP1Msg(
        2,
        id_,
        t,
        100000000000,
        50,
        db.Action.ADD,
        db.Side.BID,
        0,
        t + 5,
        sequence=seq,
        flags=flags,
        levels=db.BidAskPair(99990000000, ask, 100, 100),
    )


def before_open(*, trading=True):
    e = Engine(DAY, model(), LAG, Trace())
    adapter = DatabentoAdapter(e)
    t = OPEN - NS
    adapter.inbound(mapping(t), t + 1, t + 10)
    if trading:
        adapter.inbound(status(t + 100), t + 105, t + 106)
    return e, adapter


def test_databento_clocks_symbol_and_undefined_price():
    e, a = before_open()
    t = OPEN + MS
    a.inbound(quote(t), t + 20, t + 50)
    assert e.book.mid == 100.0 and e.book.fresh(t + 51)
    assert (e.book.exchange, e.book.capture, e.book.received, e.book.time) == (
        t,
        t + 5,
        t + 20,
        t + 50,
    )
    a.inbound(quote(t), t + 21, t + 60)
    assert e.duplicate == 1 and e.seen == 1
    a.inbound(quote(t + 100, 105, ask=db.UNDEF_PRICE), t + 120, t + 130)
    assert not e.book.fresh(t + 131)
    a.inbound(quote(t + 200, 107), t + 220, t + 230)
    # Filtered Nasdaq sequence jumps do not establish packet loss.
    assert e.seen == 3 and not e.failures
    a.inbound(quote(t + 300, 106), t + 320, t + 330)
    assert "late_event" in e.failures and not e.book.enabled


def test_venue_halt_resume_and_reconnect_require_new_quotes():
    e, a = before_open()
    t = OPEN + NS
    a.inbound(quote(t), t + 6, t + 8)
    a.inbound(status(t + 10, db.StatusAction.HALT, db.TriState.NO), t + 15, t + 18)
    assert e.halted and not e.book.fresh(t + 20)
    a.inbound(quote(t + 30, 101), t + 37, t + 39)
    assert e.seen == 1
    a.inbound(status(t + 50), t + 56, t + 58)
    assert not e.halted and not e.book.valid
    a.inbound(quote(t + 70, 103), t + 77, t + 80)
    assert e.book.fresh(t + 81) and not e._allowed(1)
    a.lost(t + 90)
    assert not e.connected and not e.book.enabled
    a.reconnected(t + 100)
    assert e.connected and not e.book.valid and a.instrument is None
    a.inbound(mapping(t + 110), t + 114, t + 119)
    a.inbound(status(t + 120), t + 125, t + 128)
    a.inbound(quote(t + 140, 222), t + 146, t + 155)
    assert e.book.fresh(t + 155) and "disconnect" in e.failures and not e._allowed(-1)


def test_short_restriction_is_directional():
    e, a = before_open()
    t = OPEN + NS
    a.inbound(status(t, db.StatusAction.SSR_CHANGE, short=db.TriState.YES), t + 6, t + 15)
    assert e.short_restricted and e._allowed(1) and not e._allowed(-1)
    a.inbound(status(t + 80, db.StatusAction.SSR_CHANGE, short=db.TriState.NO), t + 87, t + 95)
    assert e._allowed(-1)


def test_missing_authorization_rejects_before_any_sdk_connection(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        raise AssertionError("No connection should be constructed")

    monkeypatch.setattr(db, "Live", forbidden)
    e, _ = before_open()
    monkeypatch.setattr(protocol, "ENROLLMENT", tmp_path / "absent.json")
    monkeypatch.setattr(protocol, "STOP", tmp_path / "unused")
    with pytest.raises(PermissionError):
        protocol.live("2026-12-15", authorized=False)
    with pytest.raises(PermissionError, match="not enrolled"):
        protocol.live("2026-12-15", authorized=True)
    with pytest.raises(PermissionError):
        protocol.register("fake", "fake")
    with pytest.raises(PermissionError):
        run_authorized(e, tmp_path, tmp_path / "unused")
    with pytest.raises(ValueError):
        locate("2026-12-15")


def test_missing_status_slow_reader_errors_and_wrong_instrument():
    t = OPEN + 6 * NS
    e, a = before_open(trading=False)
    a.inbound(quote(t), t + 6, t + 10)
    assert "feed_integrity" in e.failures and e.seen == 0
    e, a = before_open()
    a.inbound(db.SystemMsg(t, "slow", db.SystemCode.SLOW_READER_WARNING), t + 7, t + 10)
    assert "gap" in e.failures
    with pytest.raises(FeedError):
        a.inbound(db.ErrorMsg(t + 30, "provider error"), t + 50, t + 55)
    e, a = before_open()
    with pytest.raises(FeedError, match="publisher"):
        a.inbound(quote(t, id_=3), t + 7, t + 10)
    e, a = before_open()
    with pytest.raises(FeedError, match="symbol"):
        a.inbound(mapping(t, "OTHER"), t + 7, t + 11)
    assert not e.book.valid
    e, a = before_open()
    a.inbound(quote(t), t + 6 * NS, t + 6 * NS + 4)
    assert not e.book.valid and "gap" in e.failures


def test_queue_overflow_and_clock_jumps_are_terminal(tmp_path):
    transport = Inbox(1)
    transport.callback(mapping(OPEN))
    transport.callback(status(OPEN))
    e, _ = before_open()
    with pytest.raises(FeedError, match="dropped"):
        pump(
            object(),
            e,
            transport,
            io.BytesIO(),
            tmp_path / "kill",
            clock=lambda: OPEN,
            monotonic=lambda: 0,
        )
    assert "overflow" in e.failures
    e, _ = before_open()
    jumps = iter([OPEN + NS, OPEN])
    with pytest.raises(FeedError, match="clock"):
        pump(
            object(),
            e,
            Inbox(1),
            io.BytesIO(),
            tmp_path / "kill",
            clock=lambda: next(jumps),
            monotonic=lambda: 0,
        )


class OfflineClient:
    def __init__(self):
        self.calls = []
        self.started = False

    def add_callback(self, *args):
        inspect.signature(db.Live.add_callback).bind(self, *args)

    def add_reconnect_callback(self, *args):
        inspect.signature(db.Live.add_reconnect_callback).bind(self, *args)

    def add_stream(self, *args, **kwargs):
        inspect.signature(db.Live.add_stream).bind(self, *args, **kwargs)

    def subscribe(self, **kwargs):
        inspect.signature(db.Live.subscribe).bind(self, **kwargs)
        self.calls.append(kwargs)

    def start(self):
        self.started = True

    def is_connected(self):
        return True


def test_subscription_shape_does_not_backfill_market_events():
    client = OfflineClient()
    subscribe(client, Inbox(100), io.BytesIO(), DAY)
    assert client.started
    assert [kwargs["schema"] for kwargs in client.calls] == ["mbp-1", "status"]
    assert "start" not in client.calls[0] and "start" in client.calls[1]
    assert all(c["dataset"] == "XNAS.ITCH" and c["symbols"] == ["NVDA"] for c in client.calls)


def test_pump_with_real_sdk_messages_and_injected_clock(tmp_path):
    end = OPEN + 8 * NS
    e = Engine(Session(DAY.day, OPEN, end), model(), LAG, Trace())
    q = Inbox(100)
    values = [OPEN - 2 * NS]
    records = [(OPEN - NS, mapping(OPEN - NS)), (OPEN - NS // 2, status(OPEN - NS // 2))]
    records.extend((OPEN + i * NS, quote(OPEN + i * NS, i)) for i in range(1, 8))
    for t, record in records:
        q.records.put_nowait((t + 10, record))
        values.extend([t + 20, t + 100])
    stamps = iter([*values, end])
    mono = iter([values[0], *values[1::2], end])
    ticks = io.BytesIO()
    count = pump(
        OfflineClient(),
        e,
        q,
        ticks,
        tmp_path / "kill",
        clock=lambda: next(stamps),
        monotonic=lambda: next(mono),
    )
    assert count == 9 and len(ticks.getvalue()) == 9 * 24
    outs = e.finish()
    assert e.seen == 7 and e.obs.count == 7
    assert all(r["shares"] == 0 for r in outs.values())


@pytest.mark.parametrize("fault", ["slow", "bad_time", "bad_book", "silence"])
def test_live_feed_safety_guards(fault):
    log = Trace()
    log.witness = True
    e = Engine(DAY, model(), LAG, log, live=True, clock=lambda: OPEN + NS)
    if fault == "silence":
        e.advance(OPEN + 6 * NS)
        assert "silence" in e.failures
    else:
        t = OPEN + NS
        m = event(t)
        if fault == "slow":
            m = m._replace(processed=t + 501 * MS)
        else:
            m = m._replace(flags=8 if fault == "bad_time" else 4)
        e.market(m)
        assert "feed_integrity" in e.failures
    assert not e._allowed(1) and not e.book.enabled


def test_halt_during_entry_never_creates_fill_on_absent_book():
    e = Engine(DAY, model(), LAG, Trace())
    drive(e)
    t = e.obs.signal["signal_ns"]
    e.market(event(t + 100 * MS, 100.3, action="T", size=2000))
    e.market(event(t + 500 * MS, 100.3, ask=500))
    e.advance(t + 550 * MS)
    assert len(e.log.of("submitted")) == 2
    e.control(t + 600 * MS, "halt")
    e.advance(t + NS)
    assert len(e.log.of("canceled")) == 2 and not e.log.of("filled")
    assert not any(p.position for p in e.traders)
