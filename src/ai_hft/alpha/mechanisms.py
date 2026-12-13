"""Conditional markouts and predecision diagnostics with the trading day as sampling unit."""

import numpy as np
import pandas as pd
from scipy.stats import norm

from ai_hft.alpha.features import CFG
from ai_hft.alpha.inference import centered_bounds, counts, ratio_boot
from ai_hft.alpha.performance import contribution

PREDICTORS = [
    "side",
    "elapsed_min",
    "width",
    "strength",
    "break_magnitude",
    "velocity",
    "trailing_move",
    "move5",
    "gap",
    "prior_ret",
    "prior_rv",
    "peer_move",
    "rv5",
    "rv30",
    "spread",
    "depth",
    "marketable_depth",
    "ask_depth",
    "bid_depth",
    "relative_volume",
    "volume5",
    "print_rate",
    "updates_s",
    "pressure",
    "native_pressure",
    "signed_volume",
    "ofi",
    "ofi_60",
    "refill",
    "microprice",
    "microprice_now",
    "queue_mean",
    "queue_sign_persistence",
    "queue_early",
    "queue_last_min",
]


def signed_intents(study):
    """All signed labels for the marginal opportunities, with no execution-dependent filter."""
    signals = study.tape.query("size==2000000 and contract=='base' and family!='ten_minute'").copy()
    signals = signals[["date", "signal_ns", "side", "family"]].rename(
        columns={"signal_ns": "decision_ns", "side": "trade_side"}
    )
    features = pd.concat([study.features, study.grid], ignore_index=True).query("symbol=='NVDA'")
    z = signals.merge(features, on=["date", "decision_ns"], how="left", validate="m:m")
    # 13:30 is an anchor as well as a separate decision with its own gate.
    matched = (
        z.family.eq(z.kind)
        | (z.kind.eq("clock") & z.family.str.startswith("clock_"))
        | (z.kind.eq("afternoon") & z.family.str.startswith("pm_"))
    )
    z = z[matched].copy()
    if len(z) != len(signals) or z.duplicated(["date", "family"]).any():
        raise ValueError("Ambiguous direction or missing intent")
    orient = z.side * z.trade_side
    for h in CFG["horizons"]:
        z[f"ret_{h}"] *= orient
    z["side"] = z.trade_side
    return z


def clustered_mean(x, days, w):
    z = x.groupby("date").outcome.agg(["sum", "count"]).reindex(days, fill_value=0.0)
    return ratio_boot(w, z["sum"], z["count"])


def curves(study):
    rows = []
    marks = signed_intents(study)
    x = study.orb
    groups = [(name, g) for name, g in marks.groupby("family")]
    groups.extend(
        [
            ("orb_long", x[x.side > 0]),
            ("orb_short", x[x.side < 0]),
            ("queue_against", x[x.microprice < 0]),
            ("queue_aligned", x[x.microprice >= 0]),
            ("ex_post_net_positive", x[x.net > 0]),
            ("ex_post_net_nonpositive", x[x.net <= 0]),
        ]
    )
    for n in ("book_confirm", "less_pressure", "ridge_net", "ridge_gross", "tree_net", "no_flow"):
        groups.append((n, x[x.date.isin(study.fills[study.fills.strategy.eq(n)].date)]))
    for name, sub in groups:
        late = name in {"ridge_net", "ridge_gross", "tree_net", "no_flow"}
        days = study.periods()["late"] if late else study.days
        w = counts(len(days))
        for h in CFG["horizons"]:
            v = sub[f"ret_{h}"]
            b = clustered_mean(sub.assign(outcome=v), days, w)
            lo, hi = np.nanquantile(b, [0.025, 0.975])
            rows.append(
                {
                    "sample": name,
                    "calendar": "late" if late else "full",
                    "seconds": h,
                    "n": v.count(),
                    "mean_bp": v.mean(),
                    "low": lo,
                    "high": hi,
                    "median_bp": v.median(),
                    "q10": v.quantile(0.1),
                    "q90": v.quantile(0.9),
                    "positive": v.dropna().gt(0).mean(),
                }
            )
    return pd.DataFrame(rows)


def queue_controls(study):
    """Negative versus nonnegative displacement, retaining all same-day observations together."""
    data = []
    for stock in ("NVDA", "CRWV"):
        for source, frame in [("orb", study.features.query("kind=='orb'")), ("clock", study.grid)]:
            g = frame[frame.symbol.eq(stock)]
            for definition in ["microprice", "microprice_now"]:
                for period, days in study.periods().items():
                    x = g[g.date.isin(days) & g[definition].notna()]
                    w = counts(len(days))
                    for h in [1, 300, 1800]:
                        a = x.assign(outcome=x[f"ret_{h}"]).dropna(subset=["outcome"])
                        neg = a[a[definition] < 0]
                        other = a[a[definition] >= 0]
                        if min(len(neg), len(other)) < 2:
                            continue
                        draws = clustered_mean(neg, days, w) - clustered_mean(other, days, w)
                        low, high = np.nanquantile(draws, [0.025, 0.975])
                        data.append(
                            {
                                "symbol": stock,
                                "source": source,
                                "definition": definition,
                                "period": period,
                                "seconds": h,
                                "sessions": a.date.nunique(),
                                "negative_n": len(neg),
                                "aligned_n": len(other),
                                "missing_endpoint": len(x) - len(a),
                                "negative_mean": neg.outcome.mean(),
                                "aligned_mean": other.outcome.mean(),
                                "negative_median": neg.outcome.median(),
                                "aligned_median": other.outcome.median(),
                                "difference": neg.outcome.mean() - other.outcome.mean(),
                                "low": low,
                                "high": high,
                                "valid_draws": np.isfinite(draws).sum(),
                            }
                        )
    return pd.DataFrame(data)


def rank_scores(x, w):
    """Midranks for every bootstrap sample, respecting ties and session multiplicities."""
    _, idx = np.unique(x, return_inverse=True)
    idx = idx.ravel()
    order = np.argsort(idx)
    starts = np.flatnonzero(np.r_[True, np.diff(idx[order]) != 0])
    mass = np.add.reduceat(w[:, order], starts, axis=1)
    # Centered rank, omitting a common half-rank offset.
    return (mass.cumsum(axis=1) - 0.5 * mass)[:, idx] - 0.5 * mass.sum(1, keepdims=True)


def rank_boot(x, y, w):
    a = rank_scores(x, w)
    b = rank_scores(y, w)
    top = (w * a * b).sum(1)
    bottom = np.sqrt((w * a * a).sum(1) * (w * b * b).sum(1))
    return np.divide(top, bottom, out=np.full_like(top, np.nan), where=bottom > 0)


def feature_relations(study):
    """Re-rank each bootstrap draw. Use a joint family across all full-sample screens."""
    rows = []
    boot = []
    for period, days in study.periods().items():
        sub = study.orb[study.orb.date.isin(days)]
        for key in PREDICTORS:
            for field in ("ret_1800", "net_target"):
                clean = sub.dropna(subset=[key, field])
                i = pd.Index(days).get_indexer(clean.date)
                if min(i) < 0 or len(set(i)) != len(i):
                    raise ValueError("Invalid predictor sample")
                a = clean[key].to_numpy()
                b = clean[field].to_numpy()
                if period == "full":
                    w = np.vstack([np.ones(len(a)), counts(len(days))[:, i]])
                else:
                    w = np.ones((1, len(a)))
                vals = rank_boot(a, b, w)
                if period == "full":
                    boot.append(vals[1:])
                rows.append(
                    {
                        "feature": key,
                        "outcome": field,
                        "period": period,
                        "n": len(a),
                        "rho": vals[0],
                        "n_sessions": len(days),
                    }
                )
    frame = pd.DataFrame(rows)
    idx = frame.period.eq("full")
    result = centered_bounds(frame.loc[idx, "rho"], np.column_stack(boot))
    np.testing.assert_allclose(result.estimate, frame.loc[idx, "rho"])
    for key in result.columns.drop("estimate"):
        frame.loc[idx, key] = result[key].to_numpy()
    return frame


def ols_hac(design, outcome, days, dates, lag=4):
    """Bartlett Newey–West covariance on calendar-day scores, including zero scores on idle days."""
    x = np.asarray(design, dtype=float)
    y = np.asarray(outcome, dtype=float)
    beta, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
    if rank != x.shape[1] or rank >= len(y):
        raise ValueError("Singular regression or insufficient residual observations")
    residual = y - x @ beta
    daily = np.zeros((len(days), rank))
    loc = pd.Index(days).get_indexer(dates)
    if np.any(loc < 0):
        raise ValueError("Observation outside calendar")
    np.add.at(daily, loc, residual[:, None] * x)
    middle = daily.T @ daily
    for h in range(1, lag + 1):
        gamma = daily[h:].T @ daily[:-h]
        middle += (1 - h / (lag + 1)) * (gamma + gamma.T)
    bread = np.linalg.inv(x.T @ x)
    cov = bread @ middle @ bread * len(y) / (len(y) - rank)
    se = np.sqrt(np.maximum(0, np.diag(cov)))
    return beta, se, 1 - (residual @ residual) / ((y - y.mean()) @ (y - y.mean()))


def controls(study):
    """Explanatory regressions only. Month fixed effects are never used to route orders."""
    rows = []
    for sample in ["full", "exclude_november"]:
        cal = [d for d in study.days if sample == "full" or not d.startswith("2026-11")]
        x = study.orb[study.orb.date.isin(cal)].copy()
        x["base_bp"] = 1e4 * x.net / x.entry
        x["short"] = x.side.lt(0).astype(float)
        x["opposed"] = x.microprice.lt(0).astype(float)
        x["timing_bp"] = 1e4 * x.timing_cost / x.entry
        x["direct_bp"] = 1e4 * (x.gross - x.net) / x.entry
        x["log_depth"] = np.log(x.marketable_depth)
        x["month"] = x.date.str[:7]
        for outcome in ("ret_1800", "base_bp", "net_target", "timing_bp", "direct_bp", "mae"):
            for spec, fields in [
                ("direction", ["short"]),
                ("queue", ["opposed"]),
                (
                    "adjusted",
                    [
                        "short",
                        "opposed",
                        "rv30",
                        "spread",
                        "log_depth",
                        "pressure",
                        "elapsed_min",
                        "gap",
                        "trailing_move",
                        "prior_ret",
                    ],
                ),
            ]:
                z = x.dropna(subset=[*fields, outcome])
                design = z[fields].copy()
                if spec == "adjusted":
                    # Ex-post standardization for continuous controls, never a predictive feature.
                    c = fields[2:]
                    design[c] = (design[c] - design[c].mean()) / design[c].std()
                    design = pd.concat(
                        [design, pd.get_dummies(z.month, dtype=float, drop_first=True)], axis=1
                    )
                design.insert(0, "constant", 1.0)
                beta, se, r2 = ols_hac(design, z[outcome], cal, z.date)
                for j, key in enumerate(design):
                    if key not in fields:
                        continue
                    rows.append(
                        {
                            "sample": sample,
                            "outcome": outcome,
                            "model": spec,
                            "term": key,
                            "terms": len(beta),
                            "n": len(z),
                            "r2": r2,
                            "beta": beta[j],
                            "hac_se": se[j],
                            "low": beta[j] - 1.96 * se[j],
                            "high": beta[j] + 1.96 * se[j],
                            "asymptotic_p": 2 * norm.sf(abs(beta[j]) / se[j])
                            if se[j] > 0
                            else np.nan,
                        }
                    )
    return pd.DataFrame(rows)


def distribution(study):
    d = study.orb.copy()
    d["direction"] = np.where(d.side > 0, "long", "short")
    d["queue"] = np.where(d.microprice < 0, "opposed", "aligned")
    d["ex_post_result"] = np.where(d.net > 0, "profit", "loss_or_flat")
    d["trend"] = np.where(d.prior_ret * d.side > 0, "up", "down_or_flat")
    d["month"] = d.date.str[:7]
    rows = []
    for keys in [
        ["direction"],
        ["direction", "reason"],
        ["queue"],
        ["queue", "direction"],
        ["direction", "trend"],
        ["ex_post_result"],
        ["direction", "month"],
    ]:
        for label, g in d.groupby(keys):
            names = label if isinstance(label, tuple) else (label,)
            record = {"by": "+".join(keys), "bucket": "+".join(names), **contribution(g)}
            for key in [
                "ret_1",
                "ret_300",
                "ret_1800",
                "ret_3600",
                "mae",
                "mfe",
                "positive_fraction",
                "volume5",
                "depth",
                "spread",
                "pressure",
                "microprice",
                "rv30",
                "weighted_entry_delay",
                "timing_cost",
                "exit_path",
                "net_target",
                "marketable_depth",
                "prior_ret",
            ]:
                record[key] = g[key].mean()
            for q in [0.1, 0.5, 0.9]:
                record[f"mark_q{int(q * 100)}"] = g.ret_1800.quantile(q)
            rows.append(record)
    return pd.DataFrame(rows)


def signing_table(study):
    rows = []
    for (s, k), g in study.features.groupby(["symbol", "kind"]):
        rows.append(
            {
                "symbol": s,
                "kind": k,
                "observations": len(g),
                "window_records": g.events_checked.sum(),
                "prints": g.prints.sum(),
                "shares": g.total_qty.sum(),
                "median_seconds_valid": g.valid_samples.median(),
                "native_avg": g.direct_coverage.mean(),
                "inferred_avg": g.inferred_coverage.mean(),
                "native_weighted": g.native_qty.sum() / g.total_qty.sum(),
                "inferred_weighted": g.inferred_qty.sum() / g.total_qty.sum(),
                "common_fraction": g.both_qty.sum() / g.total_qty.sum(),
                "tie_fraction": g.same_timestamp_qty.sum() / g.total_qty.sum(),
                "agreement_common": g.agree_qty.sum() / g.both_qty.sum(),
                "pressure_corr": g.pressure.corr(g.native_pressure),
            }
        )
    return pd.DataFrame(rows)
