"""Regularized return forecast with portable, frozen preprocessing parameters."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

COLUMNS = [
    "crwv_ret_1s",
    "crwv_ret_5s",
    "crwv_ret_30s",
    "crwv_rv_60s",
    "crwv_imbalance",
    "crwv_ofi_persistence_30s",
    "crwv_trade_pressure_10s",
    "crwv_spread_bps",
]
NVDA = ["nvda_ret_5s", "nvda_return_shock_5s", "nvda_ofi_persistence_30s", "relative_ret_5s"]


@dataclass(frozen=True)
class RidgeForecast:
    median: list[float]
    mean: list[float]
    scale: list[float]
    coefficients: list[float]
    intercept: float

    def predict(self, features: np.ndarray) -> np.ndarray:
        """Apply the imputation, scaling and coefficients learned on earlier sessions."""
        cleaned = np.where(np.isfinite(features), features, self.median)
        transformed = (cleaned - self.mean) / self.scale
        return transformed @ self.coefficients + self.intercept


def matrix(frame: pd.DataFrame, score: pd.Series, use_nvda: bool) -> np.ndarray:
    """Use causal observed features and retain missing values for train-only imputation."""
    array = frame.assign(score=score)[["score", *COLUMNS, *(NVDA if use_nvda else [])]].to_numpy()
    return np.where(np.isfinite(array), array, np.nan)


def fit(features: np.ndarray, returns: np.ndarray) -> RidgeForecast:
    """Fit a standardized Ridge forecast of future midpoint returns in basis points."""
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    model = make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        Ridge(alpha=100.0),
    ).fit(features, returns)
    imputer, scaler, ridge = (step for _, step in model.steps)
    return RidgeForecast(
        imputer.statistics_.tolist(),
        scaler.mean_.tolist(),
        scaler.scale_.tolist(),
        ridge.coef_.tolist(),
        float(ridge.intercept_),
    )
