"""Frozen signal *forecast* for non-trading prospective research. No external I/O or orders."""

import json
from pathlib import Path

import numpy as np

from ai_hft.alpha.features import CFG
from ai_hft.alpha.inference import counts, ratio_boot

FREEZE = Path("configs/alpha/frozen_shadow.json")


def specification(orb):
    """Generate the fixed full-history shadow coefficients exactly once."""
    x = orb.dropna(subset=["net_target"]).sort_values("date")
    if len(x) != 117 or x.date.max() != CFG["end"] or x.date.duplicated().any():
        raise ValueError("Unexpected historical calibration sample")
    u = x.queue_early
    if u.isna().any() or not np.isfinite(x.net_target).all():
        raise ValueError("Missing historical observation")
    z = (u - u.mean()) / u.std(ddof=0)
    alpha = x.net_target.mean()
    slope = (z @ (x.net_target - alpha)) / (z @ z + CFG["ridge_alpha"])
    return {
        "status": "retrospectively selected shadow forecast only, no trade permission",
        "as_of": "2026-12-12",
        "last_training_date": CFG["end"],
        "observations": len(x),
        "eligible": "Original accepted NVDA ORB, 240 valid seconds of signed displacement",
        "feature": "side times mean of half spread (bp) times bid-minus-ask depth over total depth, seconds (t-300,t-60]",
        "label": "10000*(base net - 0.5*daily square-root impact unit)/entry on event_front, USD 2m ceiling",
        "alpha_bp": float(alpha),
        "beta_bp_per_sd": float(slope),
        "center": float(u.mean()),
        "sd": float(u.std(ddof=0)),
        "penalty": CFG["ridge_alpha"],
        "refit": False,
        "entry_threshold": None,
        "prospective_sessions": 252,
        "minimum_paired_scores": 150,
        "minimum_half_scores": 60,
        "seed": CFG["boot_seed"],
        "block": CFG["blocks"],
        "draws": CFG["draws"],
        "primary": "5th percentile paired day-block lower bound for fractional MSE gain above zero and positive gain in both halves",
        "action": "If successful, design a separate trading study on subsequent fresh sessions.",
    }


def frozen():
    return json.loads(FREEZE.read_text())


def predict(pre_confirmation, config=None):
    c = frozen() if config is None else config
    return c["alpha_bp"] + c["beta_bp_per_sd"] * (pre_confirmation - c["center"]) / c["sd"]


def final_score(records, calendar):
    """One scheduled readout, with the official calendar supplied independently.

    Each regular full session must have a row. The caller is responsible for independent
    enrollment, pre-outcome forecast timestamps and the provenance of the sealed records.
    """
    c = frozen()
    if (
        len(calendar) != c["prospective_sessions"]
        or list(calendar) != sorted(set(calendar))
        or min(calendar) <= c["as_of"]
        or records.date.tolist() != list(calendar)
    ):
        raise ValueError("Ineligible or incomplete forward calendar")
    if (c["seed"], c["block"], c["draws"]) != (CFG["boot_seed"], CFG["blocks"], CFG["draws"]):
        raise ValueError("Changed inference configuration")
    if not records.status.isin(["paired", "no_intent"]).all():
        raise ValueError("Coverage or execution exception. Investigate before inference.")
    active = records.status.eq("paired")
    if records.loc[~active, ["feature", "forecast", "actual"]].notna().any().any():
        raise ValueError("Unexpected forecast or outcome on an inactive day")
    half = len(calendar) // 2
    if (
        active.sum() < c["minimum_paired_scores"]
        or min(active.iloc[:half].sum(), active.iloc[half:].sum()) < c["minimum_half_scores"]
    ):
        return {"status": "inconclusive", "paired": int(active.sum())}
    x = records.loc[active]
    if not np.isfinite(x[["feature", "forecast", "actual"]].to_numpy()).all():
        raise ValueError("Missing paired score")
    np.testing.assert_allclose(x.forecast, predict(x.feature, c), rtol=0, atol=1e-8)
    a = (x.forecast - x.actual).to_numpy() ** 2
    b = (c["alpha_bp"] - x.actual).to_numpy() ** 2
    w = counts(len(calendar))[:, active.to_numpy()]
    positive = np.flatnonzero(active) < half
    if min(b[positive].sum(), b[~positive].sum()) <= 0:
        raise ValueError("Degenerate benchmark loss")
    draws = 1 - ratio_boot(w, a, b)
    if not np.isfinite(draws).all():
        raise ValueError("Degenerate bootstrap sample")
    lower = np.quantile(draws, 0.05)
    halves = [1 - a[i].sum() / b[i].sum() for i in (positive, ~positive)]
    return {
        "status": "supports further study" if min(*halves, lower) > 0 else "failed",
        "paired": int(active.sum()),
        "gain": float(1 - a.sum() / b.sum()),
        "lower": float(lower),
        "half_gains": [float(x) for x in halves],
    }
