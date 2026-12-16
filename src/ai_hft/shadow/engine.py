"""One single-writer event loop. No day-ahead feature file or future-price lookup."""

from __future__ import annotations

import math
import time

from .common import (
    CASH,
    CONFIG,
    CONTROL,
    DELAY,
    LSMC,
    MS,
    NAMES,
    NS,
    ORB,
    PRIMARY,
    RESERVE,
    SAFETY,
    SPEC,
    embargo,
    native,
    policy_id,
)
from .market import Book, Market
from .models import completed_training
from .oms import FAR, Portfolio
from .signals import Observations


class Engine:
    """Advance timers up to, but never through, a new event before applying it.

    Ties: ingest all same-stamp messages, resolve IOC arrivals, sample a bar, decide,
    then allow the next child. A wall-clock watermark never admits a later correction.
    """

    def __init__(
        self,
        day,
        model,
        forecast,
        log,
        *,
        mode="primary",
        live=False,
        source=None,
        monitor=False,
        clock=time.time_ns,
        product=PRIMARY,
    ):
        if model.product != product or forecast.get("instrument") != product.key:
            raise ValueError("Cross-instrument model or impact forecast")
        self.product = product
        if (
            day.day[:7] != model.month
            or model.last >= embargo(model.month)
            or model.count < SPEC["entry"]["minimum_training_signal_sessions"]
        ):
            raise ValueError("Wrong monthly model")
        if (
            not forecast["source_days"]
            or max(forecast["source_days"]) >= day.day
            or sorted(set(forecast["source_days"])) != forecast["source_days"]
        ):
            raise ValueError("Current or future day in lagged impact forecast")
        if not (
            math.isfinite(forecast["volume"])
            and forecast["volume"] > 0
            and math.isfinite(forecast["rv"])
            and forecast["rv"] >= 0
        ):
            raise ValueError("Invalid impact forecast")
        if live and (not log.witness or mode != "primary"):
            raise ValueError("Live evidence requires a witness and primary execution")
        self.day = day
        self.model = model
        self.log = log
        self.live = live
        self.monitor = live or monitor
        self.clock = clock
        self.mode = mode
        self.book = Book(product)
        self.obs = Observations(day)
        self.ports = {
            k: Portfolio(k, log, day, forecast, mode, live=live, product=product) for k in NAMES
        }
        self.ports[CASH].state = "cash"
        self.traders = tuple(p for k, p in self.ports.items() if k != CASH)
        self.connected = True
        self.halted = False
        self.short_restricted = False
        self.failures = []
        self.seen = 0
        self.duplicate = 0
        self.out_of_order = 0
        self.last_receive = 0
        self.last_capture = 0
        self.last_exchange = 0
        self.largest_gap = 0
        self.first_data = 0
        self.last_data = 0
        self.last_sequence = None
        self.identities = set()
        self.current = day.start - 1
        self.next_bar = day.start + NS
        self.next_wake = self.next_bar
        self.next_child = FAR
        self.change = FAR
        self.last_lsmc = None
        self.delay_due = None
        self.lsmc_due = None
        self.sealed_through = day.start - 1
        self.status = "observing"
        self.last_view = 0
        self.log.record(
            "start",
            self.current,
            {
                "session": day.day,
                "stream": log.stream,
                "instrument": product.key,
                "policy": policy_id(),
                "mode": "live" if live else "replay",
                "execution": CONFIG["execution"][mode],
                "source": source,
                "model": model.version,
                "training_sha256": model.train_hash,
                "train_count": model.count,
                "train_last": model.last,
                "forecast": forecast,
                "simulated": True,
                "capital": RESERVE,
            },
        )

    def _schedule(self):
        self.next_child = min(p.next_route for p in self.traders)
        due = min((p.pending.due for p in self.traders if p.pending), default=FAR)
        self.next_wake = min(due, self.next_bar, self.change)

    def market(self, m: Market):
        """Consume one event only after local delivery and processing. No lookahead."""
        if m.product is not self.product and m.product != self.product:
            self.control(max(self.current, m.processed), "feed_integrity")
            raise ValueError("Cross-instrument event")
        t = m.processed
        if t < self.day.start or t >= self.day.end:
            return
        if m.exchange < self.day.start or m.exchange >= self.day.end:
            return
        if m.received > t or max(m.capture, m.exchange) > m.received:
            self.control(max(t, self.current), "clock_error")
            return
        stale_sequence = (
            self.live and self.last_sequence is not None and m.sequence < self.last_sequence
        )
        if (
            t < self.current
            or t <= self.sealed_through
            or m.capture < self.last_capture
            or stale_sequence
        ):
            self.out_of_order += 1
            if self.next_wake < t:
                self.advance(t - 1)
            self.log.record(
                "late_event",
                max(self.current, t),
                {
                    "exchange": m.exchange,
                    "capture": m.capture,
                    "received": m.received,
                    "processed": t,
                },
            )
            if self.live:
                self.control(max(t, self.current), "late_event")
            return
        if self.next_wake < t:
            self.advance(t - 1)
        # Filtered Nasdaq sequence numbers need not be contiguous. Several distinct
        # messages can share a sequence, so compare the complete identity in a group.
        if m.capture != self.last_capture:
            self.identities.clear()
        token = (
            m.sequence,
            m.exchange,
            m.action,
            m.flags,
            m.side,
            m.price if math.isfinite(m.price) else None,
            m.size,
            m.bid,
            m.ask,
            m.bid_size,
            m.ask_size,
        )
        if token in self.identities:
            self.duplicate += 1
            self.log.record("duplicate", t, {"sequence": m.sequence, "capture": m.capture})
            return
        self.identities.add(token)
        self.current = t
        self.last_receive = m.received
        self.last_capture = m.capture
        self.last_exchange = m.exchange
        self.largest_gap = max(self.largest_gap, t - (self.last_data or self.day.start))
        self.last_sequence = m.sequence
        self.first_data = self.first_data or t
        self.last_data = t
        self.seen += 1
        if self.live and (
            m.flags & 12
            or t - m.received > SAFETY["max_processing_lag_ms"] * MS
            or m.received - m.capture > SAFETY["max_feed_gap_ms"] * MS
        ):
            self.control(t, "feed_integrity")
            return
        if not self.connected or self.halted:
            return
        if self.book.update(m) and t >= self.next_child:
            self.change = t
            self.next_wake = min(t, self.next_wake)

    def advance(self, until):
        """An explicit timer tick. No next message is needed to make a decision."""
        until = min(until, self.day.end - 1)
        if until < self.current:
            raise ValueError("Cannot rewind the engine clock")
        while self.next_wake <= until:
            t = self.current = self.next_wake
            changed = self.change == t
            if changed:
                self.change = FAR
            for p in self.traders:
                if p.pending and p.pending.due == t:
                    p.on_order_clock(t, self.book)
            if t == self.next_bar:
                self.next_bar = t + NS if t + NS < self.day.end else FAR
                self._second(t)
            if changed:
                for p in self.traders:
                    if p.next_route <= t:
                        p.route(
                            t,
                            self.book,
                            submit_ns=self.clock if self.live else None,
                            can_enter=self._allowed(p.side),
                        )
            if self.live:
                self.log.commit_orders(t)
                self.log.flush()
            self._schedule()
        self.sealed_through = self.current = until

    def _allowed(self, side):
        return (
            self.connected
            and not self.halted
            and not self.failures
            and not (side < 0 and self.short_restricted)
        )

    def control(self, t, kind):
        """Invalidate before crossing a gap. A lost interval can never be scored."""
        t = max(self.current, min(t, self.day.end - 1))
        invalidates = kind in (
            "disconnect",
            "halt",
            "clock_error",
            "feed_integrity",
            "gap",
            "late_event",
            "overflow",
        )
        if invalidates:
            self.book.valid = False
            self.book.enabled = False
        # No entry can slip through a simultaneous operational halt/kill.
        if kind not in ("resume", "reconnect", "ssr_off", "ssr_on") and kind not in self.failures:
            self.failures.append(kind)
        if kind == "ssr_on":
            self.short_restricted = True
        self.advance(t)
        self.log.record("control", t, {"kind": kind})
        if kind == "disconnect":
            self.connected = False
        if kind == "reconnect":
            self.connected = True
        if kind == "halt":
            self.halted = True
        if kind == "resume":
            self.halted = False
        if kind == "ssr_off":
            self.short_restricted = False
        if kind not in ("resume", "reconnect", "ssr_off"):
            for p in self.traders:
                if kind != "ssr_on" or p.side < 0:
                    p.kill(t, kind, self.book.volume)
        if kind in ("resume", "reconnect"):
            self.book.valid = False
            self.book.enabled = self.connected and not self.halted
        self._schedule()
        if self.live:
            self.log.commit_orders(t)
        self.log.flush()
        if self.monitor:
            self.publish(t)

    def _second(self, t):
        if (
            self.live
            and not self.failures
            and t - (self.last_data or self.day.start) > SAFETY["max_feed_gap_ms"] * MS
        ):
            self.book.enabled = False
            self.failures.append("silence")
            self.log.record("control", t, {"kind": "silence"})
            for p in self.traders:
                p.kill(t, "silence", self.book.volume)
        mark = self.obs.observe(t, self.book)
        for p in self.traders:
            p.on_second(t, mark, self.book.volume)
            if p.operational_loss and "operational_loss" not in self.failures:
                self.failures.append("operational_loss")
                for q in self.traders:
                    q.kill(t, "operational_loss", self.book.volume)
        if self.obs.count % 60 == 0 and not self.failures:
            self._minute(t)
        if self.monitor and t >= self.last_view + NS:
            self.publish(t)

    def _minute(self, t):
        action = self.obs.minute(t)
        signal = self.obs.signal
        if action is None and self.delay_due != t and self.lsmc_due != t:
            return
        actions = {}
        starting = []
        if action == "confirmed":
            self.delay_due = t + 300 * NS
            self.lsmc_due = t
            actions.update({ORB: "enter", DELAY: "scheduled", CONTROL: "enter", CASH: "cash"})
            starting.extend([ORB, CONTROL])
        elif action and action not in ("range", "breakout"):
            actions = {k: "no_signal" for k in NAMES}
            actions[CASH] = "cash"
        if self.delay_due == t:
            actions[DELAY] = "enter"
            starting.append(DELAY)
            self.delay_due = None
        lsmc = None
        if self.lsmc_due == t:
            step = (t - signal["signal_ns"]) // (60 * NS)
            state = self.obs.state(t)
            choice = self.model.decide(state, step)
            self.last_lsmc = lsmc = {**choice, "step": step, "state": native(state)}
            actions[LSMC] = choice["action"]
            self.lsmc_due = t + 60 * NS if choice["action"] == "wait" else None
            if choice["action"] == "enter":
                starting.append(LSMC)
        for k in starting.copy():
            if not self._allowed(signal["direction"]):
                actions[k] = "blocked"
                starting.remove(k)
        if not actions and not action:
            return
        # The ledger transaction and any external receipt complete synchronously.
        decided = self.clock() if self.live else t
        if not t <= decided <= t + SAFETY["max_processing_lag_ms"] * MS:
            raise RuntimeError("Late or future strategy decision")
        self.log.record(
            "decision",
            t,
            {
                "event": action,
                "actions": actions,
                "lsmc": lsmc,
                "model_sha256": self.model.version,
                "state_sha256": self.obs.prefix.hexdigest(),
                "input_through_ns": t,
                "decision_ns": decided,
                "signal": signal,
                "range": [self.obs.low, self.obs.high],
                "messages": self.seen,
                "volume": self.book.volume,
                **self.book.clocks(),
            },
        )
        for name, value in actions.items():
            if value != "enter":
                self.ports[name].state = value
        for name in starting:
            self.ports[name].start_parent(t, signal, self.book)

    def publish(self, t):
        book = self.book
        mark = book.mid if book.fresh(t) else math.nan
        self.log.publish(
            {
                "session": self.day.day,
                "symbol": self.product.symbol,
                "dataset": self.product.dataset,
                "version": self.mode,
                "live": self.live,
                "time": str(t),
                "updated_ms": time.time_ns() // MS,
                "status": self.status,
                "messages": self.seen,
                "duplicate": self.duplicate,
                "out_of_order": self.out_of_order,
                "price": mark,
                "bid": book.bid if book.fresh(t) else None,
                "ask": book.ask if book.fresh(t) else None,
                "quote_age_ms": (t - book.exchange) / MS if book.time else None,
                "capture_ms": (book.capture - book.exchange) / MS if book.time else None,
                "delivery_ms": (book.received - book.capture) / MS if book.time else None,
                "processing_ms": (book.time - book.received) / MS if book.time else None,
                "connected": self.connected,
                "halted": self.halted,
                "fresh": book.fresh(t),
                "errors": self.failures,
                "range": [self.obs.low, self.obs.high],
                "breakout": self.obs.breakout,
                "signal": self.obs.status,
                "lsmc": self.last_lsmc,
                "model": self.model.version[:12],
                "portfolios": {k: p.snapshot(mark) for k, p in self.ports.items()},
            }
        )
        self.last_view = t

    def finish(self):
        self.advance(self.day.end - 1)
        expected = (self.day.end - self.day.start) // NS - 1
        margin = SAFETY["min_coverage_span_seconds"] * NS
        if (
            not self.seen
            or self.first_data > self.day.start + margin
            or self.day.end - self.last_data > margin
            or self.obs.count != expected
            or self.out_of_order
        ):
            self.failures.append("coverage")
        if (
            self.live
            and self.largest_gap > SAFETY["max_feed_gap_ms"] * MS
            and "silence" not in self.failures
        ):
            self.failures.append("feed_gap")
        if any(p.position or p.pending for p in self.traders):
            self.failures.append("unresolved")
        if self.failures:
            self.status = "quarantined"
            self.publish(self.day.end - 1)
            self.log.failure(",".join(self.failures), self.day.end)
            raise RuntimeError("Session quarantined: " + ",".join(self.failures))
        outs = {k: p.outcome() for k, p in self.ports.items()}
        self.log.record(
            "coverage",
            self.day.end,
            {
                "messages": self.seen,
                "duplicates": self.duplicate,
                "bars": self.obs.count,
                "first": self.first_data,
                "last": self.last_data,
                "max_observed_gap_ns": self.largest_gap,
                "prefix_sha256": self.obs.prefix.hexdigest(),
                "volume": self.book.volume,
            },
        )
        label = completed_training(
            self.day.day, self.obs.frame(), self.obs.signal, outs, product=self.product
        )
        self.log.finish(self.day.end, outs, label)
        self.status = "complete"
        self.publish(self.day.end - 1)
        return outs
