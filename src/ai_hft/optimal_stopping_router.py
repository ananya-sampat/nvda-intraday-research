"""Optimal-stopping router variant; default mechanics mirror the frozen router.

Only ``simulate`` adds optional fixed-deadline and continuation-exit hooks. The
baseline router remains byte-for-byte unchanged for earlier research audits.
Regression tests compare default behavior between the two implementations.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd

from ai_hft.institutional.execution import commission_increment
from ai_hft.liquidity.tape import NS


@dataclass(frozen=True)
class Policy:
    name: str
    clock: str = "event"
    step_ms: int = 500
    latency_ms: int = 500
    freshness_ms: int = 2000
    replenish: float = 0.5
    sampled: bool = False
    two_sides: bool = False
    target: float = 2_000_000
    duration: int = 300
    schedule: str = "front"
    pov: float = 0.05
    delay: int = 0
    min_request: int = 1
    exit_pov: float = 0
    collar_bps: float = 2

    def record(self):
        return asdict(self)


def policies():
    ref = Policy("event_front")
    grid = replace(ref, name="grid_event_depth", clock="grid", step_ms=1000, pov=1.0)
    return [
        grid,
        replace(grid, name="grid_sampled", sampled=True),
        replace(grid, name="grid_two_side", two_sides=True),
        replace(grid, name="grid_500ms", step_ms=500),
        replace(grid, name="event_uncapped", clock="event", step_ms=500),
        ref,
        replace(ref, name="event_persistent", replenish=0),
        replace(ref, name="event_full_renewal", replenish=1),
        replace(ref, name="event_100ms", latency_ms=100),
        replace(ref, name="event_1000ms", latency_ms=1000),
        replace(ref, name="event_age100", freshness_ms=100),
        replace(ref, name="event_touch_limit", collar_bps=0),
        replace(ref, name="event_pov1", pov=0.01, schedule="pov"),
        replace(ref, name="event_twap", schedule="twap"),
        replace(ref, name="event_adaptive", schedule="adaptive"),
        replace(ref, name="event_10min", duration=600),
        replace(ref, name="entry_batch44", min_request=44),
        replace(ref, name="small_batch44", target=100_000, min_request=44),
        replace(ref, name="exit_pov10", exit_pov=0.10),
        replace(ref, name="delay30", delay=30),
        replace(ref, name="delay120", delay=120),
        replace(ref, name="delay300", delay=300),
        *[
            replace(ref, name=f"target_{int(x / 1000)}k", target=x)
            for x in [100_000, 500_000, 1_000_000, 5_000_000]
        ],
    ]


def removals(book, indices=None):
    """Sum same-price displayed reductions by side/price; ignore unobserved price transitions."""
    result = {}
    for side, label in [(1, "ask"), (-1, "bid")]:
        p = book[label]
        d = book[label + "_size"]
        valid = book["valid"]
        if indices is not None:
            p, d, valid = p[indices], d[indices], valid[indices]
        same = (p[1:] == p[:-1]) & valid[1:] & valid[:-1]
        lost = np.r_[0, np.where(same, np.maximum(0, d[:-1].astype(float) - d[1:]), 0)]
        result[side] = pd.Series(lost).groupby(p, sort=False).cumsum().to_numpy()
    return result


def remaining_credit(depth, retired, ledger, key, renewal, fraction=0.25):
    debit, previous = ledger.get(key, (0.0, retired))
    if retired + 1e-9 < previous:
        raise ValueError("Book evidence moved backward")
    debit = max(0.0, debit - renewal * fraction * (retired - previous))
    return max(0, int(np.floor(fraction * depth - debit + 1e-9))), debit


def clock_grid(start, end, policy, changes):
    spacing = max(policy.step_ms, policy.latency_ms) * 1_000_000
    if policy.clock == "grid":
        return np.arange(start, end, spacing, dtype=np.int64)
    times = [start]
    while True:
        pos = changes.searchsorted(times[-1] + spacing)
        if pos >= len(changes) or changes[pos] >= end:
            break
        times.append(changes[pos])
    return np.asarray(times, dtype=np.int64)


def project(book, volume, policy, start, end, changes, losses):
    decisions = clock_grid(start, end - policy.latency_ms * 1_000_000, policy, changes)
    arrivals = decisions + policy.latency_ms * 1_000_000
    t = book["t"]
    k = t.searchsorted(decisions, "right") - 1
    a = t.searchsorted(arrivals, "right") - 1
    if len(k) == 0 or min(k) < 0 or (np.diff(decisions) < policy.latency_ms * 1e6).any():
        raise ValueError("Clock lacks prior book or overlaps outstanding instructions")
    if policy.sampled:
        retired = removals(book, a)
    else:
        retired = {side: arr[a] for side, arr in losses.items()}
    good = book["valid"][k] & ((decisions - book["ex"][k]) <= policy.freshness_ms * 1e6)
    fill_ok = book["valid"][a] & ((arrivals - book["ex"][a]) <= policy.freshness_ms * 1e6)
    tt, cv = volume
    traded = cv[tt.searchsorted(decisions, "right")] - cv[tt.searchsorted(start, "right")]
    return decisions, arrivals, k, a, retired, good, fill_ok, traded


def simulate(
    book,
    volume,
    projection,
    bars,
    policy,
    signal,
    direction,
    risk_qty,
    close,
    *,
    holding_deadline_ns=None,
    continuation_exit: Callable[[int, float, int, float, float], bool] | None = None,
):
    """Single parent. Risk monitored at the frozen second closes. In-flight children may fill."""
    times, arrivals, k, a, losses, known, at_arrival, traded = projection
    bar_t, bar_mid = bars
    origin = (book["ask"][k[0]] + book["bid"][k[0]]) / 2
    desired = min(risk_qty, int(policy.target / origin))
    first = last_entry = trigger = first_exit = last = 0
    actual = inventory = sold = 0
    cash = fees = spread = slip = borrow = gross = entry_value = exit_value = 0.0
    attempts = rejects = children = 0
    fills = []
    lots = deque()
    book_debt = {}
    stop_reference = 0.0
    reason = "unfilled"
    risk_idx = bar_t.searchsorted(signal)
    participation_budget = 0.0
    old_volume = 0.0
    start = signal + policy.delay * NS
    deadline = start + policy.duration * NS
    for i, now in enumerate(times):
        if inventory and not trigger:
            while risk_idx < len(bar_t) and bar_t[risk_idx] <= now:
                mark = bar_mid[risk_idx]
                t = bar_t[risk_idx]
                risk_idx += 1
                if t < first:
                    continue
                move = direction * (mark / stop_reference - 1)
                if (
                    move <= -0.008
                    or move >= 0.016
                    or (holding_deadline_ns is not None and t >= holding_deadline_ns)
                    or t - first >= 1800 * NS
                    or t >= close - 91 * NS
                ):
                    trigger = int(t)
                    reason = (
                        "stop"
                        if move <= -0.008
                        else "target"
                        if move >= 0.016
                        else "fixed_deadline"
                        if holding_deadline_ns is not None and t >= holding_deadline_ns
                        else "time"
                        if t - first >= 1800 * NS
                        else "close"
                    )
                    break
                if (
                    continuation_exit is not None
                    and t - first >= 300 * NS
                    and continuation_exit(
                        int(t), float(mark), direction, stop_reference, (t - first) / NS
                    )
                ):
                    trigger = int(t)
                    reason = "continuation"
                    break
        if not inventory and (trigger or now >= deadline):
            break
        entering = not trigger
        j = k[i]
        delay_volume = traded[i] - old_volume
        old_volume = traded[i]
        known_spread = (
            (book["ask"][j] - book["bid"][j]) / ((book["ask"][j] + book["bid"][j]) / 2) * 10000
        )
        if now >= start and known[i]:
            rate = policy.pov * (0.5 if policy.schedule == "adaptive" and known_spread > 1 else 1)
            participation_budget += delay_volume * rate
        if entering and (arrivals[i] >= deadline or now < start or actual >= desired):
            continue
        if not known[i] or (entering and known_spread > 8):
            continue
        sign = direction if entering else -direction
        label = "ask" if sign > 0 else "bid"
        px = book[label][j]
        bound = px * (1 + sign * policy.collar_bps / 10000)
        depth = book[label + "_size"][j]
        if policy.two_sides:
            depth = min(depth, book["bid_size"][j], book["ask_size"][j])
        if entering:
            u = min(1.0, ((now - start) / NS + policy.step_ms / 1000) / policy.duration)
            frac = (
                1
                if policy.schedule == "pov"
                else u
                if policy.schedule == "twap"
                else 1 - np.sinh(2 * (1 - u)) / np.sinh(2)
            )
            released = min(desired, int(desired * frac), int(participation_budget))
            room = max(
                0,
                int(10_000_000 / (book["ask"][j] * (1 + policy.collar_bps / 10000) * 1.0001))
                - inventory,
            )
            request = min(released - actual, room, int(0.25 * depth))
            if request < policy.min_request and deadline - now > 5 * NS:
                continue
        else:
            request = min(inventory, int(0.25 * depth))
            if policy.exit_pov and now - trigger < 300 * NS:
                tape_t, cumulative = volume
                available_volume = (
                    cumulative[tape_t.searchsorted(now, "right")]
                    - cumulative[tape_t.searchsorted(trigger, "right")]
                )
                request = min(request, int(policy.exit_pov * available_volume) - sold)
        if request <= 0:
            continue
        attempts += 1
        n = a[i]
        quote = book[label][n]
        if not at_arrival[i] or sign * (quote - bound) > 1e-9:
            rejects += 1
            continue
        key = (sign, quote)
        evidence = losses[sign][i]
        credit, debit = remaining_credit(
            book[label + "_size"][n], evidence, book_debt, key, policy.replenish
        )
        q = min(request, credit)
        if q == 0:
            rejects += 1
            continue
        book_debt[key] = (debit + q, evidence)
        mid = (book["bid"][n] + book["ask"][n]) / 2
        cost = commission_increment(q, 0, 0.008, 0.35, "child")
        price = quote * (1 + sign * 0.0001)
        fill = int(arrivals[i])
        assert book["t"][j] <= now <= fill and book["t"][n] <= fill < close
        fees += cost
        slip += q * abs(price - quote)
        spread += q * abs(quote - mid)
        gross -= sign * q * mid
        cash -= sign * q * price + cost
        if entering:
            if not first:
                first = fill
                stop_reference = mid
                risk_idx = bar_t.searchsorted(first)
            inventory += q
            actual += q
            entry_value += q * price
            last_entry = fill
            lots.append([q, price, fill])
        else:
            if not first_exit:
                first_exit = fill
            sold += q
            inventory -= q
            exit_value += q * price
            amount = q
            while amount:
                lot = lots[0]
                match = min(amount, lot[0])
                if direction < 0:
                    charge = match * lot[1] * 0.10 * (fill - lot[2]) / NS / (365.25 * 86400)
                    cash -= charge
                    borrow += charge
                lot[0] -= match
                amount -= match
                if lot[0] == 0:
                    lots.popleft()
        assert 0 <= inventory <= actual <= desired
        children += 1
        fills.append(
            (fill, now, int(book["t"][n]), q if entering else -q, mid, price, inventory, cost)
        )
        last = fill
        if trigger and not inventory:
            break
    flat = inventory == 0
    if flat:
        assert actual == sold and abs(cash - (gross - spread - slip - fees - borrow)) < 1e-5
    tt, cv = volume

    def tape_volume(t0, t1):
        return (
            cv[tt.searchsorted(t1, "right")] - cv[tt.searchsorted(t0, "right")] if t1 >= t0 else 0
        )

    missing_mark_seconds = 0.0
    hold_value = peak = avg_entry_delay = 0.0
    if fills:
        f = np.array([row[0] for row in fills], dtype=np.int64)
        inv = np.array([row[6] for row in fills])
        # Right-continuous inventory and most recent midpoint at each observation/fill.
        event_t = np.union1d(f, bar_t[(bar_t >= first) & (bar_t <= last)])
        ix = f.searchsorted(event_t, "right") - 1
        bar_idx = bar_t.searchsorted(event_t, "right") - 1
        m = np.where(event_t == f[ix], np.array([row[4] for row in fills])[ix], bar_mid[bar_idx])
        exposure = inv[ix] * m
        missing_mark_seconds = np.sum(np.diff(event_t)[~np.isfinite(exposure[:-1])]) / NS
        peak = float(np.nanmax(exposure))
        hold_value = float(np.nansum(np.diff(event_t) / NS * exposure[:-1]))
        avg_entry_delay = sum((r[0] - signal) / NS * r[3] for r in fills if r[3] > 0) / actual
    return {
        "desired": desired,
        "desired_dollars": desired * origin,
        "signal_ns": int(signal),
        "trigger_ns": int(trigger),
        "missing_mark_seconds": missing_mark_seconds,
        "shares": actual,
        "sold": sold,
        "unresolved": inventory,
        "signal": 1,
        "net": cash if flat else None,
        "gross": gross if flat else None,
        "fees": fees,
        "spread": spread,
        "slippage": slip,
        "borrow": borrow,
        "entry": entry_value,
        "exit": exit_value,
        "peak": peak,
        "exposure_seconds": hold_value,
        "entry_seconds": (last_entry - signal) / NS if actual else 0,
        "weighted_entry_delay": avg_entry_delay,
        "exit_seconds": (last - trigger) / NS if trigger else 0,
        "entry_volume": tape_volume(signal, last_entry),
        "exit_volume": tape_volume(trigger, last) if trigger else 0,
        "reason": reason,
        "side": direction,
        "children": children,
        "attempts": attempts,
        "rejections": rejects,
        "inflight_after_stop": sum(r[3] > 0 and r[0] >= trigger for r in fills) if trigger else 0,
    }, fills
