"""Read-only comparison against the protected research archive.

Accepts a local directory. No vendor access or private outputs. Sealed
observations stop on 2026-12-11. Abort on date or accounting mismatches.
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "results/evidence"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def equal(a, b, tol=2e-4):
    if not np.allclose(a, b, atol=tol, rtol=0, equal_nan=False):
        raise ValueError("Protected aggregate differs from reconstruction")


def check_index(idx, n, start, end):
    need(
        len(idx) == n
        and idx.is_unique
        and idx.is_monotonic_increasing
        and idx[0] == start
        and idx[-1] == end,
        "Unexpected study calendar",
    )


def blocks(n, seed, size=5, draws=3000):
    rng = np.random.default_rng(seed)
    start = rng.integers(n, size=(draws, (n + size - 1) // size))
    return ((start[:, :, None] + np.arange(size)) % n).reshape(draws, -1)[:, :n]


def verify_forward(root):
    panel = pd.read_csv(root / "forward-validation/daily_pnl.csv")
    checks = pd.read_csv(EVIDENCE / "forward_inference.csv")
    loss = pd.read_csv(EVIDENCE / "losses.csv").set_index("strategy")
    check_index(pd.Index(sorted(panel.date.unique())), 14, "2026-11-23", "2026-12-11")
    need(
        len(panel) == 14 * 4 and not panel.duplicated(["date", "strategy"]).any(),
        "Incomplete panel",
    )
    fields = ["gross_pnl", "net_pnl", "costs", "y05_pnl", "k25_pnl", "traded"]
    labels = [
        "gross_pnl",
        "net_pnl",
        "modeled_costs_usd",
        "impact_y05_pnl",
        "impact_k25_pnl",
        "trades",
    ]
    equal(panel.groupby("strategy")[fields].sum().loc[loss.index], loss[labels])
    ix = blocks(14, 120626)
    for row in checks.itertuples():
        x = panel.pivot(index="date", columns="strategy", values=row.metric).sort_index()
        name, base = row.comparison.split("-")
        values = (x[name] - x[base]).to_numpy()
        means = values[ix].mean(axis=1)
        tail = min((means <= 0).sum(), (means >= 0).sum())
        p = min(1, 2 * (tail + 1) / (len(means) + 1))
        equal(
            [values.mean(), *np.quantile(means, [0.025, 0.975]), p],
            [row.mean_daily_difference, row.ci95_low, row.ci95_high, row.two_sided_p],
        )
    s = checks.sort_values("two_sided_p")
    equal((s.two_sided_p * np.arange(9, 0, -1)).cummax().clip(upper=1), s.holm_p_9, 1e-8)
    return len(checks)


def verify_timing(root, *, sensitivity=None):
    # Binary round-trip matters for a machine-scale duplicate comparison.
    y = pd.read_csv(
        root / "optimal-stopping/private/daily_net_pnl.csv", float_precision="round_trip"
    ).set_index("date")
    check_index(y.index, 93, "2026-08-03", "2026-12-11")
    reg = pd.read_csv(root / "regime-conditioned/private_daily_pnl.csv").set_index("date")
    need(reg.index.equals(y.index), "Different regime and timing dates")
    common = pd.read_csv(EVIDENCE / "common.csv").set_index("strategy")
    for name, row in common.iterrows():
        pnl = y[name] if name in y else reg[name + "_net"]
        equal(pnl.sum(), row.net_pnl_usd)
        if name != "cash":
            equal(np.sqrt(252) * pnl.mean() / pnl.std(ddof=1), row.daily_sharpe)
            equity = np.r_[0, pnl.cumsum()]
            equal((equity - np.maximum.accumulate(equity)).min(), row.max_drawdown_usd)
    a = pd.read_csv(EVIDENCE / "timing_inference.csv").set_index("strategy")
    cfg = json.loads((ROOT / "configs/optimal-stopping/frozen.json").read_text())["inference"]
    ix = blocks(93, cfg["seed"], cfg["session_block_length"], cfg["bootstrap_draws"])
    diff = y.drop(columns="orb_5min_archived").sub(y.orb_5min_archived, axis=0)
    need(list(a.index) == list(diff.columns) and len(a) == 23, "Changed contrast family")
    vals = diff.to_numpy()
    # Use the original per-draw order of summation, including the duplicate ORB replay.
    mean = vals.mean(axis=0)
    boot = np.array([vals[ids].mean(axis=0) for ids in ix])
    se = boot.std(ddof=1, axis=0)
    z = (boot - mean) / np.where(se > 0, se, 1.0)
    max_z = np.abs(z).max(axis=1)
    q = np.quantile(max_z, 0.95)
    observed = np.abs(np.divide(mean, se, out=np.zeros_like(mean), where=se > 0))
    p = (1 + (max_z[:, None] >= observed).sum(axis=0)) / (len(boot) + 1)
    equal(
        np.c_[mean, np.quantile(boot, [0.025, 0.975], axis=0).T, mean - q * se, mean + q * se, p],
        a[
            [
                "mean_paired_difference_usd",
                "pointwise_ci_low",
                "pointwise_ci_high",
                "simultaneous_ci_low",
                "simultaneous_ci_high",
                "max_t_adjusted_p",
            ]
        ],
    )
    # A simulated replica differs from the archived ORB by a few floating-point
    # units. Keep it in the original test, then omit only that known replica.
    duplicate = diff.columns.get_loc("orb_5min_matched_hold")
    need(np.max(np.abs(vals[:, duplicate])) < 1e-8, "The replay is no longer a replica")
    if sensitivity is not None:
        active = np.delete(np.arange(len(a)), duplicate)
        zalt = np.abs(z[:, active]).max(axis=1)
        alt = np.quantile(zalt, 0.95)
        for i in active:
            sensitivity.append(
                {
                    "strategy": diff.columns[i],
                    "family_size": len(active),
                    "lower": mean[i] - alt * se[i],
                    "upper": mean[i] + alt * se[i],
                    "adjusted_p": (1 + (zalt >= observed[i]).sum()) / (len(zalt) + 1),
                }
            )
    return y


def borrow_fifo(sign, qty, price, arrival):
    if sign > 0:
        return 0.0
    lots = deque()
    total = 0.0
    for n, f, t in zip(qty, price, arrival, strict=True):
        if n > 0:
            lots.append([n, f, t])
        while n < 0:
            remaining, opened, when = lots[0]
            size = min(remaining, -n)
            total += size * opened * (t - when) * 0.10 / (1e9 * 365.25 * 86400)
            n += size
            if remaining == size:
                lots.popleft()
            else:
                lots[0][0] -= size
    need(not lots, "Outstanding short inventory")
    return total


def verify_fills(root, daily):
    path = root / "optimal-stopping/private"
    orders = pd.read_parquet(path / "session_replays.parquet")
    # The historical runner emits explicit zero-size, zero-cash rows for abstentions.
    idle = orders[orders.shares.eq(0)]
    need(
        idle.desired.eq(0).all()
        and idle.net.eq(0).all()
        and idle.gross.eq(0).all()
        and idle.sold.isna().all()
        and idle.unresolved.isna().all(),
        "Unexpected idle row",
    )
    complete = orders.pivot(index="date", columns="strategy", values="net")
    need(
        len(complete) == 66
        and complete.notna().all().all()
        and set(complete.index) == set(daily.index[daily.orb_5min_archived.ne(0)]),
        "Unexpected timing opportunity calendar",
    )
    for name, col in complete.items():
        equal(col.reindex(daily.index, fill_value=0), daily[name])
    orders = orders[orders.shares.ne(0)]
    need(
        set(orders.date) <= set(daily.index)
        and orders.unresolved.eq(0).all()
        and orders.shares.eq(orders.sold).all()
        and orders.shares.le(orders.desired).all(),
        "Unresolved or oversized trade",
    )
    orders = orders.set_index(["strategy", "date"])
    need(orders.index.is_unique, "Duplicate replay")
    equal(orders.gross - orders.spread - orders.slippage - orders.fees - orders.borrow, orders.net)
    fills = pd.read_parquet(path / "child_fills.parquet")
    need(
        (fills.arrival - fills.decision).eq(500_000_000).all()
        and fills.observed.le(fills.arrival).all(),
        "Noncausal or mistimed fill",
    )
    groups = fills.groupby(["strategy", "date"], sort=False)
    need(groups.ngroups == orders.shares.gt(0).sum(), "Missing child group")
    for key, g in groups:
        order = orders.loc[key]
        need(
            g.arrival.is_monotonic_increasing and order.signal_ns <= g.decision.min(),
            "Order before signal or fills out of order",
        )
        qty = g.signed_entry_qty.to_numpy()
        price = g.price.to_numpy()
        inv = qty.cumsum()
        need(
            np.array_equal(inv, g.inventory)
            and inv.min() >= 0
            and inv[-1] == 0
            and qty[qty > 0].sum() == order.shares,
            "Inventory conservation",
        )
        signed = order.side * qty
        gross = -signed @ g.mid.to_numpy()
        fees = np.maximum(0.35, 0.008 * np.abs(qty))
        equal(fees, g.commission)
        borrow = borrow_fifo(order.side, qty, price, g.arrival.to_numpy())
        cash = -signed @ price - fees.sum() - borrow
        equal([gross, fees.sum(), borrow, cash], [order.gross, order.fees, order.borrow, order.net])
    return len(fills), groups.ngroups


def verify_history(root):
    b = pd.read_csv(ROOT / "results/alpha/tables/benchmarks.csv").set_index("policy")
    d = pd.read_csv(root / "institutional/private/baseline_daily.csv").set_index("date")
    t = pd.read_csv(root / "institutional/private/baseline_trades.csv")
    check_index(d.index, 163, "2026-04-01", "2026-11-20")
    need(d.unresolved_shares.eq(0).all() and set(t.date) <= set(d.index), "IOC dates")
    equal(t.gross_pnl - t.spread_cost - t.slippage - t.fees - t.borrow_cost, t.net_pnl)
    equal(t.groupby("date").net_pnl.sum().reindex(d.index, fill_value=0), d.net_pnl)
    fields = ["trades", "gross", "net", "mean_entry"]
    equal(
        [len(t), t.gross_pnl.sum(), t.net_pnl.sum(), t.entry_notional.mean()],
        b.loc["small_ioc", fields],
    )
    tape = pd.read_parquet(root / "liquidity/private/daily_analysis.parquet")
    for name in ["event_front", "event_10min"]:
        g = tape[tape.name == name].sort_values("date").set_index("date")
        need(d.index.equals(g.index) and g.unresolved.eq(0).all(), "Liquidation or index failure")
        u = g[g.shares > 0]
        equal([len(u), g.gross.sum(), g.net.sum(), u.entry.mean()], b.loc[name, fields])
        equal(g.gross - g.fees - g.borrow - g.spread - g.slippage, g.net)
        equal((g.net - 0.5 * g.impact_unit).sum(), b.loc[name, "y05"])
        charge = 0.0025 * (
            u.entry * np.sqrt(u.shares / u.entry_volume) + u.exit * np.sqrt(u.sold / u.exit_volume)
        )
        equal(g.net.sum() - charge.sum(), b.loc[name, "k25"])
    return len(d)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    root = parser.parse_args().archive.resolve() / "results"
    sessions = verify_history(root)
    forward = verify_forward(root)
    sensitivity = []
    daily = verify_timing(root, sensitivity=sensitivity)
    table = pd.read_csv(EVIDENCE / "precision_check.csv")
    check = pd.DataFrame(sensitivity)
    need(table.strategy.equals(check.strategy), "Different sensitivity policies")
    equal(table.iloc[:, 1:], check.iloc[:, 1:], 1e-8)
    fills, groups = verify_fills(root, daily)
    print(
        f"{sessions} early dates, {forward} forward contrasts, {daily.shape[1] - 1} "
        f"timing contrasts, {fills} timing child fills in {groups} completed trades reconciled."
    )


if __name__ == "__main__":
    main()
