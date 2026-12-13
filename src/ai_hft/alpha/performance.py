"""Aggregate signed, mutually exclusive orders. Idle sessions remain in daily risk estimates."""

import numpy as np
import pandas as pd

from ai_hft.alpha.evaluation import (
    EST,
    MODELS,
    UNIVERSE,
    metrics,
    pnl_days,
)
from ai_hft.alpha.features import CFG
from ai_hft.alpha.sample import STRESSES, TICKET, materialize

RESEARCH_PERIODS = ("full", "dev", "aug_sep", "oct_nov", "late")


def reportable(name, period):
    return name not in MODELS or period in {"late", "aug_sep", "oct_nov"}


def overall(study):
    out = []
    for period, days in study.periods().items():
        sample = study.fills[study.fills.date.isin(days)]
        for name in UNIVERSE:
            if reportable(name, period):
                row = metrics(sample[sample.strategy.eq(name)], days, study.sample(days))
                out.append({"period": period, "strategy": name, **row})
    return pd.DataFrame(out)


def panel_days(study, dates, field="y05", names=UNIVERSE):
    if field in {"y05", "y1"} and list(dates) != study.sample(dates):
        raise ValueError("Dates with no valid lagged impact forecasts")
    if set(names).intersection(MODELS) and min(dates) < EST["evaluation_start"]:
        raise ValueError("No forecasts in the development sample")
    return pd.DataFrame(
        {n: pnl_days(study.fills[study.fills.strategy.eq(n)], dates, field) for n in names}
    )


def sensitivity(study, performance):
    """Freeze the 2m-trained selection before changing execution, access or requested size."""
    out = []
    for contract in STRESSES:
        for size in CFG["sizes"] if contract == "base" else [TICKET]:
            if size == TICKET and contract == "base":
                for row in performance.loc[performance.period.isin(["full", "late"])].to_dict(
                    "records"
                ):
                    if row["strategy"] not in {"ten_minute", "cash"}:
                        out.append({"contract": contract, "request": size, **row})
                continue
            simulated = materialize(study.orders, study.tape, size, contract)
            for period in ("full", "late"):
                dates = study.periods()[period]
                g = simulated[simulated.date.isin(dates)]
                for name in UNIVERSE:
                    if (
                        not reportable(name, period)
                        or name in {"cash", "ten_minute"}
                        or (size != TICKET and name == "risk_budget")
                    ):
                        continue
                    out.append(
                        {
                            "period": period,
                            "strategy": name,
                            "contract": contract,
                            "request": size,
                            **metrics(g[g.strategy.eq(name)], dates, study.sample(dates)),
                        }
                    )
    return pd.DataFrame(out)


def contribution(g):
    """Conditional totals with explicit support. No zero imputation before impact history."""
    dated = g[g.y05.notna()]
    return {
        "signals": len(g),
        "trades": int(g.shares.gt(0).sum()),
        "mean_entry": g.entry.mean(),
        "entry": g.entry.sum(),
        "gross": g.gross.sum(),
        "net": g.net.sum(),
        "cost": (g.gross - g.net).sum(),
        "y05": dated.y05.sum() if len(dated) or not len(g) else np.nan,
        "y05_n": len(dated),
        "k25": g.k25.sum(skipna=False),
        "breakeven_bp": 1e4 * g.net.sum() / g.entry.sum() if g.entry.sum() > 0 else np.nan,
        "net_median": g.net.median(),
        "loss_p10": g.net.quantile(0.1),
        "gain_p90": g.net.quantile(0.9),
        "win_rate": g.net.gt(0).mean(),
        "stops": g.reason.eq("stop").sum(),
        "targets": g.reason.eq("target").sum(),
        "timeouts": g.reason.eq("time").sum(),
        "w_delay": g.weighted_entry_delay.mean(),
        "liquidation_s": g.exit_seconds.mean(),
        "entry_pov": g.shares.sum() / g.entry_volume.sum() if g.entry_volume.sum() > 0 else np.nan,
        "exit_pov": g.sold.sum() / g.exit_volume.sum() if g.exit_volume.sum() > 0 else np.nan,
        "holding_proxy_s": (
            (g.trigger_ns - g.signal_ns) / 1e9 + g.exit_seconds - g.weighted_entry_delay
        ).mean(),
        "turnover": (g.entry + g.exit).sum(),
        "peak": g.peak.max() if len(g) else 0.0,
        "entry_shortfall": g.entry_shortfall.sum(),
        "exit_shortfall": g.exit_shortfall.sum(),
    }


def months_and_sides(study):
    months = []
    sides = []
    periods = study.periods()
    for strategy in UNIVERSE:
        g = study.fills[study.fills.strategy.eq(strategy)]
        for period in ("full", "late"):
            if not reportable(strategy, period):
                continue
            x = g[g.date.isin(periods[period])]
            for direction in (1, -1):
                sides.append(
                    {
                        "strategy": strategy,
                        "period": period,
                        "direction": direction,
                        **contribution(x[x.side.eq(direction)]),
                    }
                )
        for month in sorted({d[:7] for d in study.days}):
            dates = [d for d in study.days if d.startswith(month)]
            if strategy in MODELS and dates[0] < EST["evaluation_start"]:
                continue
            x = g[g.date.isin(dates)]
            for label, z in [("both", x), ("long", x[x.side == 1]), ("short", x[x.side == -1])]:
                months.append(
                    {
                        "strategy": strategy,
                        "month": month,
                        "side": label,
                        "sessions": len(dates),
                        "impact_sessions": len(study.sample(dates)),
                        **contribution(z),
                    }
                )
    return pd.DataFrame(months), pd.DataFrame(sides)


def accounting(study):
    rows = []
    for period in ("full", "late"):
        x = study.fills[study.fills.date.isin(study.periods()[period])]
        for name, g in x.groupby("strategy"):
            if not reportable(name, period):
                continue
            for label, h in [("both", g), ("short", g[g.side < 0]), ("long", g[g.side > 0])]:
                if h.empty:
                    continue
                cols = [
                    "fixed_gross",
                    "exit_path",
                    "decision_gross",
                    "timing_cost",
                    "gross",
                    "entry_shortfall",
                    "exit_shortfall",
                    "unfilled_mark",
                    "net_shortfall",
                    "fees",
                    "borrow",
                    "spread",
                    "slippage",
                    "net",
                ]
                sums = h[cols].sum(skipna=False)
                np.testing.assert_allclose(
                    sums.fixed_gross
                    + sums.exit_path
                    - sums.timing_cost
                    - sums.spread
                    - sums.slippage
                    - sums.fees
                    - sums.borrow,
                    sums.net,
                    atol=1e-4,
                )
                rows.append(
                    {
                        "strategy": name,
                        "period": period,
                        "side": label,
                        "trades": len(h),
                        "target": h.desired_dollars.sum(),
                        "executed": h.entry.sum(),
                        **sums.to_dict(),
                        "weighted_delay_s": h.weighted_entry_delay.mean(),
                        "unwind_s": h.exit_seconds.mean(),
                        "signed_mark_bp": (h.fixed_gross / (h.shares * h.mid) * 1e4).mean(),
                        "entry_to_endpoint_bp": h.fixed_bp.mean(),
                        "entry_to_delayed_endpoint_bp": h.post_weighted_bp.mean(),
                        "entry_to_last_plus_30_bp": h.post_last_bp.mean(),
                    }
                )
    return pd.DataFrame(rows)


def allocations(study):
    """Reserves are comparisons on fixed inventory paths, never suggested broker margin."""
    rows = []
    for period in ("full", "late"):
        dates = study.periods()[period]
        x = study.fills[study.fills.date.isin(dates)]
        for name, g in x.groupby("strategy"):
            if not reportable(name, period):
                continue
            dates_y = study.sample(dates)
            y = pnl_days(g, dates_y, "y05")
            trail = np.r_[0.0, y.cumsum()]
            dd = (np.maximum.accumulate(trail) - trail).max()
            peak = g.peak.max()
            twa = g.exposure_seconds.sum() / (23400 * len(dates))
            # Realized drawdown + observed peak is an ex-post reserve diagnostic only.
            for policy, reserve in [
                ("proportional", 25e6),
                ("cash_buffer", EST["reference_capital"]),
                ("peak_plus_drawdown", peak + dd),
            ]:
                rows.append(
                    {
                        "period": period,
                        "strategy": name,
                        "reserve_rule": policy,
                        "reserve": reserve,
                        "peak": peak,
                        "average_entry": g.entry.mean(),
                        "twa": twa,
                        "unmarked_s": g.missing_mark_seconds.sum(),
                        "y05_dd": dd,
                        "y05_max_daily_loss": max(-y.min(), 0),
                        "stop_reference_dollars": 0.008 * peak,
                        "base_return": g.net.sum() / reserve,
                        "y05_return": y.sum() / reserve,
                        "peak_utilization": peak / reserve,
                        "time_utilization": twa / reserve,
                        "reserve_after_peak_dd": reserve - peak - dd,
                        "worst_k25_daily": g.k25.min(),
                    }
                )
    return pd.DataFrame(rows)


def portfolio(study):
    """Separate the incremental leg from infeasible, overlapping same-session alternatives."""
    rows = []
    for period in ("full", "late"):
        dates = study.periods()[period]
        names = ["book_confirm", "pm_sync", "exclusive"]
        x = study.fills[study.fills.date.isin(dates) & study.fills.strategy.isin(names)]
        m = x[x.strategy.eq(names[0])]
        p = x[x.strategy.eq(names[1])]
        both = p.date.isin(m.date)
        used = p[~both]
        combined = x[x.strategy.eq("exclusive")]
        np.testing.assert_allclose(combined.net.sum(), m.net.sum() + used.net.sum(), atol=1e-5)
        daily = panel_days(study, dates, "net", names)
        for label, sub in [
            ("morning", m),
            ("all_afternoon", p),
            ("conflict_skipped", p[both]),
            ("idle_day_increment", used),
            ("exclusive", combined),
        ]:
            rows.append(
                {
                    "period": period,
                    "leg": label,
                    "standalone_daily_corr": daily.book_confirm.corr(daily.pm_sync),
                    **contribution(sub),
                }
            )
    return pd.DataFrame(rows)


def allocation_regimes(study):
    """Rolling medians from earlier eligible ORBs only. Also condition on prior NVDA trend."""
    d = study.orb.sort_values("date").copy()
    regimes = {}
    for name in ("rv30", "spread", "depth", "volume5", "prior_rv", "width", "relative_volume"):
        lag = d[name].shift(1).rolling(20, min_periods=10).median()
        regimes[name] = d[name].gt(lag).where(lag.notna() & d[name].notna())
    regimes["prior_up"] = (d.side * d.prior_ret).gt(0).where(d.prior_ret.notna())
    regimes["overnight_up"] = (d.side * d.gap).gt(0).where(d.gap.notna())
    out = []
    for key, values in regimes.items():
        for above in [False, True]:
            days = d.date[values.eq(above)]
            g = study.fills[study.fills.date.isin(days) & study.fills.family.eq("orb")]
            for (strategy, side), h in g.groupby(["strategy", "side"]):
                out.append(
                    {
                        "regime": key,
                        "high": above,
                        "strategy": strategy,
                        "side": side,
                        "scope": "late" if strategy in MODELS else "full",
                        **contribution(h),
                    }
                )
    return pd.DataFrame(out)
