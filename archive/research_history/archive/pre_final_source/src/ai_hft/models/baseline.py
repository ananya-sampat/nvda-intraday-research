"""Directional return calibration for interpretable candidate rules."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class CalibratedRule:
    multiplier: float

    @classmethod
    def fit(cls, score: np.ndarray, future: np.ndarray) -> "CalibratedRule":
        """Fit a nonnegative zero-intercept slope on training data only."""
        valid = np.isfinite(score) & np.isfinite(future)
        x, y = score[valid], future[valid]
        denominator = x @ x
        return cls(float(max(0, x @ y / denominator)) if denominator else 0.0)

    def predict(self, score: np.ndarray) -> np.ndarray:
        return self.multiplier * score
