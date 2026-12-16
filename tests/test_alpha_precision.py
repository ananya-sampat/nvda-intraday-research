"""Exact algebra and independent quadrature for the public design exercise."""

import json
from hashlib import sha256
from math import exp, pi, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad
from scipy.special import ndtr, ndtri

from ai_hft.alpha_precision import assess, probability


def test_expected_loss_matches_direct_squared_errors():
    # A mathematical two-point residual distribution with the specified second moment.
    d = np.array([-2, -2, 2, 2], dtype=float)
    epsilon = np.array([-4, 4, -4, 4], dtype=float)
    for k in (0, 0.5, 0.75, 1, 1.5):
        y = k * d + epsilon
        x = assess(4, 2, 4, k)
        assert x["expected_loss_reduction_fraction"] == pytest.approx(
            1 - ((y - d) ** 2).sum() / (y**2).sum()
        )
        assert np.sign(x["expected_loss_reduction_fraction"]) == np.sign(k - 0.5)


def test_equal_expected_loss_with_even_information():
    # At zero shift, integral of phi(z)*(2 Phi(z)-1) from z_critical to infinity.
    for p in (0.01, 0.05, 0.1):
        assert probability(0, 0.5, p) == pytest.approx(p * (1 - p), abs=1e-12)


@pytest.mark.parametrize("first", [0.25, 0.5, 0.8])
def test_directly_integrate_independent_score_for_each_half(first):
    # Condition on the first unrotated half and integrate the survival function
    # of the second. No use of the production rotation in this calculation.
    a, b = sqrt(first), sqrt(1 - first)
    cutoff = ndtri(0.95)
    for delta in [-2, 0, 1.4, 3]:

        def density(t, delta=delta):
            boundary = max(0, (cutoff - a * t) / b)
            return exp(-0.5 * (t - a * delta) ** 2) / sqrt(2 * pi) * ndtr(b * delta - boundary)

        split = cutoff / a
        prob = (
            quad(density, 0, split, epsabs=1e-12)[0] + quad(density, split, np.inf, epsabs=1e-12)[0]
        )
        assert probability(delta, first) == pytest.approx(prob, abs=1e-11)
        assert probability(delta, 1 - first) == pytest.approx(prob, abs=1e-11)


def test_inversion_and_design_boundaries():
    for w in (0.25, 0.5):
        x = assess(186, 14.87, 72.32, 1, first=w)
        check = assess(186, 14.87, 72.32, x["required_kappa"], first=w)
        assert check["reference_probability"] == pytest.approx(0.8, abs=1e-11)
        assert x["required_kappa"] > 1.0
    for args in [(1, 1, 1, 1), (5, 0, 1, 1), (5, 1, np.nan, 1), (5, 1, 1, 1, 0)]:
        with pytest.raises(ValueError):
            assess(*args)


def test_published_planning_uses_only_frozen_aggregate_scales(archived_omissions):
    root = Path("results/alpha/review")
    record = json.loads((root / "precision.json").read_text())
    assert record["prospective_records_accessed"] == record["executed_orders"] == 0
    for p, h in (record["source_sha256"] | record["artifacts"]).items():
        assert "private" not in Path(p).parts
        if p in archived_omissions:
            assert not Path(p).exists()
            assert archived_omissions[p] == h
            continue
        assert sha256(Path(p).read_bytes()).hexdigest() == h
    table = pd.read_csv(root / "precision.csv")
    assert len(table) == record["rows"] == 54
    assert set(table.paired) == {150, 186, 252}
    assert table.reference_probability.between(0, 1).all()
    assert table.increment_rms_bp.nunique() == 1 and table.increment_rms_bp.min() > 0
    mse = (
        pd.read_csv(root / "repricing.csv").set_index("actual_cost_case").at["y05", "forecast_mse"]
    )
    assert "configs/alpha/frozen_shadow.json" in archived_omissions
    np.testing.assert_allclose(
        table.noise_rms_bp**2, np.where(table.scenario == "noisier", 2, 1) * mse
    )
    for _, g in table.groupby(["paired", "scenario"]):
        assert g.reference_probability.is_monotonic_increasing
        assert g.required_kappa.nunique() == 1
    q = table.query("scenario=='balanced' and kappa==1").sort_values("paired")
    np.testing.assert_allclose(q.reference_probability, [0.337473, 0.390594, 0.479942], atol=1e-6)
