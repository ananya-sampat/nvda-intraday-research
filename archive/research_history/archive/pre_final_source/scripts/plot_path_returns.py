"""Report path-model selection and calibration from archived validation outputs."""

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def figures(run: Path, directory: Path) -> tuple[Path, Path]:
    """Render executed net P&L and label-conditional forecast diagnostics."""
    metrics = pd.read_csv(run / "metrics.csv")
    daily = pd.read_csv(run / "daily.csv")
    sample = pd.read_parquet(run / "validation-opportunities.parquet")
    observed = sample.loc[sample["status"].eq("completed")].copy()
    decile = pd.qcut(observed["path_ridge"], 10, duplicates="drop")
    grouped = observed.groupby(decile, observed=True).agg(
        predicted=("path_ridge", "mean"), realized=("net_bps", "mean"), labels=("net_bps", "size")
    )

    directory.mkdir(parents=True, exist_ok=True)
    performance = directory / "path-returns-performance.png"
    diagnostics = directory / "path-returns-calibration.png"
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.2), layout="constrained")
    base = daily.loc[daily["scenario"].eq("latency_100")]
    panel = base.pivot(index="date", columns="recipe", values="net_pnl").sort_index()
    panel.index = pd.to_datetime(panel.index)
    names = {
        "midpoint_reversal": "Midpoint baseline",
        "path_bucket": "Path buckets",
        "path_ridge": "Path Ridge",
    }
    panel.rename(columns=names).cumsum().plot(ax=axes[0], style=["-", "--", ":"], lw=2)
    axes[0].set(title="Cumulative net P&L | 100 ms", xlabel="", ylabel="USD")
    cases = metrics.loc[metrics["period"].eq("all")]
    compare = cases.pivot(index="scenario", columns="recipe", values="net_pnl").reindex(
        ["latency_100", "latency_500", "double_cost"]
    )
    compare.index = ["100 ms", "500 ms", "Double fees and slippage"]
    compare.rename(columns=names).plot.barh(ax=axes[1])
    axes[1].axvline(0, color="#333333", lw=0.8)
    axes[1].set(title="Validation net P&L by execution scenario", xlabel="USD", ylabel="")
    figure.savefig(performance, dpi=220)
    plt.close(figure)

    figure, axes = plt.subplots(1, 2, figsize=(11, 4.2), layout="constrained")
    axes[0].scatter(grouped["predicted"], grouped["realized"], color="#326680")
    low = min(grouped["predicted"].min(), grouped["realized"].min())
    high = max(0, grouped["predicted"].max(), grouped["realized"].max())
    axes[0].plot([low, high], [low, high], color="#777777", linestyle="--", lw=1)
    axes[0].set(
        title="Ridge calibration | completed opportunity labels",
        xlabel="Mean forecast (bp)",
        ylabel="Mean realized net return (bp)",
    )
    breakdown = sample["status"].value_counts()
    bars = axes[1].barh(breakdown.index.str.replace("_", " "), breakdown.values, color="#326680")
    axes[1].bar_label(bars, padding=4)
    axes[1].set_xlim(0, breakdown.max() * 1.15)
    axes[1].invert_yaxis()
    axes[1].set(title="Independent opportunity replay | 100 ms", xlabel="Candidate decisions")
    figure.savefig(diagnostics, dpi=220)
    plt.close(figure)
    grouped.to_csv(run / "ridge-calibration.csv", index=False)
    return performance, diagnostics


if __name__ == "__main__":
    figures(Path("results/backtests/path-returns"), Path("results/figures"))
