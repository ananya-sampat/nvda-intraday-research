"""Trading metrics computed at the daily and completed-trade frequencies."""

from __future__ import annotations

import numpy as np
import pandas as pd


def summary(daily: pd.DataFrame, trades: pd.DataFrame, capital: float) -> dict:
    """Summarize the fixed-capital returns; unresolved sessions invalidate net figures."""
    pnl = daily["net_pnl"].astype(float)
    complete = bool(len(pnl) and pnl.notna().all())
    net = pnl.sum() if complete else np.nan
    std = pnl.std()
    downside = np.sqrt(pnl.clip(upper=0).pow(2).mean())
    equity = capital + np.r_[0.0, pnl.cumsum().to_numpy()]
    drawdown = equity / np.maximum.accumulate(equity) - 1
    result = {
        "sessions": len(daily),
        "unresolved_sessions": int(daily["unresolved_shares"].ne(0).sum()),
        "rejected_orders": int(daily["rejected_orders"].sum()),
        "trades": len(trades),
        "net_pnl": net,
        "net_return": net / capital,
        "sharpe": np.sqrt(252) * pnl.mean() / std if complete and std > 0 else np.nan,
        "sortino": np.sqrt(252) * pnl.mean() / downside if complete and downside > 0 else np.nan,
        "max_drawdown": drawdown.min() if complete else np.nan,
    }
    if trades.empty:
        return result
    wins = trades.loc[trades["net_pnl"].gt(0), "net_pnl"]
    losses = trades.loc[trades["net_pnl"].lt(0), "net_pnl"]
    result.update(
        gross_pnl=trades["gross_pnl"].sum(),
        fees=trades["fees"].sum(),
        spread_cost=trades["spread_cost"].sum(),
        slippage=trades["slippage"].sum(),
        turnover=trades["turnover"].sum(),
        win_rate=len(wins) / len(trades),
        profit_factor=-wins.sum() / losses.sum() if len(losses) else np.nan,
        average_win=wins.mean(),
        average_loss=losses.mean(),
        holding_seconds=trades["holding_seconds"].mean(),
    )
    return result


def block_interval(values: np.ndarray, seed: int = 923) -> tuple[float, float]:
    """Compute a descriptive moving-block bootstrap interval for mean daily P&L."""
    if len(values) < 5 or not np.isfinite(values).all():
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    block = 5
    indices = rng.integers(0, len(values) - block + 1, (2_000, int(np.ceil(len(values) / block))))
    samples = values[(indices[..., None] + np.arange(block)).reshape(2_000, -1)[:, : len(values)]]
    lower, upper = np.quantile(samples.mean(axis=1), [0.025, 0.975])
    return float(lower), float(upper)


def selection_adjusted_probability(daily: pd.DataFrame) -> pd.Series:
    """Estimate one-sided, max-statistic adjusted p-values with joint five-day blocks."""
    panel = daily.pivot(index="date", columns="recipe", values="net_pnl").sort_index()
    complete = panel.columns[panel.notna().all(axis=0)]
    if len(panel) < 5 or complete.empty:
        return pd.Series(np.nan, index=panel.columns, name="max_t_pvalue")
    data = panel[complete].to_numpy()
    counts = len(data)
    deviation = data.std(axis=0, ddof=1)
    scale = np.where(deviation > 0, deviation, 1.0) / np.sqrt(counts)
    observed = data.mean(axis=0) / scale
    rng = np.random.default_rng(1719)
    starts = rng.integers(0, counts - 4, (2_000, int(np.ceil(counts / 5))))
    indices = (starts[..., None] + np.arange(5)).reshape(2_000, -1)[:, :counts]
    centered = data - data.mean(axis=0)
    maxima = (centered[indices].mean(axis=1) / scale).max(axis=1)
    probabilities = (1 + (maxima[:, None] >= observed).sum(axis=0)) / (len(maxima) + 1)
    return pd.Series(probabilities, index=complete, name="max_t_pvalue").reindex(panel.columns)
