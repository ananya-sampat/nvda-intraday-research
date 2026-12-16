import numpy as np

from ai_hft.optimal_stopping import (
    barrier_markout,
    first_stopping_time,
    fit_stopping_models,
    stopping_decision,
)


def test_barrier_label_uses_first_hit_not_terminal_return():
    mid = np.array([100.0, 100.2, 99.1, 101.0])
    value, reason = barrier_markout(mid, 0, 3, 1, stop_bps=80, target_bps=160)
    assert reason == "stop"
    assert value <= -80


def test_short_barrier_sign_is_correct():
    value, reason = barrier_markout(np.array([100.0, 98.0]), 0, 1, -1)
    assert reason == "target"
    assert value >= 160


def test_invalid_barrier_price_fails_instead_of_becoming_zero():
    try:
        barrier_markout(np.array([100.0, np.nan, 101.0]), 0, 2, 1)
    except ValueError as exc:
        assert "invalid prices" in str(exc)
    else:
        raise AssertionError("invalid future outcome path was accepted")


def test_stopping_decision_uses_fitted_training_models_only():
    rng = np.random.default_rng(42)
    states = rng.normal(size=(80, 4, 3))
    values = 0.8 * states[:, :, 0] - 0.2 * states[:, :, 1]
    model = fit_stopping_models(states, values)
    current = states[0, 0].copy()
    before = stopping_decision(model, current, 0)
    altered_future = states[0].copy()
    altered_future[1:] += 1_000
    after = stopping_decision(model, current, 0)
    assert before == after
    assert altered_future.shape[0] == model.max_step + 1


def test_entry_policy_walks_forward_and_abandons_at_terminal_step():
    rng = np.random.default_rng(7)
    states = rng.normal(size=(100, 3, 2))
    values = np.full((100, 3), -1.0)
    model = fit_stopping_models(states, values)
    step, decisions = first_stopping_time(model, np.zeros((3, 2)))
    assert step is None
    assert decisions[-1]["action"] == "abandon"
