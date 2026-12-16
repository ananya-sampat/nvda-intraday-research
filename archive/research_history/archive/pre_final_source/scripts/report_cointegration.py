"""Plot frozen residuals and check realized convergence beyond a fixed development band."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from run_cointegration import pairs, sample, values

from ai_hft.backtest.metrics import block_interval
from ai_hft.research import VALID, partitions


def render(run: Path, figures: Path) -> None:
    daily = pd.read_csv(run / "daily-residuals.csv", parse_dates=["date"]).set_index("date")
    archive = json.loads((run / "freeze.json").read_text())
    paths = pd.read_parquet(run / "validation-paths.parquet")
    train = daily.loc[:"2026-07-31", "linear"]
    width = train.std()
    extremes = paths.loc[paths["model"].eq("linear") & paths["residual"].abs().ge(width)].copy()
    extremes["toward_equilibrium_bps"] = (
        -10_000 * np.sign(extremes["residual"]) * extremes["change"]
    )
    rows = []
    for horizon, group in extremes.groupby("horizon_minutes"):
        by_day = group.groupby("date")["toward_equilibrium_bps"].mean().to_numpy()
        low, high = block_interval(by_day)
        rows.append(
            {
                "horizon_minutes": horizon,
                "training_residual_sd": width,
                "observations": len(group),
                "sessions": len(by_day),
                "mean_signed_residual_bps": by_day.mean(),
                "lower": low,
                "upper": high,
            }
        )
    metrics = pd.DataFrame(rows)
    metrics.to_csv(run / "large-deviation-diagnostic.csv", index=False)
    _, grid = sample(partitions(Path("data/processed/research"), *VALID))
    economic = []
    beta = archive["models"]["linear"]["equilibrium"]["left"]
    for horizon, sample_paths in paths.loc[paths["model"].eq("linear")].groupby("horizon_minutes"):
        candidates = pairs(grid, horizon)
        subset = sample_paths.join(candidates.drop(columns="date"))
        start, finish = values(subset), values(subset, exit_=True)
        returns = 10_000 * (finish - start)
        costs = subset[["crwv_spread_bps", "nvda_spread_bps"]].to_numpy() + 100 / np.exp(start) + 2
        large = subset["residual"].abs().ge(width)
        side = -np.sign(subset["residual"].to_numpy())
        subset = subset.assign(
            large=large,
            long_crwv=side > 0,
            pair_before_cost=side * (returns[:, 0] - beta * returns[:, 1]),
            pair_after_proxy=side * (returns[:, 0] - beta * returns[:, 1])
            - costs[:, 0]
            - abs(beta) * costs[:, 1],
            crwv_after_proxy=side * returns[:, 0] - costs[:, 0],
        )
        for (month, group), rows in subset.groupby([subset["date"].str[:7], "large"]):
            cols = ["pair_before_cost", "pair_after_proxy", "crwv_after_proxy"]
            means = rows.groupby("date")[cols].mean().mean()
            economic.append(
                {
                    "horizon_minutes": horizon,
                    "month": month,
                    "large": bool(group),
                    "count": len(rows),
                    "long_crwv": int(rows["long_crwv"].sum()),
                    **means.to_dict(),
                }
            )
    pd.DataFrame(economic).to_csv(run / "exploratory-cost-proxy.csv", index=False)
    print(metrics.to_string(index=False))

    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), layout="constrained")
    prices = daily[["crwv_mid", "nvda_mid"]]
    (100 * prices.div(prices.iloc[0])).rename(
        columns={"crwv_mid": "CRWV", "nvda_mid": "NVDA"}
    ).plot(ax=axes[0], color=["#315f7b", "#a96840"])
    axes[0].set(title="Nasdaq session-end midpoints", xlabel="", ylabel="First day = 100")
    axes[1].plot(daily.index, 100 * daily["linear"], color="#315f7b", label="Linear")
    axes[1].plot(
        daily.index, 100 * daily["hinge_threshold"], color="#a96840", ls="--", label="Hinge"
    )
    cutoff = pd.Timestamp(archive["breaks"]["first_session_after_break"])
    axes[1].axvline(cutoff, color="#333333", ls=":", label="Largest development split")
    axes[1].axhline(0, color="#aaaaaa", lw=0.6)
    axes[1].set(
        title="Development-fitted equilibrium errors", xlabel="", ylabel="Log deviation × 100"
    )
    axes[1].legend(fontsize=8)
    for ax in axes[:2]:
        ax.axvspan(pd.Timestamp("2026-08-01"), daily.index[-1], color="#98afbc", alpha=0.2)
        ax.tick_params(axis="x", labelrotation=25)
    if not metrics.empty:
        x = metrics["horizon_minutes"]
        mean = metrics["mean_signed_residual_bps"]
        for h, m, lo, hi in zip(x, mean, metrics["lower"], metrics["upper"], strict=True):
            axes[2].plot([h, h], [lo, hi], color="#315f7b")
            axes[2].scatter([h], [m], color="#315f7b")
        axes[2].set_xticks(x)
    axes[2].axhline(0, color="#aaaaaa", lw=0.6)
    axes[2].set(
        title="Validation | convergence after large gaps",
        xlabel="Minutes",
        ylabel="Signed residual move (bp, before costs)",
    )
    figures.mkdir(parents=True, exist_ok=True)
    fig.savefig(figures / "cointegration-diagnostics.png", dpi=220)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default=Path("results/backtests/cointegration"), type=Path)
    parser.add_argument("--figures", default=Path("results/figures"), type=Path)
    args = parser.parse_args()
    render(args.run, args.figures)


if __name__ == "__main__":
    main()
