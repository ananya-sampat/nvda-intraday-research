"""Mathematical and causality checks for the exploratory Gaussian HMM."""

import numpy as np

from scripts.run_regime_conditioned import GaussianHMM


def test_forward_filter_uses_only_current_and_prior_observations():
    rng = np.random.default_rng(20261213)
    x = np.r_[rng.normal(-1, 0.25, (45, 2)), rng.normal(1, 0.3, (45, 2))]
    x[10::7] = np.nan  # sessions without a breakout have a missing emission
    model = GaussianHMM(restarts=2, max_iter=80, seed=44).fit(x[:70])

    prefix = model.filter_sequence(x[70:80], start=model.last_filtered)
    changed_future = x[70:80].copy()
    changed_future[7:] = 50.0
    altered = model.filter_sequence(changed_future, start=model.last_filtered)

    np.testing.assert_allclose(prefix[:7], altered[:7], rtol=0, atol=1e-12)
    np.testing.assert_allclose(prefix.sum(axis=1), 1.0, rtol=0, atol=1e-12)


def test_missing_emission_advances_state_without_lookahead():
    rng = np.random.default_rng(43)
    x = np.r_[rng.normal(-0.8, 0.2, (40, 2)), rng.normal(0.8, 0.2, (40, 2))]
    model = GaussianHMM(restarts=2, max_iter=80, seed=9).fit(x[:60])
    one = model.filter_sequence(np.array([[np.nan, np.nan]]), start=model.last_filtered)
    two = model.filter_sequence(np.array([[np.nan, np.nan], [0.9, 0.8]]), start=model.last_filtered)
    np.testing.assert_allclose(one[0], two[0], rtol=0, atol=1e-12)
    assert model.high_state != model.low_state
    assert np.allclose(model.transition.sum(axis=1), 1.0)
