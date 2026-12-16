"""Predeclared session-level evaluation and max-t block bootstrap."""

from __future__ import annotations

import numpy as np
import pandas as pd

PRIMARY = ("delay_5m_fixed_signal_deadline", "lsmc_entry_only_fixed_signal_deadline")
REFERENCE = "frozen_orb_5m_original_clock"
ALL = (*PRIMARY, REFERENCE, "immediate_entry_fixed_signal_deadline_control", "cash")


def max_t_moving_block_ci(
    differences: np.ndarray,
    *,
    block_length: int = 5,
    draws: int = 10_000,
    seed: int = 141226,
    confidence: float = 0.95,
) -> dict:
    """Simultaneous two-contrast CIs using common contiguous calendar blocks.

    Rows with any missing primary contrast are omitted as paired observations;
    missing sessions are never replaced with zero. Block starts must contain five
    consecutive calendar sessions with both contrasts observed.
    """
    x = np.asarray(differences, dtype=float)
    if x.ndim != 2 or x.shape[1] != 2 or block_length < 1 or draws < 1:
        raise ValueError("Expected calendar-aligned differences with two columns")
    valid_row = np.isfinite(x).all(axis=1)
    positions = np.flatnonzero(valid_row)
    if len(positions) < 2:
        raise ValueError("Too few paired observations")
    contiguous_blocks = [
        start
        for start in range(len(x) - block_length + 1)
        if valid_row[start : start + block_length].all()
    ]
    if not contiguous_blocks:
        raise ValueError("No complete contiguous blocks for moving-block bootstrap")
    observed = x[valid_row].mean(axis=0)
    standard_error = x[valid_row].std(axis=0, ddof=1) / np.sqrt(len(positions))
    if (standard_error <= 0).any():
        raise ValueError("Degenerate paired series cannot support studentized inference")
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(len(positions) / block_length))
    boot_means = np.empty((draws, 2), dtype=float)
    for draw in range(draws):
        starts = rng.choice(contiguous_blocks, size=n_blocks, replace=True)
        sample = np.concatenate([x[i : i + block_length] for i in starts], axis=0)[: len(positions)]
        boot_means[draw] = sample.mean(axis=0)
    max_t = np.max(np.abs((boot_means - observed) / standard_error), axis=1)
    critical = float(np.quantile(max_t, confidence, method="higher"))
    return {
        "paired_sessions": len(positions),
        "block_length_sessions": block_length,
        "draws": draws,
        "seed": seed,
        "confidence": confidence,
        "max_t_critical_value": critical,
        "mean_difference_usd": observed.tolist(),
        "standard_error_usd": standard_error.tolist(),
        "simultaneous_lower_usd": (observed - critical * standard_error).tolist(),
        "simultaneous_upper_usd": (observed + critical * standard_error).tolist(),
    }


def evaluate_outcomes(
    calendar: list[dict], outcomes: list[dict]
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Score the frozen primary/secondary endpoints and success gates."""
    dates = [row["session"] for row in calendar]
    if len(dates) != 252 or len(set(dates)) != 252:
        raise ValueError("Evaluation calendar must contain 252 unique frozen sessions")
    table = pd.DataFrame(outcomes)
    if table.duplicated(["session", "strategy"]).any():
        raise ValueError("Duplicate strategy outcomes for a session")
    if not set(table.strategy).issubset(ALL):
        raise ValueError("Unexpected strategy in outcome records")
    panel = table.pivot(index="session", columns="strategy", values="y05_net_pnl_usd").reindex(
        dates
    )
    rows = []
    for strategy in ALL:
        data = table.loc[table.strategy.eq(strategy)].set_index("session").reindex(dates)
        completed = data["status"].eq("completed")
        daily = data["y05_net_pnl_usd"].where(completed, 0.0)
        daily.loc[~completed] = np.nan
        observed = daily.dropna()
        pnl = observed.to_numpy(float)
        equity = np.cumsum(pnl)
        drawdown = equity - np.maximum.accumulate(np.r_[0.0, equity])[1:]
        daily_std = observed.std(ddof=1)
        trades = int((data["shares"].fillna(0) > 0).sum())
        unresolved = int(
            data.get("unresolved_shares", pd.Series(0, index=data.index)).fillna(0).sum()
        )
        positive = float(observed.clip(lower=0).sum())
        negative = float(-observed.clip(upper=0).sum())
        rows.append(
            {
                "strategy": strategy,
                "coverage_sessions": int(completed.sum()),
                "missing_sessions": int(252 - completed.sum()),
                "completed_trades": trades,
                "gross_pnl_usd": float(data["gross_pnl_usd"].sum(min_count=1)),
                "base_net_pnl_usd": float(data["base_net_pnl_usd"].sum(min_count=1)),
                "y05_net_pnl_usd": float(observed.sum()),
                "k25_net_pnl_usd": float(data["k25_net_pnl_usd"].sum(min_count=1)),
                "return_on_2_5m_reserve": float(observed.sum() / 2_500_000),
                "daily_sharpe": float(observed.mean() / daily_std * np.sqrt(252))
                if daily_std
                else np.nan,
                "max_drawdown_usd": float(drawdown.min()) if len(drawdown) else np.nan,
                "profit_factor": positive / negative if negative > 0 else np.nan,
                "win_rate_traded_sessions": float((observed > 0).sum() / max(1, trades)),
                "mean_entry_delay_seconds": float(data["weighted_entry_delay_seconds"].mean()),
                "mean_holding_seconds": float(data["holding_seconds"].mean()),
                "execution_completion": float(data["shares"].sum() / data["desired_shares"].sum())
                if data["desired_shares"].sum() > 0
                else 0.0,
                "cost_tolerance_bps": (
                    float(
                        observed.sum()
                        / ((data["entry_notional_usd"].sum() + data["exit_notional_usd"].sum()) / 2)
                        * 10_000
                    )
                    if (data["entry_notional_usd"].sum() + data["exit_notional_usd"].sum()) > 0
                    else 0.0
                ),
                "unresolved_shares": unresolved,
            }
        )
    metrics = pd.DataFrame(rows)
    paired = np.column_stack(
        [
            panel[candidate].to_numpy(float) - panel[REFERENCE].to_numpy(float)
            for candidate in PRIMARY
        ]
    )
    try:
        infer = {"status": "estimable", **max_t_moving_block_ci(paired)}
    except ValueError as exc:
        infer = {"status": "inconclusive", "reason": str(exc)}
    blocks = []
    for j, strategy in enumerate(PRIMARY):
        data = panel[strategy].to_numpy(float)
        base = panel[REFERENCE].to_numpy(float)
        diffs = data - base
        block_coverage = [int(np.isfinite(data[k * 63 : (k + 1) * 63]).sum()) for k in range(4)]
        block_pnl = [
            float(np.nansum(data[k * 63 : (k + 1) * 63])) if block_coverage[k] >= 60 else np.nan
            for k in range(4)
        ]
        positive_block_total = sum(max(x, 0.0) for x in block_pnl)
        concentration = (
            max((max(x, 0.0) for x in block_pnl), default=0.0) / positive_block_total
            if positive_block_total
            else np.nan
        )
        coverage = int(np.isfinite(data).sum())
        trade_count = int(metrics.loc[metrics.strategy.eq(strategy), "completed_trades"].iloc[0])
        unresolved = int(metrics.loc[metrics.strategy.eq(strategy), "unresolved_shares"].iloc[0])
        absolute_pnl = float(np.nansum(data))
        incremental_pnl = float(np.nansum(diffs))
        ci_low = infer["simultaneous_lower_usd"][j] if infer["status"] == "estimable" else None
        stable_blocks = sum(np.isfinite(value) and value > 0 for value in block_pnl)
        adequate = (
            coverage >= 240
            and trade_count >= 50
            and unresolved == 0
            and all(value >= 60 for value in block_coverage)
            and infer["status"] == "estimable"
            and infer.get("paired_sessions", 0) >= 240
        )
        pass_gates = (
            adequate
            and ci_low is not None
            and absolute_pnl > 0
            and incremental_pnl > 0
            and ci_low > 0
            and stable_blocks >= 3
            and concentration <= 0.50
        )
        blocks.append(
            {
                "strategy": strategy,
                "coverage_sessions": coverage,
                "completed_trades": trade_count,
                "absolute_y05_pnl_usd": absolute_pnl,
                "incremental_y05_pnl_usd": incremental_pnl,
                "simultaneous_ci_lower_mean_daily_usd": ci_low,
                "block_pnl_usd": block_pnl,
                "block_coverage_sessions": block_coverage,
                "positive_blocks": stable_blocks,
                "largest_positive_block_share": concentration,
                "decision": "pass" if pass_gates else "fail" if adequate else "inconclusive",
            }
        )
    return metrics, pd.DataFrame(blocks), infer
