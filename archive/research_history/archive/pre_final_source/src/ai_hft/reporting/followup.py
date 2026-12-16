"""Render the audited entry funnel and execution sensitivity of active candidates."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def figures(results: Path) -> tuple[Path, Path]:
    """Create plots from observed audit and validation artifacts."""
    audit = pd.read_csv(results / "tables/first-study-funnel.csv")
    run = pd.read_csv(results / "backtests/followup/metrics.csv")
    directory = results / "figures"
    directory.mkdir(exist_ok=True)
    funnel_path = directory / "followup-entry-funnel.png"
    trading_path = directory / "followup-validation.png"

    stages = (
        audit[
            [
                "forecast_rejected",
                "cost_rejected",
                "liquidity_rejected",
                "risk_rejected",
                "entry_order_rejected",
                "entries",
            ]
        ]
        .sum()
        .set_axis(
            [
                "Forecast abstention",
                "Cost and margin",
                "Decision liquidity",
                "Risk limits",
                "Arrival rejection",
                "Filled entry",
            ]
        )
    )
    fig, ax = plt.subplots(figsize=(9, 4.5), layout="constrained")
    bars = ax.barh(stages.index, stages.values, color="#326680")
    ax.set_xscale("log")
    ax.set_xlim(0.8, 1_500_000)
    ax.bar_label(bars, labels=[f"{n:,}" for n in stages], padding=5)
    ax.invert_yaxis()
    ax.set(
        title="Original strategy comparison | August–September validation",
        xlabel="Candidate decisions by first disposition (log scale)",
    )
    fig.savefig(funnel_path, dpi=220)
    plt.close(fig)

    combined = run.loc[run["period"].eq("all")]
    active = combined.loc[combined["scenario"].eq("latency_100") & combined["trades"].gt(0)]
    panel = combined.loc[combined["recipe"].isin(active["recipe"])].pivot(
        index="recipe", columns="scenario", values="net_pnl"
    )
    fig, ax = plt.subplots(figsize=(10, 4.2), layout="constrained")
    if panel.empty:
        ax.text(0.5, 0.5, "No recipes completed a base-case trade", ha="center")
    else:
        panel = panel.reindex(columns=["latency_100", "latency_500", "double_cost"])
        panel.columns = ["100 ms", "500 ms", "Double fees and slippage"]
        panel.index = [name.replace("_", " ") for name in panel.index]
        panel.plot.barh(ax=ax, color=["#326680", "#669aac", "#b87545"])
    ax.axvline(0, color="#333333", lw=0.8)
    ax.set(
        title="Executable longer-horizon candidates | August–September validation",
        xlabel="Net P&L (USD)",
        ylabel="",
    )
    fig.savefig(trading_path, dpi=220)
    plt.close(fig)
    return funnel_path, trading_path
