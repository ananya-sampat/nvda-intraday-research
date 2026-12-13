"""Conservative sampled-BBO parent execution, explicit depletion and accounting.

This is a transparent MBP-1 counterfactual, not a matching-engine reconstruction.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ai_hft.institutional.data import risk_quantity


@dataclass
class VisibleLiquidity:
    """Remember depletion by side and price, including returns to an old price."""

    fraction: float = 0.25

    def __post_init__(self):
        self.levels: dict[tuple[int, float], tuple[float, float, int]] = {}

    def available(self, side: int, price: float, size: float, observed_ns: int) -> int:
        if not np.isfinite(price) or not np.isfinite(size) or size < 0:
            return 0
        key = (side, round(float(price), 6))
        if key not in self.levels:
            credit = self.fraction * size
        else:
            previous_size, credit, previous_observation = self.levels[key]
            if observed_ns < previous_observation:
                raise ValueError("Noncausal quote order")
            if observed_ns > previous_observation:
                credit += self.fraction * max(0, size - previous_size)
            credit = min(credit, self.fraction * size)
        self.levels[key] = (size, credit, observed_ns)
        return max(0, math.floor(credit + 1e-10))

    def consume(self, side: int, price: float, quantity: int):
        key = (side, round(float(price), 6))
        size, credit, stamp = self.levels[key]
        if quantity < 0 or quantity > credit + 1e-9:
            raise ValueError("Insufficient unconsumed displayed credit")
        self.levels[key] = (size, credit - quantity, stamp)


def commission_increment(
    quantity: int, previous_quantity: int, rate: float, minimum: float, mode: str
) -> float:
    if quantity <= 0:
        return 0.0
    if mode == "child":
        return max(quantity * rate, minimum)
    if mode != "parent":
        raise ValueError("Unknown commission convention")
    previous = max(previous_quantity * rate, minimum) if previous_quantity else 0.0
    return max((previous_quantity + quantity) * rate, minimum) - previous


def release_fraction(elapsed: float, duration: int, schedule: str) -> float:
    u = np.clip((elapsed + 1) / duration, 0.0, 1.0)
    if schedule in {"twap", "pov"}:
        return float(u)
    if schedule == "frontloaded":
        return float(1 - np.sinh(2 * (1 - u)) / np.sinh(2))
    raise ValueError("Unknown execution schedule")


def execute_parent(
    frame: pd.DataFrame,
    quotes: pd.DataFrame,
    signal: pd.Series,
    sigma: pd.Series,
    original: dict,
    policy: dict,
    scale: float,
    day: str,
) -> tuple[dict, list[dict]]:
    """Only current decision features and already observable arrival books are read.

    A child instruction uses current known volume/quotes; its fill may use a book
    at 500ms arrival. Future endpoint prices are used solely AFTER replay for a
    clearly labeled fixed-clock implementation-shortfall benchmark.
    """
    capital = original["risk"]["capital"] * scale
    initial = {
        "date": day,
        "method": policy["name"],
        "scale": scale,
        "allocated_capital": capital,
        "desired_shares": 0,
        "submitted_shares": 0,
        "unique_submitted_shares": 0,
        "executed_shares": 0,
        "unfilled_target_shares": 0,
        "net_pnl": 0.0,
        "gross_pnl": 0.0,
        "fill_gross_pnl": 0.0,
        "spread_cost": 0.0,
        "slippage": 0.0,
        "fees": 0.0,
        "borrow_cost": 0.0,
        "turnover": 0.0,
        "entry_notional": 0.0,
        "peak_notional": 0.0,
        "mean_deployed_notional": 0.0,
        "completed_trades": 0,
        "unresolved_shares": 0,
        "entry_children": 0,
        "exit_children": 0,
        "entry_rejections": 0,
        "exit_rejections": 0,
        "entry_duration_seconds": 0.0,
        "exit_duration_seconds": 0.0,
        "holding_seconds": 0.0,
        "intraday_mark_drawdown": 0.0,
        "minimum_mark_pnl": 0.0,
        "benchmark_pnl": 0.0,
        "opportunity_cost": 0.0,
        "delay_path_shortfall": 0.0,
        "implementation_shortfall": 0.0,
        "status": "no_signal",
        "exit_reason": "",
        "direction": 0,
    }
    active = signal.dropna()
    if active.empty:
        return initial, []
    decision = active.index[0]
    start = frame.index.get_loc(decision)
    direction = int(active.iloc[0])
    mid = frame.nvda_mid.to_numpy(float)
    desired = risk_quantity(mid[start], float(sigma.iloc[start]), scale, original)
    initial.update(desired_shares=desired, unfilled_target_shares=desired, direction=direction)
    if desired < 1 or frame.nvda_spread_bps.iloc[start] > original["risk"]["max_spread_bps"]:
        return {**initial, "status": "risk_or_initial_spread_reject"}, []
    price_bid = quotes.bid.to_numpy(float)
    price_ask = quotes.ask.to_numpy(float)
    depth_bid = quotes.bid_size.to_numpy(float)
    depth_ask = quotes.ask_size.to_numpy(float)
    qmid = (price_bid + price_ask) / 2
    time = frame.index.as_unit("ns").asi8
    arrival = quotes.arrival.array.as_unit("ns").asi8
    observed = quotes.quote_observed.array.as_unit("ns").asi8
    marks_bid = frame.nvda_bid.to_numpy(float)
    marks_ask = frame.nvda_ask.to_numpy(float)
    spreads = frame.nvda_spread_bps.to_numpy(float)
    volume = np.nan_to_num(frame.nvda_volume.to_numpy(float)).cumsum()
    book = VisibleLiquidity(original["execution"]["depth_fraction"])
    entry_qty = exit_qty = inventory = 0
    cash = capital
    gross = fees = spread = slip = borrow = turnover = 0.0
    first_fill = last_entry = first_exit = last_exit = None
    reference_mid = np.nan
    exit_intent = False
    reason = ""
    entry_times = []
    exit_times = []
    lots = deque()
    fills = []
    peak_notional = deployed_sum = 0.0
    mark_peak = capital
    worst_dd = 0.0
    min_mark = 0.0
    cutoff = time[-1] - original["risk"]["liquidation_seconds"] * 1_000_000_000
    deadline = time[start] + policy["entry_seconds"] * 1_000_000_000
    scale_exposure = original["risk"]["exposure"] * scale
    duration = original["strategy"]["horizon_seconds"]
    # No entry after this signal's parent is canceled or liquidation begins.
    for i in range(start, len(frame)):
        now = time[i]
        if inventory:
            mark = marks_bid[i] if direction > 0 else marks_ask[i]
            if np.isfinite(mark):
                equity = cash + direction * inventory * mark
                mark_peak = max(mark_peak, equity)
                worst_dd = min(worst_dd, equity / mark_peak - 1)
                min_mark = min(min_mark, equity - capital)
            if np.isfinite(mid[i]):
                deployed_sum += inventory * mid[i]
                peak_notional = max(peak_notional, inventory * mid[i])
            change = direction * (mid[i] / reference_mid - 1) if np.isfinite(mid[i]) else 0.0
            if not exit_intent:
                if change <= -original["risk"]["stop_bps"] / 10000:
                    exit_intent = True
                    reason = "stop"
                elif change >= original["risk"]["target_bps"] / 10000:
                    exit_intent = True
                    reason = "target"
                elif now - first_fill >= duration * 1_000_000_000:
                    exit_intent = True
                    reason = "time"
                elif now >= cutoff:
                    exit_intent = True
                    reason = "session"
        if exit_intent and not inventory:
            break
        if now >= deadline and not inventory:
            break
        entering = not exit_intent and now < deadline and entry_qty < desired
        exiting = exit_intent and inventory > 0
        if not (entering or exiting):
            continue
        if arrival[i] >= time[-1] + 1_000_000_000:
            continue
        order_side = direction if entering else -direction
        quote = price_ask[i] if order_side > 0 else price_bid[i]
        depth = depth_ask[i] if order_side > 0 else depth_bid[i]
        if not np.isfinite(quote) or not np.isfinite(depth):
            initial["entry_rejections" if entering else "exit_rejections"] += 1
            continue
        assert observed[i] <= arrival[i] and arrival[i] >= now + 500_000_000
        liquidity = book.available(order_side, quote, depth, int(observed[i]))
        if entering:
            if not np.isfinite(spreads[i]) or spreads[i] > original["risk"]["max_spread_bps"]:
                continue
            elapsed = (now - time[start]) / 1e9
            if policy["schedule"] == "pov":
                released = int(
                    np.floor(policy.get("participation", 0.01) * max(0, volume[i] - volume[start]))
                )
            else:
                released = int(
                    np.floor(
                        desired
                        * release_fraction(elapsed, policy["entry_seconds"], policy["schedule"])
                    )
                )
            request = min(desired - entry_qty, max(0, released - entry_qty))
            exposure_room = max(0, int(np.floor(scale_exposure / mid[i])) - inventory)
            request = min(request, exposure_room)
        else:
            request = inventory
        if request < 1:
            continue
        initial["submitted_shares"] += request if entering else 0
        if entering:
            initial["unique_submitted_shares"] = max(
                initial["unique_submitted_shares"], entry_qty + request
            )
        quantity = min(request, liquidity)
        if quantity < 1:
            initial["entry_rejections" if entering else "exit_rejections"] += 1
            continue
        book.consume(order_side, quote, quantity)
        fill_price = quote * (1 + order_side * original["execution"]["slippage_bps"] / 10000)
        commission = commission_increment(
            quantity,
            entry_qty if entering else exit_qty,
            original["execution"]["fee_per_share"],
            original["execution"]["minimum_order_fee"],
            policy["fee_mode"],
        )
        cash -= order_side * quantity * fill_price + commission
        gross -= order_side * quantity * qmid[i]
        fees += commission
        spread += quantity * abs(quote - qmid[i])
        slip += quantity * abs(fill_price - quote)
        turnover += quantity * fill_price
        if entering:
            inventory += quantity
            entry_qty += quantity
            entry_times.append(int(arrival[i]))
            last_entry = int(arrival[i])
            if first_fill is None:
                first_fill = int(arrival[i])
                reference_mid = qmid[i]
            lots.append([quantity, fill_price, int(arrival[i])])
            initial["entry_children"] += 1
            initial["entry_notional"] += quantity * fill_price
        else:
            inventory -= quantity
            exit_qty += quantity
            exit_times.append(int(arrival[i]))
            last_exit = int(arrival[i])
            if first_exit is None:
                first_exit = int(arrival[i])
            remaining = quantity
            while remaining:
                lot = lots[0]
                matched = min(remaining, lot[0])
                if direction < 0:
                    charge = (
                        matched
                        * lot[1]
                        * original["execution"]["short_borrow_annual"]
                        * ((arrival[i] - lot[2]) / 1e9)
                        / (365.25 * 86400)
                    )
                    borrow += charge
                    cash -= charge
                lot[0] -= matched
                remaining -= matched
                if lot[0] == 0:
                    lots.popleft()
            initial["exit_children"] += 1
        fills.append(
            {
                "date": day,
                "method": policy["name"],
                "scale": scale,
                "parent_direction": direction,
                "leg": "entry" if entering else "exit",
                "decision_ns": int(now),
                "fill_ns": int(arrival[i]),
                "quote_observed_ns": int(observed[i]),
                "side": order_side,
                "shares": quantity,
                "price": fill_price,
                "mid": qmid[i],
                "quoted_price": quote,
                "fee": commission,
                "inventory": inventory,
                "cash": cash,
            }
        )
        equity = cash + direction * inventory * qmid[i]
        mark_peak = max(mark_peak, equity)
        worst_dd = min(worst_dd, equity / mark_peak - 1)
        min_mark = min(min_mark, equity - capital)
        if entry_qty and inventory == 0 and exit_intent:
            break
    initial.update(
        executed_shares=entry_qty,
        unfilled_target_shares=desired - entry_qty,
        unresolved_shares=direction * inventory,
        completed_trades=int(entry_qty > 0 and inventory == 0),
        gross_pnl=float(gross) if inventory == 0 else np.nan,
        fill_gross_pnl=float(gross - spread - slip) if inventory == 0 else np.nan,
        net_pnl=float(cash - capital) if inventory == 0 else np.nan,
        fees=fees,
        spread_cost=spread,
        slippage=slip,
        borrow_cost=borrow,
        turnover=turnover,
        peak_notional=peak_notional,
        mean_deployed_notional=deployed_sum / len(frame),
        holding_seconds=(last_exit - first_fill) / 1e9
        if last_exit is not None and first_fill is not None
        else 0.0,
        entry_duration_seconds=(last_entry - first_fill) / 1e9 if last_entry is not None else 0.0,
        exit_duration_seconds=(last_exit - first_exit) / 1e9 if last_exit is not None else 0.0,
        intraday_mark_drawdown=worst_dd,
        minimum_mark_pnl=min_mark,
        exit_reason=reason,
        status="unresolved" if inventory else "completed" if entry_qty else "unfilled",
    )
    # A fixed-clock, ex-post valuation benchmark, never an input to signal/fills.
    benchmark_position = min(start + duration, len(frame) - 1)
    benchmark_move = direction * (mid[benchmark_position] - mid[start])
    if np.isfinite(benchmark_move) and inventory == 0:
        initial["benchmark_pnl"] = desired * benchmark_move
        initial["opportunity_cost"] = (desired - entry_qty) * benchmark_move
        initial["delay_path_shortfall"] = entry_qty * benchmark_move - gross
        initial["implementation_shortfall"] = initial["benchmark_pnl"] - initial["net_pnl"]
        assert np.isclose(
            initial["implementation_shortfall"],
            initial["opportunity_cost"]
            + initial["delay_path_shortfall"]
            + fees
            + spread
            + slip
            + borrow,
            atol=1e-6,
        )
    if inventory == 0:
        assert np.isclose(gross - spread - slip - fees - borrow, initial["net_pnl"], atol=1e-6)
        assert entry_qty == exit_qty
    return initial, fills
