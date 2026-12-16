"""Low-dimensional, training-only optimal stopping primitives for ORB research.

The models estimate physical-measure conditional trading outcomes. They are not
risk-neutral prices, and returned actions are decisions at the current timestamp.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ENTRY_FEATURES = (
    "elapsed_minutes",
    "signed_distance_from_boundary_bps",
    "signed_1m_return_bps",
    "trailing_5m_realized_volatility_bps",
    "spread_bps",
    "top_of_book_imbalance",
)
EXIT_FEATURES = (
    "signed_open_pnl_bps",
    "signed_1m_return_bps",
    "signed_5m_return_bps",
    "trailing_5m_realized_volatility_bps",
    "spread_bps",
    "top_of_book_imbalance",
    "elapsed_minutes",
)


def _path_arrays(frame):
    time_ns = frame.index.as_unit("ns").asi8
    mid = frame["nvda_mid"].to_numpy(dtype=float)
    valid = frame["nvda_quote_valid"].to_numpy(dtype=bool)
    age = frame["nvda_quote_age_ms"].to_numpy(dtype=float)
    spread = frame["nvda_spread_bps"].to_numpy(dtype=float)
    imbalance = frame["nvda_imbalance"].to_numpy(dtype=float)
    return time_ns, mid, valid, age, spread, imbalance


def _index_at(time_ns: np.ndarray, stamp: int) -> int:
    index = int(np.searchsorted(time_ns, stamp, side="right") - 1)
    if index < 0 or stamp - time_ns[index] > 1_000_000_000:
        raise ValueError("No sufficiently fresh one-second observation at decision time")
    return index


def _rv_bps(mid: np.ndarray, index: int, seconds: int = 300) -> float:
    start = max(0, index - seconds)
    values = mid[start : index + 1]
    if len(values) < seconds // 2 or not np.isfinite(values).all() or (values <= 0).any():
        return np.nan
    return float(np.sqrt(np.square(np.diff(np.log(values))).sum()) * 10_000.0)


def build_entry_path(frame, signal_ns: int, direction: int, boundary: float, width: float):
    """Causal one-minute state sequence and fixed signal-deadline barrier labels."""
    time_ns, mid, valid, age, spread, imbalance = _path_arrays(frame)
    states, returns, indices, decision_ns = [], [], [], []
    deadline_ns = signal_ns + 1800 * 1_000_000_000
    deadline_index = _index_at(time_ns, deadline_ns)
    for step in range(11):
        stamp = signal_ns + step * 60 * 1_000_000_000
        ix = _index_at(time_ns, stamp)
        current = mid[ix]
        prior = mid[ix - 60] if ix >= 60 else np.nan
        distance = direction * (current - boundary) / current * 10_000 if current > 0 else np.nan
        state = [
            float(step),
            float(distance),
            float(direction * (current / prior - 1) * 10_000)
            if np.isfinite(prior) and prior > 0 and np.isfinite(current)
            else np.nan,
            _rv_bps(mid, ix),
            float(spread[ix]),
            float(imbalance[ix]),
        ]
        good = valid[ix] and np.isfinite(age[ix]) and age[ix] <= 2000 and current > 0
        if not good:
            state = [np.nan] * len(ENTRY_FEATURES)
        if stamp >= deadline_ns:
            raise ValueError("Entry decision must precede its fixed deadline")
        payoff, reason = barrier_markout(mid, ix, deadline_index, direction)
        states.append(state)
        returns.append(payoff)
        indices.append(ix)
        decision_ns.append(stamp)
    return {
        "states": np.asarray(states, dtype=float),
        "gross_values_bps": np.asarray(returns, dtype=float),
        "barrier_reason": reason,
        "indices": np.asarray(indices, dtype=int),
        "decision_ns": np.asarray(decision_ns, dtype=np.int64),
        "boundary": float(boundary),
        "width": float(width),
        "signal_ns": int(signal_ns),
        "direction": int(direction),
    }


def entry_exit_state(frame, signal_ns: int, direction: int, reference_mid: float, stamp_ns: int):
    """Current exit state; every input is observed no later than ``stamp_ns``."""
    time_ns, mid, valid, age, spread, imbalance = _path_arrays(frame)
    ix = _index_at(time_ns, int(stamp_ns))
    current = mid[ix]
    one = mid[ix - 60] if ix >= 60 else np.nan
    five = mid[ix - 300] if ix >= 300 else np.nan
    if (
        not valid[ix]
        or not np.isfinite(age[ix])
        or age[ix] > 2000
        or not np.isfinite(current)
        or current <= 0
        or not np.isfinite(reference_mid)
        or reference_mid <= 0
    ):
        return np.full(len(EXIT_FEATURES), np.nan)
    return np.asarray(
        [
            direction * (current / reference_mid - 1.0) * 10_000.0,
            direction * (current / one - 1.0) * 10_000.0
            if np.isfinite(one) and one > 0
            else np.nan,
            direction * (current / five - 1.0) * 10_000.0
            if np.isfinite(five) and five > 0
            else np.nan,
            _rv_bps(mid, ix),
            spread[ix],
            imbalance[ix],
            (stamp_ns - signal_ns) / 60_000_000_000.0,
        ],
        dtype=float,
    )


def exit_training_path(frame, entry_ns: int, direction: int, approximate_entry_mid: float):
    """Training-only exit states 5–29 minutes after estimated first fill."""
    time_ns, mid, valid, age, _, _ = _path_arrays(frame)
    states, outcomes = [], []
    for minute in range(5, 30):
        stamp = entry_ns + minute * 60 * 1_000_000_000
        ix = _index_at(time_ns, stamp)
        future = _index_at(time_ns, stamp + 300 * 1_000_000_000)
        if (
            not valid[ix]
            or not valid[future]
            or age[ix] > 2000
            or age[future] > 2000
            or mid[ix] <= 0
            or mid[future] <= 0
            or approximate_entry_mid <= 0
        ):
            continue
        states.append(entry_exit_state(frame, entry_ns, direction, approximate_entry_mid, stamp))
        outcomes.append(direction * (mid[future] / mid[ix] - 1.0) * 10_000.0)
    if not states:
        return np.empty((0, len(EXIT_FEATURES))), np.empty(0)
    return np.asarray(states, dtype=float), np.asarray(outcomes, dtype=float)


@dataclass(frozen=True)
class StoppingModels:
    """Entry and continuation regressions, ordered from the last decision to the first."""

    entry: tuple
    continuation: tuple
    max_step: int


def barrier_markout(
    mid: np.ndarray,
    entry_index: int,
    deadline_index: int,
    direction: int,
    stop_bps: float = 80.0,
    target_bps: float = 160.0,
) -> tuple[float, str]:
    """Signed gross midpoint return to first hard barrier or a fixed deadline.

    This is a training label only. The live decision uses the fitted conditional
    expectation; the future path used here is never made available to a policy.
    """
    prices = np.asarray(mid, dtype=float)
    if direction not in {-1, 1} or not 0 <= entry_index <= deadline_index < len(prices):
        raise ValueError("Invalid path interval or direction")
    entry = prices[entry_index]
    if not np.isfinite(entry) or entry <= 0:
        raise ValueError("Entry midpoint must be finite and positive")
    path = prices[entry_index : deadline_index + 1]
    if not np.isfinite(path).all() or (path <= 0).any():
        raise ValueError("Barrier path contains invalid prices")
    signed_bps = direction * (path / entry - 1.0) * 10_000.0
    stop = np.flatnonzero(signed_bps <= -stop_bps)
    target = np.flatnonzero(signed_bps >= target_bps)
    candidates = [(int(stop[0]), "stop")] if len(stop) else []
    candidates += [(int(target[0]), "target")] if len(target) else []
    if candidates:
        offset, reason = min(candidates)
        return float(signed_bps[offset]), reason
    return float(signed_bps[-1]), "deadline"


def _ridge(alpha: float):
    return make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        Ridge(alpha=alpha),
    )


def fit_stopping_models(
    states: np.ndarray,
    net_entry_values: np.ndarray,
    *,
    alpha: float = 10.0,
) -> StoppingModels:
    """Fit discrete-time least-squares Monte Carlo continuation estimates.

    Rows are independent opportunity sessions; the second dimension is the
    ordered decision step. Backward targets use only the supplied training paths.
    """
    x = np.asarray(states, dtype=float)
    y = np.asarray(net_entry_values, dtype=float)
    if x.ndim != 3 or y.ndim != 2 or x.shape[:2] != y.shape:
        raise ValueError("Expected states=(sessions, steps, features) and values=(sessions, steps)")
    if x.shape[0] < 2 or x.shape[1] < 1 or not np.isfinite(y).all():
        raise ValueError("Insufficient or invalid training paths")
    n_steps = x.shape[1]
    entry_models = [None] * n_steps
    continuation_models = [None] * n_steps

    for step in range(n_steps):
        model = _ridge(alpha)
        model.fit(x[:, step, :], y[:, step])
        entry_models[step] = model

    # At the terminal decision, exercise only when expected net value is positive.
    value_next = np.maximum(y[:, -1], 0.0)
    for step in range(n_steps - 2, -1, -1):
        model = _ridge(alpha)
        model.fit(x[:, step, :], value_next)
        continuation_models[step] = model
        continuation = model.predict(x[:, step, :])
        value_next = np.maximum.reduce([np.zeros_like(continuation), y[:, step], continuation])
    return StoppingModels(tuple(entry_models), tuple(continuation_models), n_steps - 1)


def stopping_decision(model: StoppingModels, state: np.ndarray, step: int) -> dict:
    """Choose enter, wait, or abandon from current state only."""
    if not 0 <= step <= model.max_step:
        raise ValueError("Decision step is outside the fitted horizon")
    x = np.asarray(state, dtype=float).reshape(1, -1)
    if not np.isfinite(x).any():
        return {
            "action": "abandon" if step == model.max_step else "wait",
            "entry_value_bps": np.nan,
            "continuation_value_bps": np.nan,
        }
    enter_value = float(model.entry[step].predict(x)[0])
    if step == model.max_step:
        wait_value = 0.0
        action = "enter" if enter_value > 0.0 else "abandon"
    else:
        wait_value = float(model.continuation[step].predict(x)[0])
        action = "enter" if enter_value > max(0.0, wait_value) else "wait"
    return {"action": action, "entry_value_bps": enter_value, "continuation_value_bps": wait_value}


def first_stopping_time(model: StoppingModels, states: np.ndarray) -> tuple[int | None, list[dict]]:
    """Simulate the policy sequentially; return first entry step or abandonment."""
    path = np.asarray(states, dtype=float)
    if path.ndim != 2 or path.shape[0] != model.max_step + 1:
        raise ValueError("State path does not match the fitted horizon")
    decisions = []
    for step, state in enumerate(path):
        result = stopping_decision(model, state, step)
        decisions.append({"step": step, **result})
        if result["action"] == "enter":
            return step, decisions
        if result["action"] == "abandon":
            return None, decisions
    return None, decisions


def fit_exit_model(states: np.ndarray, next_markouts_bps: np.ndarray, alpha: float = 10.0):
    """Fit a causal conditional five-minute continuation markout model."""
    x = np.asarray(states, dtype=float)
    y = np.asarray(next_markouts_bps, dtype=float)
    if x.ndim != 2 or y.ndim != 1 or len(x) != len(y) or len(y) < 20:
        raise ValueError("Exit model needs at least 20 aligned training states")
    if not np.isfinite(y).all():
        raise ValueError("Exit targets must be finite")
    model = _ridge(alpha)
    model.fit(x, y)
    return model
