"""Post-selection falsifications. This module has no order-generation interface."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.alpha.evaluation import EST
from ai_hft.alpha.features import CFG, PRIVATE, stage_cache, store_day
from ai_hft.alpha.inference import centered_bounds, counts, rank_corr, ratio_boot
from ai_hft.alpha.mechanisms import ols_hac, rank_boot
from ai_hft.liquidity.tape import file_signature, tasks

PLAN = Path("configs/alpha/diagnostic.json")
CHECKS = list(json.loads(PLAN.read_text())["features"])


def queue_windows(q, k, side, prior):
    """Index k belongs to the decision second; windows are left-open and right-closed."""
    if k < 599 or k >= len(q):
        raise ValueError("Incomplete queue window")
    spread = q.spread_bps.to_numpy()
    depth = q.bid_size.to_numpy() + q.ask_size.to_numpy()
    imb = (q.bid_size.to_numpy() - q.ask_size.to_numpy()) / depth
    m = imb * spread * 0.5

    def signed_mean(values):
        finite = np.isfinite(values)
        return side * values[finite].mean() if finite.any() else np.nan

    pre = slice(k - 299, k - 59)
    return {
        "earlier_five": signed_mean(m[k - 599 : k - 299]),
        "pre_confirmation": signed_mean(m[pre]),
        "confirmation": signed_mean(m[k - 59 : k + 1]),
        "total": signed_mean(m[k - 299 : k + 1]),
        "previous_day": signed_mean(prior[pre]) if prior is not None else np.nan,
        "pre_unweighted": signed_mean(imb[pre]),
        "pre_n": np.isfinite(m[pre]).sum(),
    }


def paired_windows(study):
    src = tasks()
    stamp = [
        file_signature(__file__, PLAN),
        file_signature(
            *[PRIVATE / k / f"{d}.parquet" for d, _ in src for k in ("features_v2", "clock")]
        ),
        file_signature(*[p for _, p in src]),
    ]
    path, complete = stage_cache("timing", stamp[0][:16], stamp)
    if not complete:
        rows = []
        previous = {}
        targets = pd.concat(
            [study.features[study.features.kind.eq("orb")], study.grid], ignore_index=True
        )
        for day, p in src:
            f = pd.read_parquet(
                p,
                columns=[
                    s + "_" + key
                    for s in ["nvda", "crwv"]
                    for key in ("spread_bps", "bid_size", "ask_size")
                ],
            )
            t = f.index.as_unit("ns").asi8
            for s in ["NVDA", "CRWV"]:
                z = f.filter(like=s.lower() + "_")
                z.columns = z.columns.str.removeprefix(s.lower() + "_")
                for r in targets[targets.date.eq(day) & targets.symbol.eq(s)].itertuples():
                    k = t.searchsorted(r.decision_ns)
                    if t[k] != r.decision_ns:
                        raise ValueError("Unmatched time")
                    obs = queue_windows(z, k, r.side, previous.get(s))
                    np.testing.assert_allclose(obs["total"], r.microprice, atol=1e-12)
                    if r.kind == "orb":
                        np.testing.assert_allclose(
                            obs["pre_confirmation"], r.queue_early, atol=1e-12
                        )
                    rows.append(
                        {
                            "date": day,
                            "symbol": s,
                            "source": r.kind,
                            "side": r.side,
                            "ret_1800": r.ret_1800,
                            **obs,
                        }
                    )
                previous[s] = (
                    0.5 * z.spread_bps * (z.bid_size - z.ask_size) / (z.bid_size + z.ask_size)
                ).to_numpy()
        store_day(path, pd.DataFrame(rows), stamp)
    data = pd.read_parquet(path)
    x = data[data.source.eq("orb") & data.symbol.eq("NVDA")]
    x = study.orb.merge(x[["date", *CHECKS]], on="date", validate="1:1")
    return data, x


def timing_screen(study, data, x):
    calendar = study.days
    w = counts(len(calendar))
    rows = []
    boot = []
    values = []
    cases = [(s, k, "ret_1800", sample) for (s, k), sample in data.groupby(["symbol", "source"])]
    cases.append(("NVDA", "orb", "net_target", x))
    for s, source, field, frame in cases:
        for key in CHECKS:
            g = frame.dropna(subset=[key, field])
            idx = pd.Index(calendar).get_indexer(g.date)
            weights = np.vstack([np.ones(len(g)), w[:, idx]])
            r = rank_boot(g[key].to_numpy(), g[field].to_numpy(), weights)
            boot.append(r[1:])
            values.append(r[0])
            rows.append(
                {
                    "symbol": s,
                    "source": source,
                    "label": field,
                    "feature": key,
                    "n": len(g),
                    "dates": g.date.nunique(),
                }
            )
    out = pd.DataFrame(rows)
    return pd.concat([out, centered_bounds(values, np.column_stack(boot))], axis=1)


def influence(x):
    d = x.dropna(subset=["net_target"]).copy()
    sets = [
        ("all", d),
        ("long", d[d.side == 1]),
        ("short", d[d.side == -1]),
        ("omit_five_largest_absolute", d.drop(d.net_target.abs().nlargest(5).index)),
    ]
    for m in sorted(set(d.date.str[:7])):
        sets.append(("omit_" + m, d[~d.date.str.startswith(m)]))
    for label, z in d.groupby(d.date.str[:7]):
        sets.append(("only_" + label, z))
    rows = []
    for label, g in sets:
        for field in ["net_target", "ret_1800"]:
            rows.append(
                {
                    "subset": label,
                    "label": field,
                    "n": len(g),
                    "rho": rank_corr(g.pre_confirmation, g[field]),
                }
            )
    return pd.DataFrame(rows)


def attribution(study, x):
    # Linear projection is additive if the sample, controls and dollar denominator are identical.
    d = x.dropna(subset=["net_target", "relative_volume"]).copy()
    d["short"] = d.side.lt(0).astype(float)
    d["ln_volume"] = np.log(d.volume5)
    d["ln_depth"] = np.log(d.marketable_depth)
    cols = [
        "pre_confirmation",
        "short",
        "spread",
        "rv30",
        "ln_volume",
        "ln_depth",
        "trailing_move",
        "pressure",
        "elapsed_min",
        "gap",
    ]
    y = (
        d[
            [
                "fixed_gross",
                "exit_path",
                "timing_cost",
                "spread_cost",
                "fees",
                "slippage",
                "borrow",
                "net",
                "impact_unit",
                "y05",
            ]
        ].div(d.entry, axis=0)
        * 1e4
    )
    y["impact_half"] = y.pop("impact_unit") / 2
    y["turnover_ratio"] = (d.exit + d.entry) / d.entry
    rows = []
    for spec in ["univariate", "adjusted"]:
        a = d[cols[:1] if spec == "univariate" else cols].copy()
        a = (a - a.mean()) / a.std()
        if spec == "adjusted":
            a = pd.concat([a, pd.get_dummies(d.date.str[:7], drop_first=True, dtype=float)], axis=1)
        a.insert(0, "intercept", 1.0)
        coeff = {}
        for field in y:
            beta, se, r2 = ols_hac(a, y[field], study.days, d.date)
            coeff[field] = beta[1]
            rows.append(
                {
                    "model": spec,
                    "n": len(y),
                    "component": field,
                    "unit": "turnover multiple" if field == "turnover_ratio" else "bp of entry",
                    "feature_sd": d.pre_confirmation.std(),
                    "beta": beta[1],
                    "se": se[1],
                    "low": beta[1] - 1.96 * se[1],
                    "high": beta[1] + 1.96 * se[1],
                    "r2": r2,
                }
            )
        c = coeff
        np.testing.assert_allclose(
            c["fixed_gross"]
            + c["exit_path"]
            - c["timing_cost"]
            - sum(c[k] for k in ["spread_cost", "fees", "slippage", "borrow", "impact_half"]),
            c["y05"],
            atol=1e-7,
        )
    return pd.DataFrame(rows)


def continuous_forecasts(study, x):
    """Univariate standardized ridge with the original penalty, without any trade selection."""
    late = study.periods()["late"]
    rows = []
    joint = []
    labels = []
    for key in CHECKS:
        for field in ["net_target", "ret_1800"]:
            pred = []
            for month in sorted({d[:7] for d in late}):
                cut = [d for d in study.days if d[:7] < month][-CFG["embargo_sessions"]]
                train = x[x.date.lt(cut)].dropna(subset=["net_target", "ret_1800"])
                test = x[x.date.str.startswith(month)]
                if len(train) < EST["min_training_trades"]:
                    raise ValueError("Insufficient history")
                med = train[key].median()
                u = train[key].fillna(med)
                center = u.mean()
                sd = u.std(ddof=0)
                z = (u - center) / sd
                mean = train[field].mean()
                beta = (z @ (train[field] - mean)) / (z @ z + CFG["ridge_alpha"])
                predicted = mean + beta * (test[key].fillna(med) - center) / sd
                pred.append(
                    pd.DataFrame(
                        {
                            "date": test.date,
                            "actual": test[field],
                            "prediction": predicted,
                            "benchmark": mean,
                            "beta": beta,
                        }
                    )
                )
            all_days = pd.concat(pred)
            for label, days in study.periods().items():
                if label not in {"late", "aug_sep", "oct_nov"}:
                    continue
                g = all_days[all_days.date.isin(days)]
                a = (g.prediction - g.actual) ** 2
                b = (g.benchmark - g.actual) ** 2
                w = counts(len(days))[:, pd.Index(days).get_indexer(g.date)]
                draws = ratio_boot(w, a, b)
                lo, hi = np.nanquantile(draws, [0.025, 0.975])
                if label == "late":
                    joint.append(1 - draws)
                    labels.append({"test": key, "outcome": field, "gain": 1 - a.sum() / b.sum()})
                rows.append(
                    {
                        "feature": key,
                        "label": field,
                        "period": label,
                        "n": len(g),
                        "mse_ratio": a.sum() / b.sum(),
                        "low": lo,
                        "high": hi,
                        "forecast_rank": rank_corr(g.actual, g.prediction),
                        "min_model_slope": g.beta.min(),
                        "max_model_slope": g.beta.max(),
                    }
                )
    # Include the four nonconstant primary forecasts in the same retrospective loss family.
    p = study.predictions
    w = counts(len(late))[:, pd.Index(late).get_indexer(p.date)]
    for name in ["ridge_gross", "ridge_net", "tree_net", "no_flow"]:
        field = "ret_1800" if name == "ridge_gross" else "net_target"
        baseline = p.baseline_gross if name == "ridge_gross" else p.baseline_net
        a = (p[name] - p[field]) ** 2
        b = (baseline - p[field]) ** 2
        joint.append(1 - ratio_boot(w, a, b))
        labels.append({"test": name, "outcome": field, "gain": 1 - a.sum() / b.sum()})
    family = pd.DataFrame(labels)
    bounds = centered_bounds(family.pop("gain"), np.column_stack(joint))
    return pd.DataFrame(rows), pd.concat([family, bounds], axis=1)
