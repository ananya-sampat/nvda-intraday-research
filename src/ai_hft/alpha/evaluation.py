"""Chronological decisions and paired session-level inference on examined history."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor

from ai_hft.alpha.execution import opportunities
from ai_hft.alpha.features import CFG
from ai_hft.alpha.supplement import CLOCKS, clock_choices

EST = json.loads(Path("configs/alpha/estimation.json").read_text())
MODELS = ["ridge_gross", "ridge_net", "tree_net", "no_flow", "cost_mean"]
FLOW = {"ofi", "refill", "pressure", "microprice"}
INITIAL = [*CFG["hypotheses"], "risk_budget"]
ADAPTIVE = ["queue_against", "less_pressure", *CLOCKS, "no_flow"]
UNIVERSE = INITIAL + ADAPTIVE + ["cash", "ten_minute"]


def conditional_cash(frame):
    """Costs embedded in executed prices enter the gross-to-net bridge exactly once."""
    d = frame.copy()
    active = d.shares.gt(0)
    required = [
        "gross",
        "net",
        "fees",
        "spread",
        "slippage",
        "borrow",
        "entry",
        "exit",
        "shares",
        "sold",
        "desired",
        "entry_volume",
        "exit_volume",
    ]
    if not np.isfinite(d[required].to_numpy()).all() or (d[required[2:]] < 0).any().any():
        raise ValueError("Invalid cash, quantity or volume")
    if (d.shares > d.desired).any() or (active & d.entry.le(0)).any():
        raise ValueError("Order exceeds intent or lacks entry cash")
    np.testing.assert_allclose(
        d.net, d.side * (d.exit - d.entry) - d.fees - d.borrow, rtol=0, atol=1e-5
    )
    if d.unresolved.ne(0).any() or (d.shares != d.sold).any():
        raise ValueError("Incomplete inventory")
    np.testing.assert_allclose(
        d.net, d.gross - d.fees - d.slippage - d.spread - d.borrow, atol=1e-5
    )
    # A displayed quote can fill before any print. In that case K has no denominator.
    support = active & d.entry_volume.gt(0) & d.exit_volume.gt(0)
    d["no_k_support"] = active & ~support
    unit = (
        d.entry * np.sqrt(d.shares / d.entry_volume.where(support))
        + d.exit * np.sqrt(d.sold / d.exit_volume.where(support))
    ).where(active, 0) / 10000
    d["y05"] = d.net - 0.5 * d.impact_unit
    d["y1"] = d.net - d.impact_unit
    d["participation_unit"] = unit
    d["double_fee"] = d.net - d.fees
    d["double_slip"] = d.net - d.slippage
    d["k25"] = d.net - 25 * unit
    d["double_fee_slip"] = d.net - d.fees - d.slippage
    d["net_target"] = 1e4 * d.y05 / d.entry.where(active)
    return d


def chronological_predictions(sample, dates, audit=None):
    """Fit once before each month; skip the last preceding session, including all its labels."""
    results = []
    if sample.date.duplicated().any() or list(dates) != sorted(set(dates)):
        raise ValueError("Unordered calendar or overlapping decisions")
    sample = sample.sort_values("date")
    for month in sorted({day[:7] for day in dates if day >= EST["evaluation_start"]}):
        prior = [day for day in dates if day[:7] < month]
        if len(prior) < CFG["embargo_sessions"]:
            continue
        cutoff = prior[-CFG["embargo_sessions"]]
        train = sample[sample.date.lt(cutoff)].dropna(subset=["net_target", "ret_1800"])
        test = sample[sample.date.str.startswith(month)].copy()
        if len(train) < EST["min_training_trades"] or test.empty:
            continue
        test["train_n"] = len(train)
        test["last_train"] = train.date.max()
        test["baseline_net"] = train.net_target.mean()
        test["baseline_gross"] = train.ret_1800.mean()
        test["cost_mean"] = train.net_target.mean()
        test["translation_bp"] = (train.ret_1800 - train.net_target).mean()
        for model in MODELS[:-1]:
            keys = [k for k in EST["features"] if model != "no_flow" or k not in FLOW]
            predictor = (
                DecisionTreeRegressor(
                    max_depth=CFG["tree_depth"],
                    min_samples_leaf=CFG["tree_leaf"],
                    random_state=CFG["boot_seed"],
                )
                if model == "tree_net"
                else Ridge(alpha=CFG["ridge_alpha"])
            )
            pipeline = make_pipeline(
                SimpleImputer(strategy="median", keep_empty_features=True),
                StandardScaler(),
                predictor,
            )
            target = "ret_1800" if model == "ridge_gross" else "net_target"
            pipeline.fit(train[keys], train[target])
            test[model] = pipeline.predict(test[keys])
            if audit is not None:
                weights = predictor.feature_importances_ if model == "tree_net" else predictor.coef_
                for k, imp, mu, sd, w in zip(
                    keys,
                    pipeline[0].statistics_,
                    pipeline[1].mean_,
                    pipeline[1].scale_,
                    weights,
                    strict=True,
                ):
                    audit.append(
                        {
                            "month": month,
                            "model": model,
                            "signal": k,
                            "train_n": len(train),
                            "train_start": train.date.min(),
                            "train_end": train.date.max(),
                            "embargo_day": cutoff,
                            "scored": len(test),
                            "impute": imp,
                            "center": mu,
                            "scale": sd,
                            "weight": w,
                            "units": "impurity_fraction"
                            if model == "tree_net"
                            else "bp_per_train_sd",
                            "intercept": np.nan if model == "tree_net" else predictor.intercept_,
                        }
                    )
        for model in MODELS:
            score = test[model] - (test.translation_bp if model == "ridge_gross" else 0)
            test[model + "_trade"] = score.gt(CFG["gate_risk_penalty"] * test.rv30)
        results.append(test)
    if not results:
        raise ValueError("No eligible chronological test periods")
    return pd.concat(results, ignore_index=True)


def rulebook(features, predictions, grid=None):
    """Maps strategies to available immutable orders. One parent at most per strategy and day."""
    entries = []

    def add(name, day, family, fraction=1):
        entries.append((name, day, family, fraction))

    morning = set()
    vol_history = []
    pressure_history = []
    for r in features.query("symbol=='NVDA'").sort_values("decision_ns").itertuples():
        for family, _ in opportunities(r):
            add(family, r.date, family)
            if family == "orb":
                if r.microprice < 0:
                    add("queue_against", r.date, family)
                if len(pressure_history) >= 20 and r.pressure < np.median(pressure_history):
                    add("less_pressure", r.date, family)
                if np.isfinite(r.pressure):
                    pressure_history.append(r.pressure)
                if r.ofi > 0 and r.refill > 0:
                    add("book_confirm", r.date, family)
                    add("exclusive", r.date, family)
                    morning.add(r.date)
                frac = (
                    0.5 if len(vol_history) >= 10 and r.rv30 > np.median(vol_history[-20:]) else 1
                )
                add("risk_budget", r.date, family, frac)
                if np.isfinite(r.rv30):
                    vol_history.append(r.rv30)
            if family == "pm_sync" and r.date not in morning:
                add("exclusive", r.date, family)
    if grid is not None:
        for day, sample in grid.groupby("date"):
            for name in clock_choices(sample):
                add(name, day, name)
    for row in predictions.to_dict("records"):
        for model in MODELS:
            if row[model + "_trade"]:
                add(model, row["date"], "orb")
    out = pd.DataFrame(entries, columns=["strategy", "date", "family", "fraction"])
    if out.duplicated(["strategy", "date"]).any():
        raise ValueError("Overlapping orders")
    return out


def block_indices(n, b=CFG["blocks"]):
    starts = np.random.default_rng(CFG["boot_seed"]).integers(
        n, size=(CFG["draws"], (n + b - 1) // b)
    )
    return ((starts[:, :, None] + np.arange(b)) % n).reshape(len(starts), -1)[:, :n]


def paired_inference(pnl, benchmark="orb", b=CFG["blocks"]):
    """Pointwise percentile and simultaneous centered, standardized max-deviation intervals."""
    delta = pnl.drop(columns=benchmark).subtract(pnl[benchmark], axis=0)
    x = delta.to_numpy()
    if not np.isfinite(x).all():
        raise ValueError("Missing paired observations")
    boot = x[block_indices(len(x), b)].mean(axis=1)
    point = x.mean(axis=0)
    se = boot.std(axis=0, ddof=1)
    denom = np.where(se > 1e-12, se, 1)
    extremes = np.abs((boot - point) / denom).max(axis=1)
    crit = np.quantile(extremes, 0.95)
    l, h = np.quantile(boot, [0.025, 0.975], axis=0)
    return pd.DataFrame(
        {
            "strategy": delta.columns,
            "sessions": len(x),
            "incremental_mean": point,
            "point_low": l,
            "point_high": h,
            "simul_low": point - crit * se,
            "simul_high": point + crit * se,
            "max_t_p": [
                (1 + sum(extremes >= abs(m / s))) / (1 + len(boot)) if s > 1e-12 else 1
                for m, s in zip(point, se, strict=True)
            ],
        }
    )


def pnl_days(g, dates, field):
    # An absent intent is a known zero. Pre-forecast dates are explicitly excluded by the caller.
    series = g.set_index("date")[field]
    if series.index.has_duplicates:
        raise ValueError("More than one order per day")
    out = series.reindex(dates, fill_value=0).astype(float)
    if not np.isfinite(out).all():
        raise ValueError(f"Missing {field} for an intended trade")
    return out


def empirical_es(returns, p=0.05):
    """Fractional left tail, including just the required probability mass at ties."""
    x = np.sort(np.asarray(returns, dtype=float))
    if not len(x) or not 0 < p <= 1 or not np.isfinite(x).all():
        raise ValueError("Invalid tail sample")
    mass = len(x) * p
    w = np.clip(mass - np.arange(len(x)), 0, 1)
    return (x @ w) / mass


def metrics(g, dates, impact_dates):
    if not set(g.date) <= set(dates) or not set(impact_dates) <= set(dates):
        raise ValueError("Period mismatch")
    d = pnl_days(g, dates, "net")
    y = pnl_days(g, impact_dates, "y05")
    active = g[g.shares.gt(0)]
    total = active.entry.sum()
    costs = g[["fees", "slippage", "spread", "borrow"]].sum()

    def frac(a, b):
        return a / b if b > 0 else np.nan

    walk = np.r_[0, d.cumsum()]
    draw = (np.maximum.accumulate(walk) - walk).max()
    yi = g[g.date.isin(impact_dates)]
    y_daily = y.to_numpy()
    ylo, yhi = np.quantile(y_daily[block_indices(len(y))].mean(1), [0.025, 0.975])
    weighted_delay = frac((active.shares * active.weighted_entry_delay).sum(), active.shares.sum())
    stop_extra = g.stop_penalty.sum() if "stop_penalty" in g else np.nan
    q = active.net
    lo, hi = np.quantile(d.to_numpy()[block_indices(len(d))].mean(1), [0.025, 0.975])
    return {
        "sessions": len(d),
        "signals": len(g),
        "trades": len(active),
        "impact_sessions": len(y),
        "gross": g.gross.sum(),
        "net": d.sum(),
        "y05": y.sum(),
        "k25": g.k25.sum(skipna=False),
        "k_missing": int(g.no_k_support.sum()),
        "k25_supported_sum": g.k25.sum(min_count=1) if len(g) else 0,
        "y1": pnl_days(g, impact_dates, "y1").sum(),
        "y05_low": ylo,
        "y05_high": yhi,
        "y05_sharpe": frac(np.sqrt(252) * y.mean(), y.std()),
        "y05_remove_best": y.sum() - max(0, y.max()),
        "y05_remove_best5": y.sum() - y.nlargest(5).clip(lower=0).sum(),
        "y05_remove_nov": yi.loc[~yi.date.str.startswith("2026-11"), "y05"].sum(),
        "k25_on_impact_dates": yi.k25.sum(skipna=False),
        "impact_trades": int(yi.shares.gt(0).sum()),
        "impact_entry": yi.entry.sum(),
        "impact_unit": yi.impact_unit.sum(),
        "k_unit": g.participation_unit.sum(skipna=False),
        "breakeven_K": frac(d.sum(), g.participation_unit.sum(skipna=False)),
        "double_fee": g.double_fee.sum(),
        "double_slip": g.double_slip.sum(),
        "stop_extra_spread": d.sum() - stop_extra,
        "direct_plus_y05_double": y.sum() - yi.fees.sum() - yi.slippage.sum(),
        "minimum_premium": g.fees.sum() - 0.016 * g.shares.sum(),
        "no_minimum_y05": y.sum() + yi.fees.sum() - 0.016 * yi.shares.sum(),
        "no_minimum_net": d.sum() + g.fees.sum() - 0.016 * g.shares.sum(),
        "net_per_trade": q.mean(),
        "total_entry": total,
        "mean_shares": active.shares.mean(),
        "desired_shares": g.desired.sum(),
        "shares": g.shares.sum(),
        "target_notional": g.desired_dollars.sum(),
        "children": g.children.sum(),
        "rejected_children": g.rejections.sum(),
        "mid_cost": costs.sum(),
        "executed_gross": (g.gross - g.spread - g.slippage).sum(),
        "k25_bp": frac(1e4 * g.k25.sum(skipna=False), total),
        "w_entry_lag_s": weighted_delay,
        "entry_duration_s": active.entry_seconds.mean(),
        "effective_hold_s": (
            (active.trigger_ns - active.signal_ns) / 1e9
            + active.exit_seconds
            - active.weighted_entry_delay
        ).mean(),
        "avg_exposure_fraction": g.exposure_seconds.sum()
        / (len(d) * 23400 * EST["reference_capital"]),
        "stops": int(g.reason.eq("stop").sum()),
        "targets": int(g.reason.eq("target").sum()),
        "timeouts": int(g.reason.eq("time").sum()),
        "missing_mark_s": g.missing_mark_seconds.sum(),
        "net_on_impact_dates": g.loc[g.date.isin(impact_dates), "net"].sum(),
        "double_fee_slip": g.double_fee_slip.sum(),
        "mean_entry": active.entry.mean(),
        "median_entry": active.entry.median(),
        "gross_bp": frac(1e4 * g.gross.sum(), total),
        "base_cost_bp": frac(1e4 * costs.sum(), total),
        "breakeven_bp": frac(1e4 * d.sum(), total),
        "y05_bp": frac(1e4 * y.sum(), g.loc[g.date.isin(impact_dates), "entry"].sum()),
        "breakeven_Y": frac(g.loc[g.date.isin(impact_dates), "net"].sum(), yi.impact_unit.sum()),
        "turnover": total + active.exit.sum(),
        "win_rate": (q > 0).mean(),
        "profit_factor": frac(q.clip(lower=0).sum(), -q.clip(upper=0).sum()),
        "avg_win": q[q > 0].mean(),
        "avg_loss": q[q < 0].mean(),
        "min_trade": q.min(),
        "daily_es05": empirical_es(d),
        "sharpe": frac(np.sqrt(252) * d.mean(), d.std()),
        "sortino": frac(np.sqrt(252) * d.mean(), np.sqrt(d.clip(upper=0).pow(2).mean())),
        "drawdown_usd": draw,
        "daily_low": lo,
        "daily_high": hi,
        "after_best5_removed": d.sum() - d.nlargest(5).clip(lower=0).sum(),
        "peak_exposure": g.peak.max() if len(g) else 0,
        "time_weighted_exposure": g.exposure_seconds.sum() / (len(d) * 23400),
        "return_on_reserve": d.sum() / EST["reference_capital"],
        "fill_fraction": frac(active.shares.sum(), g.desired.sum()),
        "entry_participation": frac(active.shares.sum(), active.entry_volume.sum()),
        "exit_participation": frac(active.sold.sum(), active.exit_volume.sum()),
        "trigger_from_signal_s": ((active.trigger_ns - active.signal_ns) / 1e9).mean(),
        "unwind_s": active.exit_seconds.mean(),
        **costs.to_dict(),
    }
