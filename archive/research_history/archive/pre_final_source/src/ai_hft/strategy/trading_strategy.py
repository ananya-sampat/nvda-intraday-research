"""Train and apply candidate forecasts within a shared strategy."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ai_hft.models.baseline import CalibratedRule
from ai_hft.models.linear import RidgeForecast, fit, matrix
from ai_hft.strategy.signals import SignalRules, scores


@dataclass(frozen=True)
class Recipe:
    candidate: str
    horizon: int
    model: str = "rule"
    use_nvda: bool = False
    signal_rules: SignalRules = field(default_factory=SignalRules)

    @classmethod
    def from_dict(cls, values: dict) -> "Recipe":
        options = dict(values)
        options["signal_rules"] = SignalRules(**options.get("signal_rules", {}))
        return cls(**options)


def inputs(frame: pd.DataFrame, recipe: Recipe) -> tuple[pd.Series, np.ndarray, pd.Series]:
    """Create predictors and a same-session future midpoint target in basis points."""
    score = scores(frame, recipe.candidate, recipe.signal_rules)
    target = 10_000 * np.log(frame["crwv_mid"].shift(-recipe.horizon) / frame["crwv_mid"])
    predictors = (
        matrix(frame, score, recipe.use_nvda) if recipe.model == "ridge" else score.to_numpy()
    )
    return score, predictors, target


def fit_forecast(frames: list[pd.DataFrame], recipe: Recipe) -> CalibratedRule | RidgeForecast:
    """Fit only on complete labeled rows belonging to training sessions."""
    features, labels = [], []
    for frame in frames:
        score, predictors, target = inputs(frame, recipe)
        valid = np.isfinite(score.to_numpy()) & np.isfinite(target.to_numpy())
        # One sample every five seconds bounds training cost on a laptop.
        if recipe.model == "ridge":
            valid &= np.arange(len(frame)) % 5 == 0
        features.append(predictors[valid])
        labels.append(target.to_numpy()[valid])
    x, y = np.concatenate(features), np.concatenate(labels)
    if not len(y):
        raise ValueError(f"No eligible training labels for {recipe}.")
    return fit(x, y) if recipe.model == "ridge" else CalibratedRule.fit(x, y)


def predict(
    frame: pd.DataFrame, recipe: Recipe, forecast: CalibratedRule | RidgeForecast
) -> tuple[pd.Series, pd.Series]:
    """Use a fitted forecast to estimate same-direction expected midpoint movement."""
    score, predictors, target = inputs(frame, recipe)
    valid = np.isfinite(score.to_numpy())
    raw = np.full(len(frame), np.nan)
    if valid.any():
        raw[valid] = forecast.predict(predictors[valid])
    # Keep opposing model output as a signal deterioration rather than flip the candidate side.
    edge = pd.Series(raw, index=frame.index)
    return edge.where(np.sign(edge) == np.sign(score)), target
