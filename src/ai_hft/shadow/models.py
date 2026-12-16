"""As-of monthly fit, inspectable ridge artifacts, and post-close training labels."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from ai_hft.optimal_stopping import (
    ENTRY_FEATURES,
    StoppingModels,
    build_entry_path,
    fit_stopping_models,
    stopping_decision,
)

from .common import (
    CONFIG,
    HIST,
    ORB,
    PRIMARY,
    SPEC,
    Instrument,
    digest,
    dump,
    embargo,
    history_days,
    immutable,
    native,
)


@lru_cache(maxsize=1)
def examined_history():
    rows = {}
    for day in history_days():
        b = (HIST / "session_paths" / f"{day}.json").read_bytes()
        data = json.loads(b)
        if data["daily"]["date"] != day or data["path"]["date"] != day:
            raise ValueError("Misdated historical input")
        rows[day] = {**data, "hash": digest(b), "instrument": PRIMARY.key}
    return rows


def forecast(rows, day, *, product=PRIMARY):
    # Data from eligible, completed prior days only. The current file is never a lag.
    dates = sorted(d for d in rows if d < day)[-20:]
    if len(dates) < 5:
        raise ValueError("Insufficient prior volume / volatility history")
    if any(rows[d]["instrument"] != product.key for d in dates):
        raise ValueError("Cross-instrument impact history")
    df = pd.DataFrame([rows[d]["daily"] for d in dates])
    if df.date.tolist() != dates:
        raise ValueError("Lag date mismatch")
    vol, rv = map(float, df[["venue_volume", "daily_rv"]].mean())
    if not (math.isfinite(vol) and math.isfinite(rv) and vol > 0 and rv >= 0):
        raise ValueError("Invalid lagged forecast")
    return {"volume": vol, "rv": rv, "source_days": dates, "instrument": product.key}


def training_sample(rows, month, *, product=PRIMARY):
    cutoff = embargo(month)
    samples = []
    for day in sorted(rows):
        if day >= cutoff:
            break
        row = rows[day]
        if row["instrument"] != product.key:
            raise ValueError("Cross-instrument model history")
        p = row["path"]
        if not p.get("has_signal") or p.get("cost_bps") is None or not math.isfinite(p["cost_bps"]):
            continue
        if p["date"] != day:
            raise ValueError("Label date mismatch")
        samples.append(
            native(
                {
                    "day": day,
                    "source_sha256": row["hash"],
                    "states": p["states"],
                    "gross_values_bps": p["gross_values_bps"],
                    "cost_bps": p["cost_bps"],
                }
            )
        )
    if len(samples) < SPEC["entry"]["minimum_training_signal_sessions"]:
        raise ValueError("Fewer than 60 eligible training sessions")
    return {
        "month": month,
        "instrument": product.key,
        "embargo_session": cutoff,
        "alpha": 10.0,
        "features": list(ENTRY_FEATURES),
        "label_rule": CONFIG["cost_label"],
        "sessions": samples,
    }


def training_arrays(sample):
    x = np.asarray([r["states"] for r in sample["sessions"]], float)
    # The existing historical implementation estimates a net regression target,
    # subtracting that prior day's cost at every step, never a second hurdle.
    y = np.stack(
        [
            np.asarray(r["gross_values_bps"], float) - float(r["cost_bps"])
            for r in sample["sessions"]
        ]
    )
    if x.shape != (len(y), 11, 6) or y.shape[1:] != (11,) or not np.isfinite(y).all():
        raise ValueError("Malformed training paths")
    return x, y


def describe(pipeline):
    if pipeline is None:
        return None
    imputer, scaler, regression = pipeline.steps
    return native(
        {
            "median": imputer[1].statistics_,
            "mean": scaler[1].mean_,
            "scale": scaler[1].scale_,
            "coef": regression[1].coef_,
            "intercept": float(regression[1].intercept_),
        }
    )


class FrozenRegression:
    """Numeric-only serialization. Do not load executable pickle artifacts."""

    def __init__(self, values):
        self.median, self.mean, self.scale, self.coef = [
            np.asarray(values[k], float) for k in ("median", "mean", "scale", "coef")
        ]
        self.intercept = float(values["intercept"])
        if (
            not all(
                t.shape == (6,) and np.isfinite(t).all()
                for t in (self.median, self.mean, self.scale, self.coef)
            )
            or np.any(self.scale <= 0)
            or not math.isfinite(self.intercept)
        ):
            raise ValueError("Invalid ridge coefficients")

    def predict(self, x):
        inputs = np.where(np.isnan(x), self.median, x)
        return ((inputs - self.mean) / self.scale) @ self.coef + self.intercept


@dataclass
class Monthly:
    month: str
    version: str
    train_hash: str
    count: int
    last: str
    model: StoppingModels
    product: Instrument

    def decide(self, state, step):
        return native(stopping_decision(self.model, np.asarray(state, float), step))


def monthly(rows, month, directory, *, verify_fit=False, product=PRIMARY):
    sample = training_sample(rows, month, product=product)
    sha = digest(sample)
    root = directory / product.partition / month
    immutable(root / "training.json", dump(sample))
    path = root / "model.json"
    if verify_fit or not path.exists():
        # A new live month is always checked against a fresh deterministic fit.
        # An existing numeric artifact with altered coefficients must not self-attest.
        x, y = training_arrays(sample)
        model = fit_stopping_models(x, y, alpha=sample["alpha"])
        body = {
            "month": month,
            "input_sha256": sha,
            "entry": [describe(p) for p in model.entry],
            "continuation": [describe(p) for p in model.continuation],
        }
        immutable(path, dump({"sha256": digest(body), "parameters": body}))
    package = json.loads(path.read_bytes())
    body = package["parameters"]
    if body["input_sha256"] != sha or body["month"] != month or package["sha256"] != digest(body):
        raise ValueError("Monthly model changed")

    def restore(key):
        return tuple(FrozenRegression(v) if v else None for v in body[key])

    if (
        len(body["entry"]) != 11
        or len(body["continuation"]) != 11
        or any(not m for m in [*body["entry"], *body["continuation"][:10]])
        or body["continuation"][10] is not None
    ):
        raise ValueError("Invalid stopping horizon")
    loaded = StoppingModels(restore("entry"), restore("continuation"), 10)
    return Monthly(
        month,
        digest(body),
        sha,
        len(sample["sessions"]),
        sample["sessions"][-1]["day"],
        loaded,
        product,
    )


def completed_training(day, features, signal, outcomes, *, product=PRIMARY):
    """Generate labels only for the post-close transaction. No future label in a decision."""
    marks = features.loc[features.index.second == 0, "mid"].dropna().to_numpy(float)
    daily = {
        "date": day,
        "venue_volume": int(features.volume.sum()),
        "daily_rv": float(np.sqrt(np.square(np.diff(np.log(marks))).sum())),
    }
    label = {"date": day, "has_signal": False}
    if signal:
        try:
            # The archived label function has a legacy column prefix. Only this
            # compatibility view uses it, regardless of the equity being scored.
            sample = build_entry_path(
                features.add_prefix("nvda_"),
                signal["signal_ns"],
                signal["direction"],
                signal["boundary"],
                signal["width"],
            )
        except (ValueError, IndexError):
            label.update(training_label_unavailable=True)
        else:
            row = outcomes[ORB]
            cost = (
                (row["gross_pnl_usd"] - row["base_net_pnl_usd"])
                * 10_000
                / row["entry_notional_usd"]
                if row["entry_notional_usd"] > 0
                else None
            )
            label.update(sample, has_signal=True, cost_bps=cost, risk_qty=signal["risk_qty"])
    return native({"daily": daily, "path": label, "instrument": product.key})
