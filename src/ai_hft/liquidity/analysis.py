"""Reconcile existing checkpoints and estimate matched-sample liquidity and economics."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ai_hft.liquidity import replay, router, tape
from ai_hft.liquidity.tape import CFG, CONFIG, NS, OLD, OUT, PRIVATE, file_signature, inputs, tasks

TABLE = OUT / "tables"
POLICIES = {p.name: p for p in router.policies()}


def export(name, df):
    TABLE.mkdir(exist_ok=True, parents=True)
    df.to_csv(TABLE / f"{name}.csv", index=False, float_format="%.10g")
    return df


def blocks(n, seed=CFG["seed"]):
    b = CFG["block_sessions"]
    starts = np.random.default_rng(seed).integers(n, size=(CFG["bootstrap_reps"], (n + b - 1) // b))
    return ((starts[:, :, None] + np.arange(b)) % n).reshape(len(starts), -1)[:, :n]


def audit_fills(f, row, policy):
    """Independent signed cash, inventory, borrow and per-child fee checks."""
    q = f.signed_entry_qty.to_numpy(dtype=int)
    inv = q.cumsum()
    entry = q > 0
    direction = row["side"]
    if f.empty:
        assert row["shares"] == 0
        return
    assert (inv == f.inventory).all() and (inv >= 0).all() and inv.max() <= row["desired"]
    assert (
        row["shares"] == q[entry].sum()
        and row["sold"] == -q[~entry].sum()
        and inv[-1] == row["unresolved"]
    )
    assert np.all(f.arrival - f.decision == policy.latency_ms * 1_000_000)
    assert (f.observed <= f.arrival).all() and np.all(
        f.decision.to_numpy()[1:] >= f.arrival.to_numpy()[:-1]
    )
    assert (
        (f.loc[entry, "decision"] < row["trigger_ns"]).all() if row["trigger_ns"] else entry.all()
    )
    assert (f.loc[~entry, "decision"] >= row["trigger_ns"]).all()
    np.testing.assert_allclose(f.commission, np.maximum(0.35, np.abs(q) * 0.008), rtol=0, atol=1e-8)
    if row["unresolved"]:
        raise ValueError("Open inventory invalidates realized-performance reporting")
    # FIFO share-time integral via matching cumulative entry and exit quantities.
    buy_end = np.cumsum(q[entry])
    sell_end = np.cumsum(-q[~entry])
    edges = np.union1d(np.r_[0, buy_end], sell_end)
    ei = buy_end.searchsorted(edges[1:])
    xi = sell_end.searchsorted(edges[1:])
    t = f.arrival.to_numpy()
    px = f.price.to_numpy()
    borrow = (
        (
            np.diff(edges)
            * px[entry][ei]
            * ((t[~entry][xi] - t[entry][ei]) / NS)
            * 0.1
            / (365.25 * 86400)
        ).sum()
        if direction < 0
        else 0.0
    )
    cash = -direction * np.dot(q, px) - f.commission.sum() - borrow
    gross = -direction * np.dot(q, f.mid)
    np.testing.assert_allclose(
        [
            cash,
            gross,
            borrow,
            row["gross"] - row["spread"] - row["slippage"] - row["fees"] - borrow,
        ],
        [row["net"], row["gross"], row["borrow"], row["net"]],
        rtol=0,
        atol=2e-6,
    )


def impact_unit(f, vol, sigma):
    """Incremental square-root cash overlay for both legs at Y=1."""
    if not np.isfinite(vol):
        return np.nan
    total = 0.0
    for _, leg in f.groupby(f.signed_entry_qty.gt(0)):
        q = leg.signed_entry_qty.abs().to_numpy()
        c = q.cumsum()
        total += leg.mid.to_numpy() @ (c**1.5 - (c - q) ** 1.5)
    return total * sigma / np.sqrt(vol)


def collect():
    forecast = pd.read_csv(OLD / "lagged_forecasts.csv").set_index("date")
    rows = []
    windows = []
    profiles = []
    bridges = []
    signals = []
    events = children = 0
    for date, feature in tasks():
        ep, base, orders = inputs(date, feature)
        obs = json.loads((PRIVATE / "observations" / f"{date}.json").read_text())
        bundle = json.loads((PRIVATE / "replay" / f"{date}.json").read_text())
        assert obs["date"] == bundle["date"] == date
        assert obs["signature"] == [
            file_signature(tape.__file__, CONFIG, base),
            ep.stat().st_size,
            ep.stat().st_mtime_ns,
            orders.stat().st_mtime_ns,
        ]
        assert bundle["signature"] == [
            file_signature(
                replay.__file__,
                router.__file__,
                CONFIG,
                base,
                OLD / "ioc_checkpoints" / f"{date}.json",
                feature,
            ),
            ep.stat().st_size,
            ep.stat().st_mtime_ns,
        ]
        f = pd.read_parquet(PRIVATE / "replay" / f"{date}.parquet")
        events += obs["events"]
        windows.extend({"date": date, **r} for r in obs["windows"])
        profiles.extend({"date": date, **r} for r in obs["profile"])
        vol, sigma = forecast.loc[date, ["venue_volume_forecast", "daily_rv_forecast"]]
        if not obs["signal"]:
            assert not bundle["rows"] and f.empty
            rows.extend(
                {
                    "date": date,
                    "name": name,
                    "signal": 0,
                    "rth_seconds": len(obs["profile"]) * 900,
                    "net": 0.0,
                    "impact_unit": 0.0 if np.isfinite(vol) else np.nan,
                }
                for name in POLICIES
            )
            continue
        assert {r["name"] for r in bundle["rows"]} == set(POLICIES) and len(bundle["rows"]) == len(
            POLICIES
        )
        assert len(f) == sum(r["children"] for r in bundle["rows"])
        children += len(f)
        bridges.append({"date": date, **bundle["legacy"]})
        sg = json.loads(base.read_text())["signal"]
        frame = pd.read_parquet(feature, columns=["nvda_mid", "nvda_spread_bps", "nvda_volume"])
        t = pd.Timestamp(sg["decision_ts"])
        m0 = frame.loc[t, "nvda_mid"]
        mt = frame.loc[t + pd.Timedelta(seconds=1800), "nvda_mid"]
        for delay in [0, 1, 5, 15, 30, 60, 180, 300, 600, 900, 1200, 1500, 1800]:
            md = frame.loc[t + pd.Timedelta(seconds=delay), "nvda_mid"]
            signals.append(
                {
                    "date": date,
                    "delay": delay,
                    "signed_remaining_bps": sg["side"] * (mt - md) / m0 * 1e4,
                }
            )
        grouped = {n: g for n, g in f.groupby("policy", sort=False)}
        for row in bundle["rows"]:
            name = row["name"]
            g = grouped.get(name, f.iloc[:0])
            audit_fills(g, row, POLICIES[name])
            rows.append(
                {
                    **row,
                    "date": date,
                    "impact_unit": impact_unit(g, vol, sigma),
                    "rth_seconds": len(frame) + 1,
                }
            )
    daily = pd.DataFrame(rows)
    assert len(daily) == 163 * len(POLICIES) and not daily.duplicated(["name", "date"]).any()
    # Each silent day was explicitly identified by the original signal ledger above.
    no_signal = daily.signal.eq(0)
    numeric = daily.select_dtypes("number").columns.difference(["impact_unit", "rth_seconds"])
    daily.loc[no_signal, numeric] = 0.0
    assert daily.unresolved.eq(0).all() and not daily.net.isna().any()
    return (
        daily,
        pd.DataFrame(windows),
        pd.DataFrame(profiles),
        pd.DataFrame(bridges),
        pd.DataFrame(signals),
        {
            "event_records": events,
            "child_fills": children,
            "sessions": 163,
            "signals": 120,
            "policies": len(POLICIES),
        },
    )


def liquidity(w, p):
    p["fraction"] = p.shares / p.groupby("date").shares.transform("sum")
    export(
        "intraday_profile",
        p.groupby("minute")
        .agg(
            sessions=("date", "size"),
            median_shares=("shares", "median"),
            median_dollars=("dollars", "median"),
            mean_share_of_day=("fraction", "mean"),
        )
        .reset_index(),
    )
    day = p.groupby("date")[["shares", "dollars", "prints"]].sum()
    export(
        "session_volume",
        day.describe(percentiles=[0.1, 0.5, 0.9]).rename_axis("statistic").reset_index(),
    )
    for col in [
        "depth",
        "adds",
        "drops",
        "median_run_ms",
        "added_shares",
        "updates",
        "adds_after_print_ms",
        "add_action",
    ]:
        w["exec_" + col] = np.where(w.side.eq(1), w["ask_" + col], w["bid_" + col])
    w["bucket"] = np.where(w.phase.str.startswith("archived"), "actual", w.seconds.astype(str))
    w["prints_per_sec"] = w.prints / w.seconds
    w["updates_per_sec"] = w.exec_updates / w.seconds
    w["adds_per_sec"] = w.exec_adds / w.seconds
    w["book_msgs_per_sec"] = w.book_messages / w.seconds
    cols = [
        "seconds",
        "shares",
        "dollars",
        "spread_bps",
        "bid_depth",
        "ask_depth",
        "exec_depth",
        "exec_median_run_ms",
        "exec_added_shares",
        "adds_per_sec",
        "prints_per_sec",
        "updates_per_sec",
        "book_msgs_per_sec",
        "rv_bps",
        "valid_time_fraction",
    ]
    summary = w.groupby(["phase", "bucket"])[cols].median().reset_index()
    export("window_liquidity", summary)
    fixed = w[w.phase.isin(["entry", "exit"])].copy()
    parts = []
    for target in CFG["order_dollars"]:
        # Infinite ratios denote a positive order and zero prints. Retain them in ranks.
        d = fixed[["date", "phase", "seconds", "side", "shares"]].copy()
        d["target_usd"] = target
        d["required_shares"] = np.ceil(target / fixed.ref_mid)
        d["participation_pct"] = 100 * d.required_shares / d.shares
        parts.append(d)
    orders = pd.concat(parts, ignore_index=True)
    orders.to_parquet(PRIVATE / "order_vs_volume.parquet", index=False)
    w.to_parquet(PRIVATE / "signal_windows.parquet", index=False)
    metric = []
    for key, g in orders.groupby(["phase", "seconds", "target_usd"]):
        r = g.participation_pct.to_numpy()
        a, b, c = np.quantile(r, [0.1, 0.5, 0.9])
        metric.append(
            dict(zip(["phase", "seconds", "target_usd"], key, strict=True))
            | {
                "signals": len(g),
                "zero_print_windows": int((g.shares == 0).sum()),
                "p10_pct": a,
                "median_pct": b,
                "p90_pct": c,
                "count_le_5pct": int((r <= 5).sum()),
            }
        )
    order_table = export("order_vs_window_volume", pd.DataFrame(metric))
    entry = w.query("phase=='entry' and seconds==300")
    cmp = w[w.phase.isin(["pre_confirmation", "entry", "exit"]) & w.seconds.eq(300)]
    export(
        "microstructure_by_side",
        cmp.groupby(["phase", "side"])
        .agg(
            signals=("date", "size"),
            shares=("shares", "median"),
            spread_bps=("spread_bps", "median"),
            depth=("exec_depth", "median"),
            adds_per_sec=("adds_per_sec", "median"),
            median_run_ms=("exec_median_run_ms", "median"),
            adds=("exec_adds", "sum"),
            on_add_action=("exec_add_action", "sum"),
            near_print=("exec_adds_after_print_ms", "sum"),
        )
        .reset_index(),
    )
    export(
        "liquidity_rank_correlations",
        entry[["rv_bps", "shares", "spread_bps", "exec_depth", "adds_per_sec"]]
        .corr(method="spearman")
        .rename_axis("variable")
        .reset_index(),
    )
    return order_table


def analyze(d, w, bridge, signals):
    d.to_parquet(PRIVATE / "daily_analysis.parquet", index=False)
    records = []
    impact = []
    capital = []
    trajectories = []
    registry = []
    for name, g in d.groupby("name", sort=False):
        g = g.sort_values("date")
        a = g[g.shares > 0]
        n = len(g)
        idx = blocks(n)
        net = g.net.sum()
        dollars = g.entry.sum()
        run = g.net.cumsum().to_numpy()
        dd = np.min(run - np.maximum.accumulate(np.r_[0, run])[1:])
        lower, upper = np.quantile(g.net.to_numpy()[idx].mean(1), [0.025, 0.975])
        rho_in = a.shares / a.entry_volume
        rho_out = a.sold / a.exit_volume
        costs = g[["fees", "borrow", "spread", "slippage"]].sum()
        record = {
            "name": name,
            "sessions": n,
            "round_trips": len(a),
            "net": net,
            "gross_mid": g.gross.sum(),
            "cost": costs.sum(),
            **costs.to_dict(),
            "gross_effective": net + costs.fees + costs.borrow,
            "target_mean": a.desired_dollars.mean(),
            "entry_mean": a.entry.mean(),
            "entry_median": a.entry.median(),
            "completion": g.shares.sum() / g.desired.sum(),
            "entry_ge_1p9m": a.entry.ge(1.9e6).sum(),
            "entry_ge_2m": a.entry.ge(2e6).sum(),
            "mean_shares": a.shares.mean(),
            "turnover": dollars + g.exit.sum(),
            "peak_exposure": g.peak.max(),
            "time_weighted_exposure": g.exposure_seconds.sum() / g.rth_seconds.sum(),
            "missing_exposure_seconds": a.missing_mark_seconds.sum(),
            "fees_children": g.children.sum(),
            "entry_delay_weighted_s": np.average(a.weighted_entry_delay, weights=a.shares),
            "exit_seconds_mean": a.exit_seconds.mean(),
            "entry_part_median_pct": 100 * rho_in.median(),
            "exit_part_median_pct": 100 * rho_out.median(),
            "exit_part_p90_pct": 100 * rho_out.quantile(0.9),
            "break_even_rt_bps": net / dollars * 1e4,
            "break_even_rt_dollars_per_share": net / g.shares.sum(),
            "break_even_per_side_dollars_per_share": net / (2 * g.shares.sum()),
            "hurdle_daily_ci_low": lower,
            "hurdle_daily_ci_high": upper,
            "daily_sharpe": g.net.mean() / g.net.std() * np.sqrt(252),
            "drawdown_usd": dd,
            "net_without_best5": net - g.net.nlargest(5).sum(),
            "win_fraction": (a.net > 0).mean(),
            "net_apr_sep": g[g.date < "2026-10"].net.sum(),
            "net_oct_nov": g[g.date >= "2026-10"].net.sum(),
        }
        records.append(record)
        common = g[g.impact_unit.notna()]
        ystar = common.net.sum() / common.impact_unit.sum()
        for y in [0, 0.25, 0.5, 1]:
            x = common.net - y * common.impact_unit
            ci = np.quantile(x.to_numpy()[blocks(len(x))].mean(1), [0.025, 0.975])
            impact.append(
                {
                    "name": name,
                    "model": "daily_sqrt",
                    "coef": y,
                    "sessions": len(x),
                    "pre_impact_net": common.net.sum(),
                    "impact": (y * common.impact_unit).sum(),
                    "net": x.sum(),
                    "break_even_coefficient": ystar,
                    "daily_low": ci[0],
                    "daily_high": ci[1],
                }
            )
        # Price reserve proportional to sqrt(actual leg participation); retrospective stress only.
        unit = (a.entry * np.sqrt(rho_in) + a.exit * np.sqrt(rho_out)).sum() / 10000
        for k in [5, 10, 25, 50]:
            stress = (a.entry * np.sqrt(rho_in) + a.exit * np.sqrt(rho_out)) * k / 10000
            x = g.set_index("date").net.sub(
                pd.Series(stress.to_numpy(), index=a.date), fill_value=0
            )
            ci = np.quantile(x.to_numpy()[idx].mean(1), [0.025, 0.975])
            threshold = (net / (record["turnover"] * k / 10000)) ** 2 if net > 0 else 0.0
            impact.append(
                {
                    "name": name,
                    "model": "window_participation",
                    "coef": k,
                    "sessions": len(g),
                    "pre_impact_net": net,
                    "impact": unit * k,
                    "net": x.sum(),
                    "break_even_coefficient": net / unit,
                    "uniform_leg_break_even_part_pct": 100 * threshold,
                    "daily_low": ci[0],
                    "daily_high": ci[1],
                }
            )
        for c in [2e6, 2.5e6, 3e6, 5e6, 25e6]:
            capital.append(
                {
                    "name": name,
                    "capital": c,
                    "net_return_pct": net / c * 100,
                    "max_daily_drawdown_pct": dd / c * 100,
                    "peak_inventory_pct": 100 * g.peak.max() / c,
                    "stress_reserve_usd": g.peak.max() * 1.05 - dd,
                    "covers_peak_plus_5pct_gap_and_drawdown": c >= g.peak.max() * 1.05 - dd,
                    "three_pct_hurdle_usd": c * 0.03 * n / 252,
                    "after_hurdle": net - c * 0.03 * n / 252,
                }
            )
        for h in CFG["horizons_seconds"]:
            trajectories.append(
                {
                    "name": name,
                    "seconds": h,
                    "fraction_target": g[f"filled_{h}s"].sum() / g.desired.sum(),
                    "mean_signal_ref_dollars": (
                        a[f"filled_{h}s"] * a.desired_dollars / a.desired
                    ).mean(),
                }
            )
        registry.append(
            {
                "parameters": POLICIES[name].record(),
                "result": record,
                "period": "2026-04-01 through 2026-11-20",
                "status": "exploratory historical sensitivity",
                "milestone": CFG["milestone"],
            }
        )
    summary = export("execution_comparison", pd.DataFrame(records))
    export("impact_break_even", pd.DataFrame(impact))
    export("capital_efficiency", pd.DataFrame(capital))
    export("cumulative_fills", pd.DataFrame(trajectories))
    (OUT / "experiment_registry.jsonl").write_text(
        "".join(json.dumps(r, default=lambda v: v.item(), allow_nan=False) + "\n" for r in registry)
    )
    export(
        "legacy_directional_bridge",
        bridge.agg(
            {
                "entry_notional": "mean",
                "net_pnl": "sum",
                "completed_trades": "sum",
                "fees": "sum",
                "unresolved_shares": "sum",
            }
        )
        .rename("value")
        .rename_axis("metric")
        .reset_index(),
    )
    m = d.pivot(index="date", columns="name", values="net").sort_index()
    idx = blocks(len(m))
    draws = m.to_numpy()[idx].mean(axis=1)
    se = draws.std(axis=0)
    critical = np.quantile(np.max(np.abs((draws - m.mean().to_numpy()) / se), axis=1), 0.95)
    export(
        "simultaneous_uncertainty",
        pd.DataFrame(
            {
                "name": m.columns,
                "daily_mean": m.mean().to_numpy(),
                "joint_low": m.mean().to_numpy() - critical * se,
                "joint_high": m.mean().to_numpy() + critical * se,
                "critical": critical,
            }
        ),
    )
    paired = []
    for base, changed in [
        ("grid_two_side", "grid_event_depth"),
        ("grid_sampled", "grid_event_depth"),
        ("grid_event_depth", "grid_500ms"),
        ("grid_500ms", "event_uncapped"),
        ("event_persistent", "event_front"),
        ("event_front", "event_full_renewal"),
        ("event_front", "event_10min"),
        ("event_front", "exit_pov10"),
        ("event_front", "entry_batch44"),
    ]:
        b = d[d.name == base].set_index("date").sort_index()
        z = d[d.name == changed].set_index("date").sort_index()
        v = (z.entry - b.entry).to_numpy()
        active = b.signal.to_numpy()
        dl, dh = np.quantile(v[idx].sum(1) / active[idx].sum(1), [0.025, 0.975])
        pnl = (z.net - b.net).to_numpy()
        pl, ph = np.quantile(pnl[idx].mean(1), [0.025, 0.975])
        paired.append(
            {
                "base": base,
                "changed": changed,
                "mean_entry_delta": v.sum() / active.sum(),
                "entry_low": dl,
                "entry_high": dh,
                "net_delta": pnl.sum(),
                "daily_net_low": pl,
                "daily_net_high": ph,
            }
        )
    export("paired_contrasts", pd.DataFrame(paired))
    ref = d[d.name == "event_front"]
    cost_bps = 1e4 * (ref.gross.sum() - ref.net.sum()) / ref.entry.sum()
    s = signals.groupby("delay").signed_remaining_bps.agg(["size", "mean", "median"]).reset_index()
    s["after_reference_cost_bps"] = s["mean"] - cost_bps
    export("fixed_exit_decay", s)
    sub = d[d.signal.eq(1)].merge(
        w.query("phase=='entry' and seconds==300")[
            ["date", "rv_bps", "shares", "spread_bps"]
        ].rename(columns={"shares": "observed_volume"}),
        on="date",
    )
    for c in ["rv_bps", "observed_volume", "spread_bps"]:
        # Regime labels describe the already-realized entry window; never used to route.
        sub[c + "_half"] = np.where(sub[c] <= sub[c].median(), "low", "high")
    groups = []
    for kind, series in [
        ("month", sub.date.str[:7]),
        ("direction", sub.side),
        ("exit_reason", sub.reason),
        *[(c, sub[c + "_half"]) for c in ["rv_bps", "observed_volume", "spread_bps"]],
    ]:
        t = (
            sub.assign(group=series)
            .groupby(["name", "group"])
            .agg(
                trades=("net", "size"),
                net=("net", "sum"),
                mean_entry=("entry", "mean"),
                exit_seconds=("exit_seconds", "mean"),
            )
            .reset_index()
        )
        groups.append(t.assign(dimension=kind))
    export("subgroups", pd.concat(groups, ignore_index=True))
    return summary
