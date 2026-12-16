"""Summaries of conditional midpoint forecasts with explicit target units."""

from __future__ import annotations

import numpy as np
import pandas as pd


def diagnostic_rows(edge: pd.Series, target: pd.Series) -> pd.DataFrame:
    """Retain finite signed predictions paired with their observed returns."""
    result = pd.DataFrame({"prediction_bps": edge, "realized_bps": target})
    return result.replace([np.inf, -np.inf], np.nan).dropna()


def summarize_predictions(rows: pd.DataFrame) -> dict:
    """Score directional predictions and R² versus a zero-return benchmark."""
    if rows.empty:
        return {"forecast_count": 0}
    prediction, actual = rows["prediction_bps"], rows["realized_bps"]
    nonzero = actual.ne(0)
    positive, predicted_positive = actual.gt(0) & nonzero, prediction.gt(0) & nonzero
    tp = int((positive & predicted_positive).sum())
    fp = int((~positive & predicted_positive & nonzero).sum())
    fn = int((positive & ~predicted_positive).sum())
    tn = int((~positive & ~predicted_positive & nonzero).sum())
    denominator = actual.pow(2).sum()
    return {
        "forecast_count": len(rows),
        "directional_accuracy": (tp + tn) / int(nonzero.sum()) if nonzero.any() else np.nan,
        "precision_up": tp / (tp + fp) if tp + fp else np.nan,
        "recall_up": tp / (tp + fn) if tp + fn else np.nan,
        "true_positive": tp,
        "false_positive": fp,
        "false_negative": fn,
        "true_negative": tn,
        "zero_returns": int((~nonzero).sum()),
        "r2_vs_zero": 1 - (actual - prediction).pow(2).sum() / denominator
        if denominator
        else np.nan,
    }
