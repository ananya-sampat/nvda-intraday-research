"""Training instability, calendar influence and fixed-forecast repricing diagnostics."""

import numpy as np
import pandas as pd

from ai_hft.alpha.features import CFG
from ai_hft.alpha_review.choices import PLAN, folds


def block_weights(n, draws, block, seed):
    """Randomize the position of contiguous block boundaries, keeping every date in order."""
    if min(n, draws, block) < 1 or block > n:
        raise ValueError("Invalid dimensions")
    rng = np.random.default_rng(seed)
    offset = rng.integers(0, block, size=(draws, 1))
    group = (np.arange(n)[None, :] + offset) // block
    return np.take_along_axis(rng.exponential(size=(draws, group.max() + 1)), group, axis=1)


def refit_paths(data, calendar, weights, omit=None):
    """Weighted univariate ridge. No later outcomes, imputations, rankings or gates."""
    if (
        weights.ndim != 2
        or weights.shape[1] != len(calendar)
        or not np.all(np.isfinite(weights) & (weights > 0))
    ):
        raise ValueError("Need positive weights on the full calendar")
    obs = pd.Index(calendar).get_indexer(data.date)
    if np.any(obs < 0):
        raise ValueError("Orphan opportunity")
    x = data[PLAN["target"]].to_numpy(dtype=float)
    y = data.net_target.to_numpy(dtype=float)
    if not np.isfinite(x + y).all():
        raise ValueError("Missing queue or target")
    pred = []
    base = []
    indices = []
    slopes = []
    for _, _, train, test in folds(data, calendar, omit):
        fit = weights[:, obs[train]]
        fit = fit * (len(train) / fit.sum(1))[:, None]
        center = (fit @ x[train]) / len(train)
        alpha = fit @ y[train] / len(train)
        delta = x[train] - center[:, None]
        sigma = np.sqrt((fit * delta**2).sum(1) / len(train))
        if (sigma <= 0).any():
            raise ValueError("No training dispersion")
        z = delta / sigma[:, None]
        beta = (fit * z * (y[train] - alpha[:, None])).sum(1) / (
            (fit * z**2).sum(1) + CFG["ridge_alpha"]
        )
        slopes.append(beta)
        pred.append(alpha[:, None] + beta[:, None] * ((x[test] - center[:, None]) / sigma[:, None]))
        base.append(np.repeat(alpha[:, None], len(test), axis=1))
        indices.extend(test)
    return np.array(indices), np.column_stack(pred), np.column_stack(base), np.column_stack(slopes)


def relative_skill(y, forecast, baseline, weight=1.0):
    if (
        not np.isfinite(y).all()
        or not np.isfinite(forecast).all()
        or not np.isfinite(baseline).all()
    ):
        raise ValueError("Non-finite score path")
    a = (weight * (forecast - y) ** 2).sum(axis=-1)
    b = (weight * (baseline - y) ** 2).sum(axis=-1)
    if np.any(b <= 0):
        raise ValueError("Degenerate loss")
    return 1 - a / b


def month_influence(data, calendar, forecasts):
    results = []
    paths = forecasts[forecasts.outcome.eq("net_target")].set_index("date")
    for m in [None, *sorted({d[:7] for d in calendar})]:
        idx, pred, c, slopes = refit_paths(data, calendar, np.ones((1, len(calendar))), omit=m)
        sample = data.iloc[idx]
        outcomes = sample.net_target.to_numpy()
        previous = paths.loc[sample.date]
        if m is None:
            np.testing.assert_allclose(pred[0], previous[PLAN["target"]], atol=1e-9)
            np.testing.assert_allclose(c[0], previous.benchmark, atol=1e-9)
        results.append(
            {
                "omitted": m or "none",
                "scores": len(idx),
                "retrained_gain": relative_skill(outcomes, pred, c)[0],
                "same_path_gain": relative_skill(
                    outcomes, previous[PLAN["target"]].to_numpy(), previous.benchmark.to_numpy()
                ),
                "min_slope": slopes.min(),
                "max_slope": slopes.max(),
            }
        )
    return pd.DataFrame(results)


def stress(data, calendar):
    w = block_weights(len(calendar), CFG["draws"], CFG["blocks"], CFG["boot_seed"])
    idx, pred, c, beta = refit_paths(data, calendar, w)
    outcome = data.net_target.iloc[idx].to_numpy()
    test_w = w[:, pd.Index(calendar).get_indexer(data.date.iloc[idx])]
    results = []
    for label, loss_weight in [("training_only", 1.0), ("training_and_scores", test_w)]:
        gain = relative_skill(outcome, pred, c, loss_weight)
        low, med, hi = np.quantile(gain, [0.025, 0.5, 0.975])
        results.append(
            {
                "perturbation": label,
                "sessions": len(calendar),
                "scores": len(idx),
                "draws": len(w),
                "block": CFG["blocks"],
                "p025": low,
                "median": med,
                "p975": hi,
                "fraction_nonpositive": float(np.mean(gain <= 0)),
                "all_slopes_negative": float(np.mean((beta < 0).all(axis=1))),
            }
        )
    return pd.DataFrame(results)


def repricing(data, forecasts):
    frames = forecasts[forecasts.outcome.eq("net_target")]
    d = data.set_index("date").loc[frames.date]
    if not d.entry.gt(0).all():
        raise ValueError("Unfilled repricing comparison")
    pred = frames[PLAN["target"]].to_numpy()
    base = frames.benchmark.to_numpy()
    out = []
    for policy in PLAN["repricing"]:
        y = (1e4 * d[policy] / d.entry).to_numpy()
        if policy == "y05":
            np.testing.assert_allclose(y, frames.actual, atol=1e-9)
        out.append(
            {
                "actual_cost_case": policy,
                "scores": len(y),
                "mean_actual_bp": y.mean(),
                "mean_forecast_bp": pred.mean(),
                "constant_mse": np.mean((y - base) ** 2),
                "forecast_mse": np.mean((y - pred) ** 2),
                "gain": relative_skill(y, pred, base),
                "mae_bp": np.mean(np.abs(y - pred)),
            }
        )
    return pd.DataFrame(out)
