"""Independent shadow portfolios. All orders and executions are hypothetical."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from ai_hft.institutional.execution import commission_increment
from ai_hft.optimal_stopping_router import remaining_credit

from .common import CONFIG, MS, NS, ORB, PRIMARY, RESERVE, SAFETY, SPEC

FAR = 2**63 - 1
LEG = SPEC["execution"]
RISK = SPEC["risk"]


@dataclass(slots=True)
class Order:
    oid: str
    side: int
    entering: bool
    qty: int
    limit: float
    submitted: int
    ack: int
    arrival: int
    expiry: int
    state: str = "submitted"
    cancel: int = FAR

    @property
    def due(self):
        return min(
            self.arrival, self.cancel, self.expiry, self.ack if self.state == "submitted" else FAR
        )


class Portfolio:
    def __init__(
        self, name, log, session, forecast, mode="primary", *, live=False, product=PRIMARY
    ):
        if forecast["instrument"] != product.key:
            raise ValueError("Cross-instrument reference volume")
        self.product = product
        self.name = name
        self.log = log
        self.day = session
        self.forecast = forecast
        self.live = live
        self.policy = CONFIG["execution"][mode]
        self.latency = self.policy["latency_ms"] * MS
        self.step = max(500 * MS, self.latency)
        self.next_route = FAR
        self.pending = None
        self.order_count = 0
        self.fills = 0
        self.rejected = 0
        self.state = "waiting"
        self.side = 0
        self.reason = "unfilled"
        self.position = self.shares = self.sold = self.desired = 0
        self.reference = self.origin = 0.0
        self.signal = self.start = self.deadline = 0
        self.trigger = self.first = self.last_entry = self.last_exit = 0
        self.net = self.gross = self.fees = self.borrow = self.spread = self.slip = 0.0
        self.entry = self.exit = self.part_budget = self.impact_value = 0.0
        self.old_vol = self.signal_vol = self.entry_vol = self.exit_vol = self.trigger_vol = 0
        self.delay_weighted = self.peak = 0.0
        self.cost_basis = 0.0
        self.lots = deque()
        self.debts = {}
        self.stopped = False
        self.operational_loss = False
        self.last_fill = None
        self.last_order = None

    def event(self, kind, t, **fields):
        self.log.record(kind, t, {"portfolio": self.name, "instrument": self.product.key, **fields})

    def start_parent(self, now, signal, book):
        self.check_book(book)
        if self.signal or self.stopped or self.state not in ("waiting", "wait", "scheduled"):
            raise ValueError("Parent order already consumed or locked")
        self.signal = signal["signal_ns"]
        self.signal_vol = signal["volume"]
        self.start = now
        self.deadline = now + RISK["maximum_entry_duration_seconds"] * NS
        self.side = signal["direction"]
        self.old_vol = book.volume
        if self.side not in (-1, 1) or now < self.signal or now - self.signal > 600 * NS:
            raise ValueError("Invalid direction or entry timestamp")
        self.origin = book.mid
        if not book.fresh(now):
            self.state = self.reason = "stale_entry"
            self.event("risk", now, allowed=False, reason=self.reason)
            return
        self.desired = min(
            signal["risk_qty"],
            int(SPEC["capital"]["entry_request_ceiling_usd"] / self.origin),
            SAFETY["max_shares"],
        )
        if self.desired <= 0:
            self.state = self.reason = "risk_size_zero"
            self.event("risk", now, allowed=False, reason=self.reason)
            return
        self.state = "enter"
        self.next_route = now
        self.event(
            "parent",
            now,
            shares=self.desired,
            origin=self.origin,
            deadline_ns=self.deadline,
            first_fill_clock=self.name == ORB,
            direction=self.side,
        )
        self.route(now, book)

    def stop(self, t, why, volume):
        if not self.trigger:
            self.trigger = t
            self.trigger_vol = volume
            self.reason = why
            self.state = "liquidate"
            self.event("risk_exit", t, reason=why, shares=self.position)
        # A normal protective trigger leaves a submitted IOC in flight, as registered.

    def kill(self, t, why, volume):
        if self.stopped:
            return
        self.stopped = True
        self.event("kill", t, reason=why, shares=self.position)
        if self.pending and self.pending.entering:
            self.pending.cancel = t + self.policy["cancel_ms"] * MS
            self.event("cancel_request", t, id=self.pending.oid, effective_ns=self.pending.cancel)
        if self.position or self.pending:
            self.stop(t, why, volume)
        else:
            self.state = "disabled"
            self.next_route = FAR

    def on_second(self, t, mark, volume):
        if t >= self.day.end - 91 * NS and self.pending and self.pending.entering:
            self.kill(t, "eod", volume)
        if (
            self.live
            and self.position
            and math.isfinite(mark)
            and self.net + self.side * self.position * mark <= -SAFETY["live_hard_loss_usd"]
        ):
            self.operational_loss = True
            self.kill(t, "operational_loss", volume)
        if not self.position or self.trigger:
            if not self.position and self.pending is None and self.start and t >= self.deadline:
                self.next_route = FAR
                if not self.shares:
                    self.state = self.reason
            return
        if math.isfinite(mark):
            self.peak = max(self.peak, self.position * mark)
        move = self.side * (mark / self.reference - 1)
        if move <= -RISK["stop_bps"] / 1e4:
            self.stop(t, "stop", volume)
        elif move >= RISK["target_bps"] / 1e4:
            self.stop(t, "target", volume)
        elif self.name != ORB and t >= self.signal + 1800 * NS:
            self.stop(t, "fixed_deadline", volume)
        elif t - self.first >= 1800 * NS:
            self.stop(t, "time", volume)
        elif t >= self.day.end - 91 * NS:
            self.stop(t, "close", volume)

    def skipped(self, t, reason):
        if self.live:
            self.event(
                "risk",
                t,
                allowed=False,
                reason=reason,
                inventory=self.position,
                participation_budget=self.part_budget,
            )

    def check_book(self, book):
        if book.product != self.product:
            raise ValueError("Cross-instrument book")

    def route(self, t, book, *, submit_ns=None, can_enter=True):
        self.check_book(book)
        if t < self.next_route:
            return
        self.next_route = t + self.step
        if self.pending:
            return
        entering = not self.trigger
        if not self.position and (not entering or t >= self.deadline):
            self.next_route = FAR
            return
        delta = book.volume - self.old_vol
        self.old_vol = book.volume
        if not book.fresh(t) or not book.enabled:
            self.skipped(t, "book_unavailable")
            return
        self.part_budget += delta * LEG["participation_rate"]
        if entering and (
            self.stopped
            or not can_enter
            or t + self.latency >= self.deadline
            or self.shares >= self.desired
        ):
            return
        if entering and (book.ask - book.bid) / book.mid * 10000 > 8:
            self.skipped(t, "spread_limit")
            return
        sign = self.side if entering else -self.side
        px, depth = book.touch(sign)
        bound = px * (1 + sign * LEG["price_collar_bps"] / 1e4)
        cap = int(LEG["depth_fraction"] * depth)
        if entering:
            u = min(1.0, ((t - self.start) / NS + 0.5) / 300)
            fraction = 1 - np.sinh(2 * (1 - u)) / np.sinh(2)
            released = min(self.desired, int(self.desired * fraction), int(self.part_budget))
            room = max(
                0, int(SAFETY["exposure_usd"] / (book.ask * 1.0002 * 1.0001)) - self.position
            )
            qty = min(released - self.shares, room, cap)
        else:
            qty = min(self.position, cap)
        if qty <= 0:
            self.skipped(t, "no_released_or_displayed_quantity")
            return
        actual = t if submit_ns is None else max(t, submit_ns())
        if actual + self.latency >= min(self.signal + 3600 * NS, self.day.end):
            self.skipped(t, "routing_horizon")
            return
        if entering and actual + self.latency >= self.deadline:
            self.skipped(t, "expired_entry")
            return
        allow = (
            self.pending is None
            and book.fresh(actual)
            and (
                not entering
                or (
                    self.position + qty <= SAFETY["max_shares"]
                    and self.shares + qty <= self.desired
                    and (self.position + qty) * book.ask * 1.0002 * 1.0001
                    <= SAFETY["exposure_usd"] + 1e-6
                )
            )
            and (entering or qty <= self.position)
        )
        self.event(
            "risk",
            t,
            allowed=allow,
            order_qty=int(qty),
            inventory=self.position,
            exposure=self.position * book.mid,
            quote_ns=book.time,
            entry=entering,
            age_ns=actual - book.exchange,
            volume=book.volume,
            budget=self.part_budget,
        )
        if not allow:
            return
        if self.order_count >= SAFETY["max_order_count"]:
            raise RuntimeError("Order kill threshold reached")
        self.order_count += 1
        oid = f"{self.product.key}/{self.day.day}/{self.name}/{self.order_count}"
        order = Order(
            oid,
            sign,
            entering,
            int(qty),
            bound,
            actual,
            actual + self.policy["ack_ms"] * MS,
            actual + self.latency,
            self.deadline if entering else self.day.end,
        )
        self.pending = order
        self.event(
            "submitted",
            t,
            id=oid,
            decision_ns=t,
            submitted_ns=actual,
            ack_ns=order.ack,
            arrival_ns=order.arrival,
            side=sign,
            quantity=order.qty,
            limit=bound,
            entry=entering,
            quote=px,
            depth=depth,
            **book.clocks(),
        )
        self.last_order = {"state": "submitted", "qty": order.qty, "id": oid}

    def change(self, order, t, state, **data):
        valid = {
            "submitted": {"acknowledged", "canceled", "expired", "rejected"},
            "acknowledged": {"filled", "partially_filled", "canceled", "expired", "rejected"},
            "partially_filled": {"canceled"},
        }
        if order is not self.pending or state not in valid.get(order.state, set()):
            raise ValueError("Duplicate or invalid order transition")
        order.state = state
        self.event(state, t, id=order.oid, **data)
        self.last_order = {"id": order.oid, "state": state, "qty": order.qty}
        if state in ("rejected", "canceled", "expired", "filled"):
            self.pending = None

    def on_order_clock(self, t, book):
        self.check_book(book)
        o = self.pending
        if o is None or t != o.due:
            raise ValueError("No order due")
        if o.cancel <= t or o.expiry <= t:
            self.change(o, t, "canceled" if o.cancel <= t else "expired", unfilled=o.qty)
            return
        if o.state == "submitted":
            self.change(o, t, "acknowledged", ack_ns=t)
        if o.arrival > t:
            return
        px, depth = book.touch(o.side)
        if not book.enabled or not book.fresh(t) or o.side * (px - o.limit) > 1e-9:
            self.rejected += 1
            self.change(
                o,
                t,
                "rejected",
                reason="unavailable" if not book.enabled or not book.fresh(t) else "collar",
                unfilled=o.qty,
                **book.clocks(),
            )
            return
        key = (o.side, px)
        evidence = book.removed.get(key, 0)
        credit, debit = remaining_credit(
            depth, evidence, self.debts, key, LEG["replenishment_fraction"]
        )
        q = min(o.qty, credit)
        if not q:
            self.rejected += 1
            self.change(o, t, "rejected", reason="depleted", unfilled=o.qty, **book.clocks())
            return
        self.debts[key] = (debit + q, evidence)
        self.fill(o, t, q, book, px, credit)
        if q < o.qty:
            self.change(o, t, "canceled", unfilled=o.qty - q, reason="ioc_residual")

    def fill(self, o, t, q, book, px, credit):
        self.check_book(book)
        if (
            o is not self.pending
            or o.state != "acknowledged"
            or t != o.arrival
            or not 0 < q <= min(credit, o.qty)
            or not book.fresh(t)
            or o.side != (self.side if o.entering else -self.side)
            or (o.entering and self.shares + q > self.desired)
            or (not o.entering and q > self.position)
            or o.side * (px - o.limit) > 1e-9
            or px != book.touch(o.side)[0]
        ):
            raise ValueError("Invalid simulated fill")
        mid = book.mid
        price = px * (1 + o.side * LEG["slippage_bps_per_side"] / 1e4)
        cost = commission_increment(
            q, 0, LEG["fee_per_share_usd"], LEG["minimum_fee_per_child_usd"], "child"
        )
        self.fees += cost
        self.slip += q * abs(price - px)
        self.spread += q * abs(px - mid)
        self.gross -= o.side * q * mid
        self.net -= o.side * q * price + cost
        self.fills += 1
        if o.entering:
            if self.first == 0:
                self.first = t
                self.reference = mid
            self.shares += q
            self.position += q
            self.entry += q * price
            self.cost_basis += q * price
            self.lots.append([q, price, t])
            self.last_entry = t
            self.delay_weighted += q * (t - self.signal) / NS
            self.entry_vol = book.volume - self.signal_vol
            leg = self.shares
        else:
            self.last_exit = t
            self.exit_vol = book.volume - self.trigger_vol
            self.sold += q
            self.position -= q
            self.exit += q * price
            leg = self.sold
            remaining = q
            while remaining:
                lot = self.lots[0]
                qty = min(remaining, lot[0])
                if self.side < 0:
                    charge = (
                        qty
                        * lot[1]
                        * LEG["short_borrow_annual"]
                        * (t - lot[2])
                        / NS
                        / (365.25 * 86400)
                    )
                    self.net -= charge
                    self.borrow += charge
                self.cost_basis -= lot[1] * qty
                remaining -= qty
                lot[0] -= qty
                if not lot[0]:
                    self.lots.popleft()
            if not self.position:
                self.next_route = FAR
                self.state = "flat"
                self.cost_basis = 0.0
        self.impact_value += mid * (leg**1.5 - (leg - q) ** 1.5)
        self.peak = max(self.peak, self.position * mid)
        self.reconcile()
        self.last_fill = {"ns": str(t), "price": price, "qty": q, "side": o.side, "fee": cost}
        self.change(
            o,
            t,
            "filled" if q == o.qty else "partially_filled",
            simulated=True,
            fill_ns=t,
            submitted_ns=o.submitted,
            qty=q,
            signed=q * o.side,
            entry=o.entering,
            price=price,
            touch=px,
            mid=mid,
            credit=credit,
            fee=cost,
            inventory=self.side * self.position,
            cash=RESERVE + self.net,
            borrow=self.borrow,
            spread=self.spread,
            slippage=self.slip,
            **book.clocks(),
        )

    def reconcile(self):
        if (
            not 0
            <= self.position
            == self.shares - self.sold
            <= self.shares
            <= self.desired
            <= SAFETY["max_shares"]
        ):
            raise ArithmeticError("Inventory inconsistency")
        if sum(x[0] for x in self.lots) != self.position:
            raise ArithmeticError("Lot mismatch")
        if abs(self.net - (self.gross - self.spread - self.slip - self.fees - self.borrow)) > 1e-5:
            raise ArithmeticError("Cost identity failed")
        if abs(self.net - (self.side * (self.exit - self.entry) - self.fees - self.borrow)) > 1e-5:
            raise ArithmeticError("Cash identity failed")

    def snapshot(self, mark):
        unrealized = self.side * (self.position * mark - self.cost_basis) if self.position else 0.0
        return {
            "state": self.state,
            "inventory": self.side * self.position,
            "cash": RESERVE + self.net,
            "realized": self.net + self.side * self.cost_basis,
            "unrealized": unrealized,
            "exposure": self.position * mark if self.position else 0.0,
            "entry": self.entry,
            "shares": self.shares,
            "desired": self.desired,
            "sold": self.sold,
            "orders": self.order_count,
            "fills": self.fills,
            "rejected": self.rejected,
            "costs": self.fees + self.slip + self.spread + self.borrow,
            "last_order": self.last_order,
            "last_fill": self.last_fill,
            "reason": self.reason if self.trigger else None,
        }

    def outcome(self):
        self.reconcile()
        if self.pending or self.position:
            raise ValueError("Unresolved inventory or outstanding order")
        impact = self.impact_value * self.forecast["rv"] / math.sqrt(self.forecast["volume"])
        stress = 0.0 if not self.shares else None
        if self.shares and self.entry_vol > 0 and self.exit_vol > 0:
            stress = (
                self.entry * math.sqrt(self.shares / self.entry_vol)
                + self.exit * math.sqrt(self.sold / self.exit_vol)
            ) / 1e4
        return {
            "session": self.day.day,
            "strategy": self.name,
            "instrument": self.product.key,
            "status": "completed",
            "gross_pnl_usd": self.gross,
            "base_net_pnl_usd": self.net,
            "y05_net_pnl_usd": self.net - 0.5 * impact,
            "k25_net_pnl_usd": self.net - 25 * stress if stress is not None else None,
            "entry_notional_usd": self.entry,
            "exit_notional_usd": self.exit,
            "peak": self.peak,
            "commissions": self.fees,
            "spread": self.spread,
            "slippage": self.slip,
            "borrow": self.borrow,
            "weighted_entry_delay_seconds": self.delay_weighted / max(1, self.shares),
            "holding_seconds": (self.last_exit - self.first) / NS if self.shares else 0.0,
            "desired_shares": self.desired,
            "shares": self.shares,
            "sold": self.sold,
            "unresolved_shares": self.position,
            "fills": self.fills,
            "orders": self.order_count,
            "rejections": self.rejected,
            "side": self.side,
            "first_fill": self.first,
            "last_exit": self.last_exit,
            "trigger": self.trigger,
            "exit_reason": self.reason,
            "entry_volume": self.entry_vol,
            "exit_volume": self.exit_vol,
            "end_cash": RESERVE + self.net,
        }
