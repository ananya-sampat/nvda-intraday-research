"""Analytical precision of a two-half forecast comparison. No market data or execution."""

from functools import lru_cache
from math import exp, isfinite, pi, sqrt

from scipy.integrate import quad
from scipy.optimize import brentq
from scipy.special import ndtr, ndtri


def probability(delta, first=0.5, size=0.05):
    """Normal reference probability for one lower bound and two positive half gains.

    Conditional on fixed forecast increments, the half scores are independent unit
    normals with means sqrt(first)*delta and sqrt(1-first)*delta. Rotate to their
    total and an independent contrast. Conditional on total t, both half scores are
    positive exactly when -r*t < contrast < t/r. Integrate over t above the cutoff.
    """
    if not isfinite(delta) or not 0 < first < 1 or not 0 < size < 0.5:
        raise ValueError("Invalid standardized shift, half information or one-sided size")
    cutoff = float(-ndtri(size))
    r = sqrt(first / (1 - first))

    def integrand(z):
        total = z + delta
        both = ndtr(total / r) - ndtr(-r * total)
        return exp(-0.5 * z**2) * both / sqrt(2 * pi)

    # Integration is in centered units. The omitted absolute normal mass is below 4e-33.
    lo = max(-12.0, cutoff - delta)
    if lo >= 12:
        return 0.0
    value, error = quad(integrand, lo, 12.0, epsabs=1e-13, epsrel=1e-12)
    if error > 1e-10 or not isfinite(value):
        raise ArithmeticError("Insufficient quadrature precision")
    return min(max(value, 0.0), 1.0)


@lru_cache(maxsize=32)
def required_shift(first, size, target):
    if not 0 < target < 1:
        raise ValueError("Invalid power target")
    return brentq(lambda delta: probability(delta, first, size) - target, -12.0, 32.0)


def assess(n, increment, noise, kappa, first=0.5, size=0.05, target=0.8):
    """Return population loss reduction and conditional precision, never a fitted slope."""
    if (
        not isinstance(n, int)
        or n < 2
        or not all(isfinite(x) for x in [increment, noise, kappa])
        or min(increment, noise) <= 0
    ):
        raise ValueError("Require a finite positive design scale and a paired count")
    se = noise / (increment * sqrt(n))
    delta = (kappa - 0.5) / se
    gain = (2 * kappa - 1) / (kappa**2 + (noise / increment) ** 2)
    return {
        "paired": n,
        "first_half_information": first,
        "increment_rms_bp": increment,
        "noise_rms_bp": noise,
        "kappa": kappa,
        "expected_loss_reduction_fraction": gain,
        "reference_se_kappa": se,
        "reference_probability": probability(delta, first, size),
        "required_kappa": 0.5 + se * required_shift(first, size, target),
    }
