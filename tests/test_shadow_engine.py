"""Small deterministic market paths. No synthetic result enters a research table."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest

from ai_hft.shadow.common import (
    CASH,
    CONTROL,
    DELAY,
    LSMC,
    MS,
    NS,
    ORB,
    PRIMARY,
    RESERVE,
    Session,
    dump,
    session,
)
from ai_hft.shadow.engine import Engine
from ai_hft.shadow.market import Book, Market
from ai_hft.shadow.oms import Portfolio

DAY = session("2026-08-03")
T = DAY.start + 1020 * NS
LAG = {"instrument": PRIMARY.key, "source_days": ["2026-07-30"], "volume": 1e6, "rv": 0.02}


class Trace:
    stream = "fixture"
    witness = None

    def __init__(self):
        self.calls = []
        self.view = {}

    def record(self, k, t, data):
        self.calls.append((k, t, json.loads(dump(data))))

    def publish(self, state):
        self.view = state

    def failure(self, reason, t):
        self.record("failure", t, {"reason": reason})

    def flush(self):
        pass

    def commit_orders(self, t):
        pass

    def finish(self, t, outs, label):
        self.record("close", t, {"outcomes": outs, "training": label})

    def of(self, kind):
        return [row for k, t, row in self.calls if k == kind]


def model(enter=1):
    def decide(x, step):
        return {
            "action": "enter" if step == enter else "abandon" if step == 10 else "wait",
            "entry_value_bps": 2.0 if step == enter else -1.0,
            "continuation_value_bps": 1.0,
        }

    return SimpleNamespace(
        product=PRIMARY,
        month="2026-08",
        last="2026-07-30",
        version="model-1",
        train_hash="fit",
        count=65,
        decide=decide,
    )


def event(t, mid=100.0, *, bid=400, ask=400, action="A", size=1, seq=None):
    return Market(
        t,
        t,
        t,
        t,
        t if seq is None else seq,
        action,
        0,
        "B",
        mid,
        size,
        mid - 0.005,
        mid + 0.005,
        bid,
        ask,
    )


def drive(e, n=1020, *, direction=1, fail=False):
    """Minute 16 breaks, minute 17 confirms unless the path explicitly fails."""
    for i in range(1, n + 1):
        t = e.day.start + i * NS
        if i <= 900:
            mid = 100.0 + 0.1 * ((i // 60) % 3)
        elif i >= 1020 and fail:
            mid = 100.1
        else:
            mid = 100.1 + direction * 0.2
        e.market(event(t, mid))
    e.advance(e.day.start + n * NS)


def start(side=1, *, name=ORB, mode="primary", live=False, depth=400):
    b = Book()
    b.update(event(T, bid=depth, ask=depth))
    p = Portfolio(name, Trace(), DAY, LAG, mode, live=live)
    p.start_parent(T, {"signal_ns": T, "volume": 0, "risk_qty": 50000, "direction": side}, b)
    assert p.desired == 20000 and not p.pending
    return p, b


def first_order(p, b, *, bid=400, ask=400, vol=2000):
    now = T + p.step
    b.update(event(now, bid=bid, ask=ask))
    b.volume += vol
    p.route(now, b)
    return p.pending


def fill_first(side=1, name=ORB):
    p, b = start(side, name=name)
    o = first_order(p, b)
    b.update(event(o.arrival))
    p.on_order_clock(o.arrival, b)
    assert p.position > 0 and p.position == o.qty and not p.pending
    return p, b


@pytest.mark.parametrize("side", [1, -1])
def test_prefix_before_future_data_and_sequential_exercise(side):
    a, b = [Engine(DAY, model(), LAG, Trace()) for _ in range(2)]
    for e in (a, b):
        drive(e, direction=side)
        assert e.obs.signal["direction"] == side
        assert e.obs.signal["signal_ns"] == T
        assert e.ports[LSMC].state == "wait"
        assert e.ports[DELAY].state == "scheduled"
        assert e.ports[CASH].state == "cash"
        assert e.ports[CONTROL].start == e.ports[ORB].start == T
        assert e.ports[CONTROL].debts is not e.ports[ORB].debts
        assert e.obs.count == 1020 and e.next_bar == T + NS
    prefix = a.log.of("decision")
    assert prefix == b.log.of("decision")
    # No later quote has arrived when the signed state is first recorded.
    at = prefix[-1]
    assert at["input_through_ns"] == at["decision_ns"] == at["quote_processed_ns"] == T
    assert at["lsmc"]["step"] == 0 and at["lsmc"]["state"][0] == 0
    for i in range(1, 301):
        a.market(event(T + i * NS, 100.25))
        b.market(event(T + i * NS, 98.0))
    a.advance(T + 300 * NS)
    b.advance(T + 300 * NS)
    assert a.log.of("decision")[: len(prefix)] == b.log.of("decision")[: len(prefix)] == prefix
    assert a.ports[LSMC].start == T + 60 * NS and a.ports[DELAY].start == T + 300 * NS
    assert a.log.of("decision")[-2]["state_sha256"] != b.log.of("decision")[-2]["state_sha256"]


def test_terminal_abandon_no_second_breakout():
    e = Engine(DAY, model(None), LAG, Trace())
    drive(e, n=1680)
    lsmc = [d["lsmc"] for d in e.log.of("decision") if d["lsmc"]]
    assert [d["step"] for d in lsmc] == list(range(11))
    assert lsmc[-1]["action"] == "abandon" and e.ports[LSMC].start == 0
    f = Engine(DAY, model(), LAG, Trace())
    drive(f, fail=True)
    f.market(event(T + 60 * NS, 105.0))
    f.advance(T + 60 * NS)
    assert f.obs.signal is None and f.obs.status == "abandoned"


def test_all_tied_messages_are_available_before_the_watermark():
    e = Engine(DAY, model(), LAG, Trace())
    t = DAY.start + NS
    e.market(event(t, 99.0, seq=1))
    e.market(event(t, 100.0, seq=2))
    e.market(event(t, 100.0, seq=2))
    assert e.seen == 2 and e.duplicate == 1
    e.advance(t)
    e.market(event(t, 200.0, seq=3))
    assert e.obs.buffer[0, 0] == 100.0 and e.out_of_order == 1
    assert e.book.mid == 100.0
    with pytest.raises(ValueError, match="rewind"):
        e.advance(t - 1)


def test_buffers_and_timers_require_no_future_events():
    e = Engine(DAY, model(), LAG, Trace())
    drive(e, n=1019)
    assert not e.obs.signal
    e.advance(T)
    assert e.obs.signal and e.obs.signal["signal_ns"] == T
    e.advance(T + 60 * NS)
    assert e.book.fresh(T) and not e.book.fresh(T + 60 * NS)
    assert e.ports[LSMC].state == "stale_entry"
    with pytest.raises(ValueError, match="decision clock"):
        e.obs.state(T + 120 * NS)


def test_malformed_clocks_and_models_block():
    with pytest.raises(ValueError, match="future"):
        Engine(DAY, model(), {**LAG, "source_days": [DAY.day]}, Trace())
    m = model()
    m.last = "2026-08-01"
    with pytest.raises(ValueError, match="monthly"):
        Engine(DAY, m, LAG, Trace())
    with pytest.raises(ValueError, match="witness"):
        Engine(DAY, model(), LAG, Trace(), live=True)
    e = Engine(DAY, model(), LAG, Trace())
    e.market(event(DAY.start + 1)._replace(capture=DAY.start + 2))
    assert "clock_error" in e.failures and not e.book.valid


@pytest.mark.parametrize("side", [1, -1])
def test_submission_depth_is_directional_and_participation_is_causal(side):
    p, b = start(side)
    o = first_order(p, b, bid=1 if side > 0 else 2000, ask=2000 if side > 0 else 1, vol=200)
    assert o.qty == 10 and o.side == side
    assert o.arrival == o.submitted + 500 * MS
    assert b.touch(side)[1] == 2000
    assert p.log.of("risk")[0]["budget"] == 10
    p.route(T + 700 * MS, b)
    assert p.order_count == 1
    with pytest.raises(ValueError, match="already"):
        p.start_parent(T, {}, b)
    with pytest.raises(ValueError, match="due"):
        p.on_order_clock(o.arrival - 1, b)


def test_partial_fill_cancel_duplicate_rejection_and_no_depth_reuse():
    p, b = start()
    o = first_order(p, b)
    b.update(event(o.arrival, ask=16))
    p.on_order_clock(o.arrival, b)
    assert p.shares == 4 and p.pending is None
    assert [k for k, _, _ in p.log.calls][-3:] == ["acknowledged", "partially_filled", "canceled"]
    assert p.fees == 0.35
    with pytest.raises(ValueError, match="Duplicate"):
        p.change(o, o.arrival, "filled")
    with pytest.raises(ValueError, match="Invalid simulated"):
        p.fill(o, o.arrival, 1, b, b.ask, 4)
    # A revisit to the identical price and depth carries no new share credit.
    b.update(event(o.arrival + MS, 101.0, ask=16))
    b.update(event(o.arrival + 2 * MS, ask=16))
    p.route(o.arrival + 3 * MS, b)
    p.on_order_clock(p.pending.due, b)
    assert p.shares == 4 and p.log.of("rejected")[-1]["reason"] == "depleted"
    # Retire 8 on the same price then restore. 0.25 x 0.5 x 8 = 1 share.
    t = o.arrival + 600 * MS
    b.update(event(t, ask=8))
    b.update(event(t + MS, ask=16))
    p.route(t + 2 * MS, b)
    p.on_order_clock(p.pending.due, b)
    assert p.shares == 5


@pytest.mark.parametrize("variant", ["collar", "stale", "zero", "reset"])
def test_ineligible_arrivals_remain_unfilled(variant):
    p, b = start()
    o = first_order(p, b)
    if variant == "collar":
        b.update(event(o.arrival, 101.0))
    elif variant == "stale":
        b.exchange = o.arrival - 3 * NS
    elif variant == "zero":
        b.update(event(o.arrival, ask=0))
    else:
        b.update(event(o.arrival, action="R"))
    p.on_order_clock(o.arrival, b)
    assert p.position == 0 and p.rejected == 1 and p.fees == 0
    assert o.state == "rejected"
    assert p.log.of("rejected")[0]["reason"] == ("collar" if variant == "collar" else "unavailable")


def test_trade_messages_do_not_refresh_quotes_or_create_volume_twice():
    e = Engine(DAY, model(), LAG, Trace())
    t = DAY.start + NS
    e.market(event(t))
    trade = event(t + 3 * NS, action="T", size=1000)
    e.market(trade)
    e.market(trade)
    assert e.book.volume == 1000 and e.duplicate == 1
    assert not e.book.fresh(t + 3 * NS)
    e.market(event(t + 4 * NS, action="T", size=30)._replace(flags=32))
    assert e.book.volume == 1000


def test_ack_before_arrival_and_cancel_race():
    p, b = start(mode="stress")
    o = first_order(p, b)
    assert o.due == o.submitted + 600 * MS
    p.on_order_clock(o.due, b)
    assert o.state == "acknowledged" and p.shares == 0
    p.kill(o.ack + 10 * MS, "operator_kill", b.volume)
    assert o.due == o.arrival < o.cancel
    p.on_order_clock(o.due, b)
    assert p.position == o.qty and p.trigger
    p.route(o.arrival, b)
    assert p.pending and not p.pending.entering
    p2, b2 = start()
    o2 = first_order(p2, b2)
    p2.kill(o2.submitted + 10 * MS, "operator_kill", b2.volume)
    assert o2.due == o2.submitted + 110 * MS
    p2.on_order_clock(o2.due, b2)
    assert o2.state == "canceled" and p2.position == 0


def test_expiry_and_order_backstop():
    p, b = start()
    o = first_order(p, b)
    o.expiry = o.submitted + 100 * MS
    p.on_order_clock(o.due, b)
    assert o.state == "expired" and p.pending is None
    p.order_count = 15000
    with pytest.raises(RuntimeError, match="kill"):
        p.route(T + NS, b)


@pytest.mark.parametrize(
    ("side", "why", "change"),
    [(1, "stop", -0.9), (-1, "stop", 0.9), (1, "target", 1.7), (-1, "target", -1.7)],
)
def test_protective_exits_and_accounting(side, why, change):
    p, b = fill_first(side)
    shares = p.position
    t = T + 2 * NS
    p.on_second(t, 100 + change, b.volume)
    assert p.reason == why and p.trigger == t
    b.volume += 500
    b.update(event(t, 100 + change))
    p.route(t, b)
    o = p.pending
    assert not o.entering and o.side == -side
    p.on_order_clock(o.due, b)
    out = p.outcome()
    assert out["shares"] == out["sold"] == shares and p.position == 0
    assert out["commissions"] == pytest.approx(2 * max(0.35, 0.008 * shares))
    assert p.borrow == pytest.approx(0.0 if side > 0 else p.entry * 0.1 * 1.5 / (365.25 * 86400))
    assert p.net == pytest.approx(side * (p.exit - p.entry) - p.fees - p.borrow)
    assert out["end_cash"] == pytest.approx(RESERVE + p.net)
    expected = 0.5 * (200 + change) * shares**1.5 * LAG["rv"] / math.sqrt(LAG["volume"])
    assert out["y05_net_pnl_usd"] == pytest.approx(p.net - expected)
    stress = 25 * (p.entry * math.sqrt(shares / 2000) + p.exit * math.sqrt(shares / 500)) / 1e4
    assert out["k25_net_pnl_usd"] == pytest.approx(p.net - stress)
    assert not p.pending and p.state == "flat"
    p.route(o.arrival + NS, b)
    assert p.order_count == 2


def test_fixed_deadline_versus_first_fill_clock_and_end_of_day():
    a, _ = fill_first(name=DELAY)
    b, _ = fill_first(name=ORB)
    at = T + 1800 * NS
    for p in (a, b):
        p.on_second(at, 100.0, 2000)
    assert a.reason == "fixed_deadline" and not b.trigger
    b.on_second(b.first + 1800 * NS, 100.0, 2000)
    assert b.reason == "time"
    p, _ = fill_first()
    p.day = Session(DAY.day, DAY.start, T + 100 * NS)
    p.on_second(T + 9 * NS, 100.0, 2000)
    assert p.reason == "close"
    with pytest.raises(ValueError, match="Unresolved"):
        p.outcome()
    p.position -= 1
    with pytest.raises(ArithmeticError, match="Inventory"):
        p.reconcile()


def test_coverage_and_unresolved_quarantine_no_final_rows():
    tiny = Session(DAY.day, DAY.start, T + 10 * NS)
    e = Engine(tiny, model(), LAG, Trace())
    drive(e)
    e.market(event(T + 100 * MS, 100.3, action="T", size=2000))
    e.market(event(T + 500 * MS, 100.3, ask=500))
    e.advance(T + NS)
    assert e.ports[ORB].position > 0 and e.ports[ORB].reason == "close"
    with pytest.raises(RuntimeError, match="coverage,unresolved"):
        e.finish()
    assert e.log.of("failure") and not e.log.of("close")


def test_stress_gap_hard_loss_latches_and_blocks_more_inventory():
    p, b = fill_first(side=-1)
    p.live = True
    # A jump beyond the ordinary stop can breach the operational dollar limit.
    p.on_second(T + 2 * NS, 5000.0, b.volume)
    assert p.operational_loss and p.stopped and p.reason == "operational_loss"
    b.update(event(T + 2 * NS, 5000.0))
    p.route(T + 2 * NS, b)
    assert p.pending and not p.pending.entering and p.pending.qty <= p.position


def test_missing_liquidation_volume_has_no_invented_stress_result():
    p, b = fill_first()
    t = T + 2 * NS
    p.stop(t, "stop", b.volume)
    b.update(event(t, 99.0))
    p.route(t, b)
    p.on_order_clock(p.pending.due, b)
    result = p.outcome()
    assert result["exit_volume"] == 0 and result["k25_net_pnl_usd"] is None
    assert math.isfinite(result["base_net_pnl_usd"])


def test_parent_qty_never_exceeds_side_depth_risk_or_exposure():
    p, b = start()
    assert p.origin * p.desired <= 2_000_000
    b.update(event(T + NS, 10_000_001.0, ask=4000))
    b.volume = 1_000_000
    p.route(T + NS, b)
    assert p.pending is None
    b.update(event(T + 2 * NS, 100.0, ask=3))
    p.route(T + 2 * NS, b)
    assert p.pending is None
    b.update(event(T + 3 * NS, 100.0, ask=4))
    p.route(T + 3 * NS, b)
    assert p.pending.qty == 1
