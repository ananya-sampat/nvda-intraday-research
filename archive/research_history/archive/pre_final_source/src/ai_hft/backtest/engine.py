"""Causal single-position simulation with full-size marketable fills or rejection."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pandas as pd

from ai_hft.backtest.execution import Execution, ns
from ai_hft.backtest.portfolio import Portfolio
from ai_hft.strategy.risk import Risk
from ai_hft.strategy.signals import estimated_cost


def simulate(
    frame: pd.DataFrame,
    quotes: pd.DataFrame,
    edge: pd.Series,
    day: str,
    horizon: int,
    execution: Execution,
    risk: Risk,
    *,
    candidate: pd.Series | None = None,
    signal_exits: bool = True,
    net_edge: bool = False,
    trace: list[dict] | None = None,
    direction_only: bool = False,
) -> tuple[list[dict], dict]:
    """Trade one session and return completed trades and explicit unresolved exposure."""
    if not frame.index.equals(quotes.index) or not frame.index.equals(edge.index):
        raise ValueError("Decisions, signed expected edges, and execution grid must align.")
    if horizon < 1 or frame.empty:
        raise ValueError("Expected a positive holding horizon and a nonempty session.")
    portfolio = Portfolio(risk.capital)
    time = ns(frame.index)
    fills = ns(quotes["observed"])
    arrival = ns(quotes["arrival"])
    bid, ask, bid_size, ask_size = (
        quotes[column].to_numpy()
        for column in (
            "bid",
            "ask",
            "bid_size",
            "ask_size",
        )
    )
    mid = frame["crwv_mid"].to_numpy()
    spread = frame["crwv_spread_bps"].to_numpy()
    rv = frame["crwv_rv_60s"].to_numpy()
    regime = frame["crwv_volatility_percentile"].to_numpy()
    displayed = frame[["crwv_bid_size", "crwv_ask_size"]].min(axis=1).to_numpy()
    edge_values = edge.to_numpy()
    cost = estimated_cost(frame, execution.fee_per_share, execution.slippage_bps).to_numpy()
    forecast = np.isfinite(edge_values)
    proposed = (
        forecast
        if candidate is None
        else candidate.reindex(frame.index).fillna(False).to_numpy(bool)
    )
    if net_edge and signal_exits:
        raise ValueError("Net forecasts require stop, target, time and session exits.")
    margin = risk.edge_margin_bps * (1 + np.nan_to_num(regime))
    cost_pass = (np.abs(edge_values) > 0) if direction_only else np.abs(edge_values) > margin + (0 if net_edge else cost)
    quote_pass = np.isfinite(displayed) & (spread <= risk.max_spread_bps)
    sized_book = displayed * execution.depth_fraction >= 1
    liquid = quote_pass & sized_book
    audit = Counter(
        candidates=int(proposed.sum()),
        forecast_rejected=int((proposed & ~forecast).sum()),
        cost_rejected=int((forecast & np.isfinite(cost) & ~cost_pass).sum()),
        liquidity_rejected=int((forecast & (~np.isfinite(cost) | (cost_pass & ~liquid))).sum()),
    )
    usable = forecast & cost_pass & liquid & np.isfinite(cost)
    eligible_rows = np.flatnonzero(usable)
    first = int(eligible_rows[0]) if eligible_rows.size else len(time)
    last = int(eligible_rows[-1]) if eligible_rows.size else -1
    second = 1_000_000_000
    cutoff = time[-1] - risk.liquidation_seconds * second
    delay_resolution = execution.max_wait_ms * 1_000_000
    trades: list[dict] = []
    rejects = 0
    pending_until = 0
    entry: dict = {}
    exit_intent = ""

    def record(i: int, disposition: str, order: str = "entry", **details: float) -> None:
        if trace is not None:
            trace.append(
                {"decision_ns": int(time[i]), "order": order, "disposition": disposition, **details}
            )

    if trace is not None:
        for i in np.flatnonzero(proposed & ~usable):
            reason = (
                "forecast_rejected"
                if not forecast[i]
                else "cost_rejected"
                if np.isfinite(cost[i]) and not cost_pass[i]
                else "liquidity_rejected"
            )
            record(i, reason)

    for i in range(first, len(time)):
        if i > last and not portfolio.inventory:
            break
        now = time[i]
        if now < pending_until:
            audit["pending_rejected"] += int(usable[i])
            if usable[i]:
                record(i, "pending_rejected")
            continue
        active = portfolio.inventory
        if not active:
            if not usable[i]:
                continue
            side = 1 if edge_values[i] > 0 else -1
            if (
                not np.isfinite(rv[i])
                or now < time[0] + risk.entry_open_seconds * second
                or now + horizon * second >= cutoff
                or portfolio.cash - risk.capital <= -risk.daily_loss
                or (side < 0 and not execution.short_allowed)
            ):
                audit["risk_rejected"] += 1
                record(i, "risk_rejected")
                continue
            risk_distance = max(risk.stop_bps / 10_000, rv[i] * math.sqrt(horizon / 60))
            shares = math.floor(
                min(
                    risk.max_shares,
                    risk.exposure / mid[i],
                    risk.risk_per_trade / (mid[i] * risk_distance),
                    displayed[i] * execution.depth_fraction,
                )
            )
            if shares < 1:
                audit["risk_rejected"] += 1
                record(i, "risk_rejected")
                continue
        else:
            audit["position_rejected"] += int(usable[i])
            if usable[i]:
                record(i, "position_rejected")
            side = -1 if active > 0 else 1
            shares = abs(active)
            move = -side * (mid[i] / entry["quote_mid"] - 1) * 10_000
            if not exit_intent:
                if now >= cutoff:
                    exit_intent = "session"
                elif move <= -risk.stop_bps:
                    exit_intent = "stop"
                elif move >= risk.target_bps:
                    exit_intent = "target"
                elif now - entry["fill_ns"] >= horizon * second:
                    exit_intent = "time"
                elif signal_exits and np.isfinite(edge_values[i]) and (-side * edge_values[i] < 0):
                    exit_intent = "signal_reversal"
                elif (
                    signal_exits
                    and now - entry["fill_ns"] >= 5 * second
                    and np.isfinite(edge_values[i])
                    and -side * edge_values[i] < cost[i]
                ):
                    exit_intent = "edge_below_cost"
            if not exit_intent:
                continue
        capacity = ask_size[i] if side > 0 else bid_size[i]
        quoted = ask[i] if side > 0 else bid[i]
        if (
            not np.isfinite(quoted)
            or not np.isfinite(capacity)
            or shares > capacity * execution.depth_fraction
        ):
            pending_until = arrival[i] + delay_resolution
            rejects += 1
            record(
                i,
                "arrival_depth_rejected"
                if np.isfinite(quoted) and np.isfinite(capacity)
                else "arrival_quote_rejected",
                "exit" if active else "entry",
                shares=shares,
            )
            audit["exit_order_rejected" if active else "entry_order_rejected"] += 1
            continue
        quote_mid = (bid[i] + ask[i]) / 2
        price = quoted * (1 + side * execution.slippage_bps / 10_000)
        fee = max(shares * execution.fee_per_share, execution.minimum_order_fee)
        portfolio.fill(side * shares, price, fee)
        record(
            i,
            "filled",
            "exit" if active else "entry",
            shares=shares,
            quote_price=float(quoted),
            price=float(price),
            fill_ns=int(fills[i]),
        )
        pending_until = fills[i] + 1
        if not active:
            audit["entries"] += 1
            entry = {
                "date": day,
                "side": side,
                "shares": shares,
                "decision_ns": int(now),
                "fill_ns": int(fills[i]),
                "price": price,
                "quote_mid": quote_mid,
                "quoted_price": quoted,
                "fee": fee,
                "expected_edge_bps": edge_values[i],
                "volatility_percentile": regime[i],
                "entry_rv": rv[i],
            }
            continue
        borrow = (shares * entry["price"] * execution.short_borrow_annual
                  * (fills[i]-entry["fill_ns"]) / (365.25*86400*second)) if entry["side"] < 0 else 0.0
        portfolio.cash -= borrow
        gross = -side * shares * (quote_mid - entry["quote_mid"])
        spread_cost = shares * (
            abs(entry["quoted_price"] - entry["quote_mid"]) + abs(quoted - quote_mid)
        )
        slip = shares * (abs(entry["price"] - entry["quoted_price"]) + abs(price - quoted))
        trade = {
            **entry,
            "exit_decision_ns": int(now),
            "exit_fill_ns": int(fills[i]),
            "exit_price": price,
            "exit_reason": exit_intent,
            "gross_pnl": gross,
            "net_pnl": -side * shares * (price - entry["price"]) - fee - entry["fee"] - borrow,
            "borrow_cost": borrow,
            "spread_cost": spread_cost,
            "slippage": slip,
            "fees": fee + entry["fee"],
            "turnover": shares * (entry["price"] + price),
            "holding_seconds": (fills[i] - entry["fill_ns"]) / second,
        }
        trades.append(trade)
        exit_intent = ""
    unresolved = portfolio.inventory
    last_mark = mid[np.flatnonzero(np.isfinite(mid))[-1]] if np.isfinite(mid).any() else 0
    daily = {
        "date": day,
        **{
            key: audit[key]
            for key in (
                "candidates",
                "forecast_rejected",
                "cost_rejected",
                "liquidity_rejected",
                "pending_rejected",
                "risk_rejected",
                "position_rejected",
                "entry_order_rejected",
                "exit_order_rejected",
                "entries",
            )
        },
        "completed_trades": len(trades),
        "rejected_orders": rejects,
        "unresolved_shares": unresolved,
        "net_pnl": np.nan if unresolved else portfolio.cash - risk.capital,
        "unresolved_mark_pnl": portfolio.equity(last_mark) - risk.capital if unresolved else 0,
        "session_nvda_rv": np.sqrt(frame["nvda_ret_1s"].pow(2).sum(min_count=1)),
    }
    return trades, daily
