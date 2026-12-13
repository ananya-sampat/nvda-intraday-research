"""Chronological model scoring, session-block comparisons and fixed-count controls."""

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from ai_hft.alpha.evaluation import (
    INITIAL,
    MODELS,
    UNIVERSE,
    block_indices,
    paired_inference,
)
from ai_hft.alpha.features import CFG
from ai_hft.alpha.performance import panel_days


def counts(n, b=CFG["blocks"]):
    """Session multiplicities for ratio estimators and cluster-level conditional means."""
    ix = block_indices(n, b)
    w = np.zeros((len(ix), n), dtype=float)
    np.add.at(w, (np.arange(len(w))[:, None], ix), 1.0)
    return w


def ratio_boot(w, numerator, denominator):
    bottom = w @ np.asarray(denominator, dtype=float)
    top = w @ np.asarray(numerator, dtype=float)
    return np.divide(top, bottom, out=np.full_like(top, np.nan), where=bottom > 0)


def centered_bounds(point, draws):
    """Single-step familywise sensitivity, conditional on fixed observed forecast paths."""
    point = np.asarray(point)
    se = np.nanstd(draws, axis=0, ddof=1)
    z = (draws - point) / np.where(se > 1e-12, se, 1)
    # Missing groups make the whole draw unavailable for this joint comparison.
    good = np.isfinite(z).all(axis=1)
    if not good.any():
        raise ValueError("Resamples never cover all specified comparisons")
    mx = np.max(np.abs(z[good]), axis=1)
    crit = np.quantile(mx, 0.95)
    pv = [
        (1 + (mx >= abs(t / s)).sum()) / (1 + len(mx)) if s > 1e-12 else 1.0
        for t, s in zip(point, se, strict=True)
    ]
    low, high = np.nanquantile(draws, [0.025, 0.975], axis=0)
    return pd.DataFrame(
        {
            "estimate": point,
            "low": low,
            "high": high,
            "simul_low": point - crit * se,
            "simul_high": point + crit * se,
            "max_t_p": pv,
            "joint_draws": int(good.sum()),
        }
    )


def comparisons(study, performance):
    """Main nomination uses initial family only. Broader checks include both adaptive controls."""
    dates = study.periods()["late"]
    pnl = panel_days(study, dates)
    tables = []
    for family, names in [("initial", INITIAL), ("extended", UNIVERSE)]:
        for benchmark in ["orb"] if family == "initial" else ["orb", "cash"]:
            for b in [CFG["blocks"]] if family == "initial" else [3, CFG["blocks"], 10]:
                z = paired_inference(pnl[names], benchmark, b)
                tables.append(z.assign(family=family, benchmark=benchmark, block=b))
    paired = pd.concat(tables, ignore_index=True)
    primary = paired[paired.family.eq("initial")].set_index("strategy")
    rows = []
    for n in [x for x in UNIVERSE if x not in {"orb", "cash", "ten_minute"}]:
        q = performance[performance.strategy.eq(n)].set_index("period")
        early, late = q.loc["aug_sep"], q.loc["oct_nov"]
        qualifies = n in CFG["hypotheses"]
        trades = int(q.loc["late", "trades"])
        enough = trades >= 15
        stress = min(early.y05, early.k25, late.y05, late.k25) > 0
        bound = primary.at[n, "simul_low"] if n in primary.index else np.nan
        reasons = []
        if not qualifies:
            reasons.append("additional diagnostic")
        if not enough:
            reasons.append("fewer than 15 trades")
        if not stress:
            reasons.append("stress failure in a subperiod")
        if qualifies and not bound > 0:
            reasons.append("no simultaneous lower bound above reference")
        rows.append(
            {
                "strategy": n,
                "eligible": qualifies,
                "trades": trades,
                "aug_sep_y05": early.y05,
                "aug_sep_k25": early.k25,
                "oct_nov_y05": late.y05,
                "oct_nov_k25": late.k25,
                "initial_lower": bound,
                "promoted": not reasons,
                "reason": " | ".join(reasons) or "nominate for future study",
            }
        )
    return paired, pd.DataFrame(rows)


def bp_vs_reference(study):
    """Paired ratio of sums. Unlike the dollar test this conditions on dollars put to work."""
    days = study.periods()["late"]
    n = panel_days(study, days, "y05")
    v = panel_days(study, days, "entry")
    # Sparse policies with fewer than 15 observations have unstable ratio resamples.
    keep = n.columns[(v > 0).sum() >= 15]
    x = n[keep].to_numpy() * 1e4
    q = v[keep].to_numpy()
    w = counts(len(days))
    point = x.sum(0) / q.sum(0)
    draws = ratio_boot(w, x, q)
    i = keep.get_loc("orb")
    h = np.arange(len(keep)) != i
    contrast = centered_bounds(point[h] - point[i], draws[:, h] - draws[:, [i]])
    return contrast.assign(strategy=keep[h], own_bp=point[h], orb_bp=point[i])


def stratified_reference(study):
    """Draw equally many ORBs per side and calendar month without replacement.

    This is a selection diagnostic. The conditional draws do not recreate a live policy and
    exchangeability within strata is not assured. Decisions and fitted values stay fixed.
    """
    days = study.periods()["late"]
    g = study.fills[study.fills.date.isin(days)]
    base = g[g.strategy.eq("orb")].copy()
    records = []
    for name, v in g.groupby("strategy"):
        if name in {"orb", "risk_budget"} or not v.family.eq("orb").all():
            continue
        rng = np.random.default_rng(CFG["boot_seed"])
        sums = np.zeros((CFG["draws"], 3))
        exchangeable = 0
        for _, block in base.groupby([base.date.str[:7], base.side]):
            size = block.date.isin(v.date).sum()
            if size == 0:
                continue
            if size < len(block):
                exchangeable += size
            ix = rng.random((len(sums), len(block))).argsort(1)[:, :size]
            vals = block[["y05", "net", "entry"]].to_numpy()
            sums += vals[ix].sum(1)
        values = sums[:, 0]
        lo, hi = np.quantile(values, [0.025, 0.975])
        records.append(
            {
                "strategy": name,
                "trades": len(v),
                "nonfixed_selections": exchangeable,
                "y05": v.y05.sum(),
                "matched_mean": values.mean(),
                "matched_low": lo,
                "matched_high": hi,
                "excess": v.y05.sum() - values.mean(),
                "fraction_matching_or_better": (1 + (values >= v.y05.sum() - 1e-7).sum())
                / (1 + len(values)),
                "base_net": v.net.sum(),
                "matched_base_mean": sums[:, 1].mean(),
                "matched_entry_mean": sums[:, 2].mean(),
                "entry": v.entry.sum(),
            }
        )
    return pd.DataFrame(records)


def rank_corr(x, y):
    if np.ptp(x) < 1e-12 or np.ptp(y) < 1e-12:
        return np.nan
    return float(np.corrcoef(rankdata(x), rankdata(y))[0, 1])


def forecasts(study):
    """Model error and calibration on every eligible opportunity, even when the gate rejects."""
    records = []
    calibration = []
    p = study.predictions.copy()
    slices = {k: v for k, v in study.periods().items() if k in {"late", "aug_sep", "oct_nov"}}
    slices.update(
        {
            m: [d for d in slices["late"] if d.startswith(m)]
            for m in sorted({d[:7] for d in slices["late"]})
        }
    )
    for period, dates in slices.items():
        z = p[p.date.isin(dates)].set_index("date")
        w = counts(len(dates))[:, pd.Index(dates).get_indexer(z.index)]
        for name in MODELS:
            gross = name == "ridge_gross"
            target = z.ret_1800 if gross else z.net_target
            baseline = z.baseline_gross if gross else z.baseline_net
            forecast = z[name]
            pred = forecast - z.translation_bp if gross else forecast
            raw = (forecast - target).pow(2)
            null = (baseline - target).pow(2)
            lo, hi = np.nanquantile(ratio_boot(w, raw, null), [0.025, 0.975])
            slope = target.cov(forecast) / forecast.var() if forecast.std() > 1e-8 else np.nan
            records.append(
                {
                    "model": name,
                    "period": period,
                    "target": "mark30" if gross else "net_y05",
                    "scores": len(z),
                    "selected": z[name + "_trade"].sum(),
                    "mse": raw.mean(),
                    "mean_benchmark_mse": null.mean(),
                    "ratio": raw.mean() / null.mean(),
                    "ratio_low": lo,
                    "ratio_high": hi,
                    "mae": (forecast - target).abs().mean(),
                    "rank_ic": rank_corr(forecast, target),
                    "calibration_slope": slope,
                    "calibration_intercept": target.mean() - slope * forecast.mean(),
                    "net_score_mean": pred.mean(),
                    "net_realized_mean": z.net_target.mean(),
                    "net_bias": (pred - z.net_target).mean(),
                }
            )
            if period != "late":
                continue
            for gate in [False, True]:
                use = z[name + "_trade"].eq(gate)
                calibration.append(
                    {
                        "model": name,
                        "selected": gate,
                        "scores": use.sum(),
                        "mean_forecast": pred[use].mean(),
                        "actual_mean": z.net_target[use].mean(),
                        "actual_median": z.net_target[use].median(),
                        "hit_fraction": z.net_target[use].gt(0).mean(),
                        "sum_after_y05": z.y05[use].sum(),
                        "mean_30m_bp": z.ret_1800[use].mean(),
                    }
                )
    return pd.DataFrame(records), pd.DataFrame(calibration)


def concentration(study):
    records = []
    for period in ("full", "late"):
        dates = study.sample(study.periods()[period])
        for name, g in study.fills[study.fills.date.isin(dates)].groupby("strategy"):
            if period == "full" and name in MODELS:
                continue
            by_month = g.groupby(g.date.str[:7]).y05.sum()
            win = g.y05.clip(lower=0)
            total = g.y05.sum()
            records.append(
                {
                    "strategy": name,
                    "period": period,
                    "y05": total,
                    "trades": len(g),
                    "positive_months": int(by_month.gt(0).sum()),
                    "active_months": len(by_month),
                    "best_month": by_month.idxmax(),
                    "worst_month": by_month.idxmin(),
                    "drop_best_month": total - by_month.max(),
                    "drop_worst_month": total - by_month.min(),
                    "top5_of_positive": win.nlargest(5).sum() / win.sum() if win.sum() else np.nan,
                    "drop_top1": total - win.max(),
                    "drop_top3": total - win.nlargest(3).sum(),
                    "drop_top5": total - win.nlargest(5).sum(),
                    "trim_best_worst": total - g.y05.min() - g.y05.max(),
                }
            )
    return pd.DataFrame(records)
