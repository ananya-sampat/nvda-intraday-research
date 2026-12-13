"""Repeat feature selection within each training fold, keeping all test outcomes."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from ai_hft.alpha.evaluation import EST
from ai_hft.alpha.features import CFG
from ai_hft.alpha.inference import centered_bounds, counts, ratio_boot
from ai_hft.alpha.mechanisms import PREDICTORS

SPEC = Path("configs/alpha_review.json")
PLAN = json.loads(SPEC.read_text())
EXTRA = PLAN["timing_additions"]
VARIABLES = [*PREDICTORS, *EXTRA]
LABELS = PLAN["labels"]
SUBSTITUTE = {
    "pre_confirmation": "queue_early",
    "confirmation": "queue_last_min",
    "total": "microprice",
}


def folds(data, calendar, omit=None):
    """Indices always refer to original sessions, including idle and embargo days."""
    if calendar != sorted(set(calendar)) or not data.date.isin(calendar).all():
        raise ValueError("Calendar mismatch")
    if data.date.duplicated().any() or not data.date.is_monotonic_increasing:
        raise ValueError("One ordered opportunity per date required")
    test_months = sorted({d[:7] for d in calendar if d >= EST["evaluation_start"]})
    keep = (
        np.ones(len(data), dtype=bool)
        if omit is None
        else ~data.date.str.startswith(omit).to_numpy()
    )
    for m in test_months:
        if m == omit:
            continue
        before = [d for d in calendar if d[:7] < m]
        cutoff = before[-CFG["embargo_sessions"]]
        train = np.flatnonzero(keep & data.date.lt(cutoff).to_numpy())
        test = np.flatnonzero(keep & data.date.str.startswith(m).to_numpy())
        if len(train) < EST["min_training_trades"] or not len(test):
            raise ValueError(f"Insufficient support in {m}")
        yield m, cutoff, train, test


def rank_inputs(x, y):
    """Training-only Spearman for each column. Missing observations drop in pairs."""
    if x.ndim != 2 or y.ndim != 1 or len(x) != len(y):
        raise ValueError("Training shape mismatch")
    correlations = []
    for col in x.T:
        ok = np.isfinite(col) & np.isfinite(y)
        if ok.sum() < EST["min_training_trades"] or np.ptp(col[ok]) == 0 or np.ptp(y[ok]) == 0:
            raise ValueError("Too little rank support")
        a = rankdata(col[ok])
        b = rankdata(y[ok])
        correlations.append(np.corrcoef(a, b)[0, 1])
    return np.array(correlations)


def ridge_columns(train, y, test):
    """Each standardized column is a separate regression with an unpenalized intercept."""
    if not np.isfinite(y).all() or np.isinf(train).any() or np.isinf(test).any():
        raise ValueError("Invalid training or scoring values")
    if not np.isfinite(train).any(axis=0).all():
        raise ValueError("Empty predictor")
    medians = np.nanmedian(train, axis=0)
    x = np.where(np.isnan(train), medians, train)
    future = np.where(np.isnan(test), medians, test)
    mu = x.mean(axis=0)
    scale = x.std(axis=0)
    if np.any(scale <= 0):
        raise ValueError("Constant training predictor")
    z = (x - mu) / scale
    alpha = y.mean()
    beta = (z.T @ (y - alpha)) / ((z * z).sum(axis=0) + CFG["ridge_alpha"])
    return alpha + (future - mu) / scale * beta


def monthly(data, calendar):
    """Score every eligible opportunity, including those rejected earlier by trading gates."""
    pieces = []
    choices = []
    x = data[VARIABLES].to_numpy(dtype=float)
    for m, cutoff, train, test in folds(data, calendar):
        for label in LABELS:
            y = data[label].to_numpy(dtype=float)
            rho = rank_inputs(x[train, : len(PREDICTORS)], y[train])
            rank_order = np.argsort(-np.abs(rho), kind="stable")
            pick = rank_order[0]
            target = PREDICTORS.index(PLAN["target"])
            order = int(np.flatnonzero(rank_order == target)[0] + 1)
            matrix = ridge_columns(x[train], y[train], x[test])
            part = pd.DataFrame(matrix, columns=VARIABLES)
            part["date"] = data.date.iloc[test].to_numpy()
            part["screen_then_fit"] = matrix[:, pick]
            part["outcome"] = label
            part["benchmark"] = y[train].mean()
            part["actual"] = y[test]
            pieces.append(part)
            choices.append(
                {
                    "month": m,
                    "outcome": label,
                    "embargo": cutoff,
                    "last_train": data.date.iloc[train[-1]],
                    "training": len(train),
                    "scored": len(test),
                    "picked": PREDICTORS[pick],
                    "picked_rho": rho[pick],
                    "queue_early_rank": order,
                    "queue_early_rho": rho[target],
                }
            )
    scores = pd.concat(pieces, ignore_index=True)
    if scores.duplicated(["outcome", "date"]).any():
        raise ValueError("Repeated score")
    return scores, pd.DataFrame(choices)


def losses(forecasts, prior):
    """Add only the four already-recorded multivariate paths. Keep the paired loss calendar."""
    aa = {}
    bb = {}
    days = prior.date.tolist()
    if len(set(days)) != len(days) or days != sorted(days):
        raise ValueError("Forecast dates are not a chronological key")
    for label in LABELS:
        frame = forecasts[forecasts.outcome.eq(label)]
        if frame.date.tolist() != days:
            raise ValueError("Different validation decisions")
        truth = frame.actual.to_numpy()
        mean = frame.benchmark.to_numpy()
        expected = prior.baseline_gross if label == "ret_1800" else prior.baseline_net
        np.testing.assert_allclose(prior[label], truth, atol=1e-9, rtol=0)
        np.testing.assert_allclose(expected, mean, atol=1e-9, rtol=0)
        paths = {n: frame[n].to_numpy() for n in [*VARIABLES, "screen_then_fit"]}
        for k in PLAN["models"]:
            if (label == "ret_1800") == (k == "ridge_gross"):
                paths[k] = prior[k].to_numpy()
        for n, pred in paths.items():
            aa[n, label] = (truth - pred) ** 2
            bb[n, label] = (truth - mean) ** 2
    if len(aa) != 82:
        raise ValueError("The review has an unexpected number of contrasts")
    a, b = np.column_stack(list(aa.values())), np.column_stack(list(bb.values()))
    if not np.isfinite(a + b).all() or (b.sum(axis=0) <= 0).any():
        raise ValueError("Invalid squared errors")
    return pd.DataFrame(aa.keys(), columns=["test", "outcome"]), a, b


def simultaneous(forecasts, prior, late, published):
    names, a, b = losses(forecasts, prior)
    idx = pd.Index(late).get_indexer(prior.date)
    if (idx < 0).any() or late != sorted(set(late)):
        raise ValueError("Unmatched late sessions")
    point = 1 - a.sum(axis=0) / b.sum(axis=0)
    tables = []
    for block in PLAN["block_lengths"]:
        w = counts(len(late), block)[:, idx]
        draws = 1 - ratio_boot(w, a, b)
        stats = centered_bounds(point, draws)
        if block == CFG["blocks"]:
            # The historical subfamily must match before additional comparisons enter.
            keys = pd.MultiIndex.from_frame(names)
            expected = published.assign(test=published.test.replace(SUBSTITUTE))
            columns = keys.get_indexer(pd.MultiIndex.from_frame(expected[["test", "outcome"]]))
            if len(set(columns)) != 16 or min(columns) < 0:
                raise ValueError("Unmatched original forecasts")
            narrow = centered_bounds(point[columns], draws[:, columns])
            np.testing.assert_allclose(narrow, expected[narrow.columns], rtol=1e-9, atol=1e-10)
        tables.append(
            pd.concat([names, stats], axis=1).assign(
                block=block, decisions=len(prior), sessions=len(late), family=len(names)
            )
        )
    return pd.concat(tables, ignore_index=True)
