"""Standalone frozen opening-range acceptance strategy; no notebook/global research state."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class OpeningRangeConfig:
    """Defaults reproduce the archived candidate, not a newly optimized ORB variant."""

    symbol: str = "NVDA"
    range_minutes: int = 15
    acceptance_minutes: int = 1
    min_range_bps: float = 10.0
    last_breakout_minute: int = 120
    horizon_seconds: int = 1800
    volatility_minutes: int = 30
    min_volatility_observations: int = 10

    def __post_init__(self) -> None:
        if self.symbol not in {"NVDA", "CRWV"}:
            raise ValueError("Unsupported instrument")
        if min(self.range_minutes, self.horizon_seconds, self.volatility_minutes) < 1:
            raise ValueError("Windows must be positive")
        if self.acceptance_minutes < 0 or self.min_range_bps < 0:
            raise ValueError("Invalid confirmation/range threshold")
        if not 1 <= self.min_volatility_observations <= self.volatility_minutes:
            raise ValueError("Invalid minimum volatility sample")


class OpeningRangeAcceptance:
    """One first-breakout intent, accepted once or abandoned; no later-signal search."""

    def __init__(self, config: OpeningRangeConfig = OpeningRangeConfig()) -> None:
        self.config = config

    def minute_features(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Exact endpoints preserve missing observations instead of resample-last filling."""
        key = self.config.symbol.lower()
        minute = frame.loc[frame.index.second == 0]
        mid = minute[f"{key}_mid"]
        squared = np.log(mid).diff().pow(2)
        return pd.DataFrame(
            {
                "mid": mid,
                "fresh": mid.notna()
                & minute[f"{key}_quote_valid"].eq(True)
                & minute[f"{key}_quote_age_ms"].le(2000),
                "sizing_volatility": np.sqrt(
                    squared.rolling(
                        self.config.volatility_minutes,
                        min_periods=self.config.min_volatility_observations,
                    ).mean()
                ),
            }
        )

    def generate(
        self, frame: pd.DataFrame, liquidation_seconds: int = 90
    ) -> tuple[pd.Series, dict]:
        """Use only completed anchors; the session schedule is known in advance."""
        cfg = self.config
        diag = self.minute_features(frame)
        side = pd.Series(np.nan, index=frame.index, dtype=float)
        elapsed = (diag.index - frame.index[0] + pd.Timedelta(seconds=1)).total_seconds() / 60
        opening = diag.loc[elapsed <= cfg.range_minutes, "mid"]
        info = {"status": "no_breakout", "opening_samples": len(opening)}
        if len(opening) < cfg.range_minutes or opening.isna().any():
            return side, {**info, "status": "incomplete_opening_range"}
        high, low = float(opening.max()), float(opening.min())
        width = float(10000 * np.log(high / low))
        info.update(opening_high=high, opening_low=low, range_bps=width)
        if width < cfg.min_range_bps:
            return side, {**info, "status": "range_too_narrow"}
        candidates = pd.Series(np.nan, index=diag.index, dtype=float)
        after = (elapsed > cfg.range_minutes) & (elapsed <= cfg.last_breakout_minute)
        candidates.loc[after & diag.mid.gt(high)] = 1.0
        candidates.loc[after & diag.mid.lt(low)] = -1.0
        cutoff = frame.index[-1] - pd.Timedelta(
            seconds=cfg.horizon_seconds + liquidation_seconds
        )
        candidates = candidates.where(diag.fresh & (diag.index < cutoff))
        active = candidates.dropna()
        if active.empty:
            return side, info
        breakout = active.index[0]
        direction = float(active.iloc[0])
        decision = breakout + pd.Timedelta(minutes=cfg.acceptance_minutes)
        info.update(breakout_ts=str(breakout), side=direction, decision_ts=str(decision))
        if decision not in diag.index or decision >= cutoff:
            return side, {**info, "status": "confirmation_outside_session"}
        price = diag.loc[decision, "mid"]
        accepted = price > high if direction > 0 else price < low
        if not np.isfinite(price) or not diag.loc[decision, "fresh"] or not accepted:
            return side, {**info, "status": "acceptance_failed"}
        side.loc[decision] = direction
        return side, {**info, "status": "entry_intent"}

    def execution_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Adapt to the established engine interface without changing its mathematics."""
        out = frame.copy()
        if self.config.symbol == "NVDA":
            out = out.rename(
                columns={
                    c: "crwv_" + c[5:]
                    if c.startswith("nvda_")
                    else "nvda_" + c[5:]
                    if c.startswith("crwv_")
                    else c
                    for c in out
                }
            )
        rv = self.minute_features(frame).sizing_volatility
        out["crwv_rv_60s"] = rv.reindex(out.index, method="ffill")
        return out
