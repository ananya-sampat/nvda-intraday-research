"""Low-dimensional cointegration and threshold error-correction diagnostics."""

from __future__ import annotations

from ai_hft.compat import strict_zip

from dataclasses import dataclass

import numpy as np
from scipy.optimize import nnls


def ols(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Least-squares coefficients and residuals."""
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    return beta, y - x @ beta


def adf(values: np.ndarray, lags: int = 1, *, intercept: bool = True) -> float:
    """ADF t statistic on the lagged level with fixed lag length."""
    delta = np.diff(values)
    y = delta[lags:]
    columns = [values[lags:-1]]
    if intercept:
        columns.append(np.ones(len(y)))
    columns.extend(delta[lags - j : -j] for j in range(1, lags + 1))
    x = np.column_stack(columns)
    beta, errors = ols(x, y)
    variance = errors @ errors / (len(y) - x.shape[1])
    return float(beta[0] / np.sqrt(variance * np.linalg.pinv(x.T @ x)[0, 0]))


def kpss(values: np.ndarray, lags: int = 4) -> float:
    """Intercept-only KPSS statistic using Bartlett long-run variance."""
    residual = values - values.mean()
    n = len(residual)
    variance = residual @ residual / n
    for lag in range(1, lags + 1):
        variance += 2 * (1 - lag / (lags + 1)) * (residual[lag:] @ residual[:-lag]) / n
    return float(np.square(residual.cumsum()).sum() / (n * n * variance))


@dataclass(frozen=True)
class Equilibrium:
    intercept: float
    left: float
    right: float
    knot: float

    def residual(self, values: np.ndarray) -> np.ndarray:
        """Use fixed contemporaneous price inputs and archived coefficients."""
        x = values[:, 1] - self.knot
        return (
            values[:, 0]
            - self.intercept
            - self.left * np.minimum(x, 0)
            - self.right * np.maximum(x, 0)
        )


def equilibrium(values: np.ndarray, *, nonlinear: bool = False) -> Equilibrium:
    """Fit an intercept and either one slope or a monotone continuous two-slope hinge."""
    y, x = values.T
    knot = float(x.mean() if not nonlinear else np.median(x))
    shifted = x - knot
    if not nonlinear:
        params, _ = ols(np.column_stack([np.ones(len(x)), shifted]), y)
        return Equilibrium(float(params[0]), float(params[1]), float(params[1]), knot)
    basis = np.column_stack([np.minimum(shifted, 0), np.maximum(shifted, 0)])
    center = basis.mean(axis=0)
    slopes, _ = nnls(basis - center, y - y.mean())
    return Equilibrium(float(y.mean() - center @ slopes), float(slopes[0]), float(slopes[1]), knot)


def blocks(count: int, length: int, rng: np.random.Generator) -> np.ndarray:
    """Circular moving-block indices for paired data."""
    starts = rng.integers(0, count, size=int(np.ceil(count / length)))
    return ((starts[:, None] + np.arange(length)) % count).ravel()[:count]


@dataclass(frozen=True)
class Correction:
    threshold: float
    below: float
    above: float

    def predict(self, residual: np.ndarray) -> np.ndarray:
        """Expected residual movement outside a symmetric no-adjustment band."""
        return -self.below * np.minimum(residual + self.threshold, 0) - self.above * np.maximum(
            residual - self.threshold, 0
        )


def fit_correction(current: np.ndarray, change: np.ndarray, *, threshold: bool) -> Correction:
    """Select a trimmed finite threshold grid and constrain each correction speed to [0, 1]."""
    candidates = np.quantile(np.abs(current), [0.35, 0.50, 0.65]) if threshold else [0.0]
    best = None
    loss = np.inf
    for gap in candidates:
        neg = -np.minimum(current + gap, 0) if threshold else -current
        pos = -np.maximum(current - gap, 0) if threshold else neg
        if threshold and min(np.count_nonzero(neg), np.count_nonzero(pos)) < max(
            5, 0.08 * len(current)
        ):
            continue
        grid = [neg, pos]

        def speed(x: np.ndarray) -> float:
            denominator = x @ x
            return float(np.clip((x @ change) / denominator, 0, 1)) if denominator else 0.0

        estimated = Correction(float(gap), speed(grid[0]), speed(grid[1]))
        error = float(np.square(change - estimated.predict(current)).sum())
        if error < loss:
            best, loss = estimated, error
    return best if best is not None else Correction(0.0, 0.0, 0.0)


def search_statistic(values: np.ndarray) -> float:
    """Maximum constrained threshold fit gain against no level correction."""
    gains = []
    for nonlinear in (False, True):
        residual = equilibrium(values, nonlinear=nonlinear).residual(values)
        change = np.diff(residual)
        # Remove daily drift in both the null and fitted regression.
        change = change - change.mean()
        fit = fit_correction(residual[:-1], change, threshold=True)
        base = np.square(change).sum()
        gains.append(float(1 - np.square(change - fit.predict(residual[:-1])).sum() / base))
    return max(gains)


def unit_root_bootstrap(values: np.ndarray, iterations: int = 999) -> dict:
    """Simulate no-cointegration paired integrated paths and redo the complete fit/search."""
    rng = np.random.default_rng(6001)
    changes = np.diff(values, axis=0)
    actual = [
        adf(equilibrium(values).residual(values), intercept=False),
        adf(equilibrium(values, nonlinear=True).residual(values), intercept=False),
        search_statistic(values),
    ]
    sims = []
    for _ in range(iterations):
        sample = values[0] + np.vstack(
            [np.zeros(2), changes[blocks(len(changes), 5, rng)].cumsum(axis=0)]
        )
        sims.append(
            [
                adf(equilibrium(sample).residual(sample), intercept=False),
                adf(equilibrium(sample, nonlinear=True).residual(sample), intercept=False),
                search_statistic(sample),
            ]
        )
    trials = np.array(sims)
    exceed = [trials[:, 0] <= actual[0], trials[:, 1] <= actual[1], trials[:, 2] >= actual[2]]
    return {
        name: {"statistic": float(stat), "bootstrap_p": float((1 + hit.sum()) / (iterations + 1))}
        for name, stat, hit in strict_zip(
            ("linear_eg", "hinge_residual_adf", "threshold_search"), actual, exceed, strict=True
        )
    }


def break_scan(values: np.ndarray) -> tuple[int, float, float]:
    """Locate the largest trimmed two-segment SSE gain and bootstrap constant-beta residuals."""
    rng = np.random.default_rng(6002)
    x = np.column_stack([np.ones(len(values)), values[:, 1]])
    y = values[:, 0]
    _, residuals = ols(x, y)
    splits = range(int(0.25 * len(y)), int(0.75 * len(y)))

    def maximum(candidate: np.ndarray) -> tuple[int, float]:
        _, pooled = ols(x, candidate)
        total = pooled @ pooled
        gains = []
        for i in splits:
            _, left = ols(x[:i], candidate[:i])
            _, right = ols(x[i:], candidate[i:])
            gains.append(1 - (left @ left + right @ right) / total)
        j = int(np.argmax(gains))
        return splits[j], float(gains[j])

    split, observed = maximum(y)
    fitted = y - residuals
    exceed = sum(
        maximum(fitted + residuals[blocks(len(y), 5, rng)])[1] >= observed for _ in range(499)
    )
    return split, observed, (exceed + 1) / 500
