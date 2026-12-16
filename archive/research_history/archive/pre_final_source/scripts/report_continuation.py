"""Summarize archived continuation returns, execution sensitivities and signal conditions."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ai_hft.backtest.metrics import block_interval


def report(run: Path, folder: Path) -> None:
    freeze = json.loads((run / "freeze.json").read_text())
    selected = freeze["candidate"]
    validation = pd.read_csv(run / "validation" / "daily.csv")
    metrics = pd.read_csv(run / "validation" / "metrics.csv")
    records = []
    groups = list(
        validation.assign(period=validation["date"].str[:7]).groupby(["scenario", "period"])
    )
    groups.extend(((scenario, "all"), days) for scenario, days in validation.groupby("scenario"))
    for (scenario, period), days in groups:
        pnl = days.pivot(index="date", columns="recipe", values="net_pnl").sort_index()
        benchmark = f"price_{selected.rsplit('_', 1)[1]}"
        for comparator, treatment in ((benchmark, selected), (selected, selected + "_nvda")):
            difference = pnl[treatment] - pnl[comparator]
            low, high = block_interval(difference.to_numpy())
            records.append(
                {
                    "scenario": scenario,
                    "period": period,
                    "treatment": treatment,
                    "comparator": comparator,
                    "mean_delta_usd": difference.mean(),
                    "total_delta_usd": difference.sum(min_count=len(pnl)),
                    "ci_low": low,
                    "ci_high": high,
                }
            )
    pd.DataFrame(records).to_csv(run / "validation" / "paired-deltas.csv", index=False)
    trades = pd.read_csv(run / "validation" / "trades.csv")
    fixed = trades.loc[trades["scenario"].eq("latency_100")].copy()
    fixed["doubled_same_fills_pnl"] = fixed["net_pnl"] - fixed["fees"] - fixed["slippage"]
    fixed.groupby("recipe")[["net_pnl", "doubled_same_fills_pnl"]].sum().to_csv(
        run / "validation" / "fixed-fill-cost.csv"
    )

    condition = []
    for phase in ("development", "validation"):
        paths = pd.read_parquet(run / phase / "signals.parquet")
        paths = paths.loc[paths["recipe"].eq(selected) & paths["nonoverlap"].eq(True)].copy()
        paths["regime"] = np.select(
            [paths["expansion"] >= 1.15, paths["expansion"] < 1.0],
            ["Expansion ≥1.15", "Contraction <1"],
            default="Intermediate",
        )
        for label, group in paths.groupby("regime"):
            avg = group.groupby("date")["signed_midpoint_bps"].mean()
            low, high = block_interval(avg.to_numpy())
            condition.append(
                {
                    "phase": phase,
                    "regime": label,
                    "paths": len(group),
                    "days": len(avg),
                    "mean_signed_bps": avg.mean(),
                    "ci_low": low,
                    "ci_high": high,
                }
            )
    regimes = pd.DataFrame(condition)
    regimes.to_csv(run / "regime-comparison.csv", index=False)

    fig, axes = plt.subplots(1, 3, figsize=(14, 4.3), layout="constrained")
    core = validation.query('scenario == "latency_100"')
    pnl = core.pivot(index="date", columns="recipe", values="net_pnl").sort_index()
    pnl.index = pd.to_datetime(pnl.index)
    names = {
        selected: "Selected CRWV",
        selected + "_nvda": "With NVDA gate",
        f"price_{selected.rsplit('_', 1)[1]}": "Price momentum",
    }
    pnl.rename(columns=names).cumsum().plot(ax=axes[0], lw=2)
    axes[0].set(title="Validation | 100 ms", ylabel="Cumulative net P&L (USD)", xlabel="")
    axes[0].tick_params(axis="x", labelrotation=25)
    metrics.query('period == "all"').pivot(
        index="scenario", columns="recipe", values="net_pnl"
    ).reindex(["latency_100", "latency_500", "double_cost"]).rename(
        index={"latency_100": "100 ms", "latency_500": "500 ms", "double_cost": "Double costs"},
        columns=names,
    ).plot.barh(ax=axes[1])
    axes[1].axvline(0, lw=0.7, color="#555555")
    axes[1].set(title="Execution stress | validation", xlabel="Net P&L (USD)", ylabel="")
    regimes.pivot(index="regime", columns="phase", values="mean_signed_bps").plot.barh(ax=axes[2])
    axes[2].axvline(0, lw=0.7, color="#555555")
    axes[2].set(
        title="Selected signal | before costs",
        xlabel="Daily mean signed midpoint move (bp)",
        ylabel="",
    )
    folder.mkdir(parents=True, exist_ok=True)
    fig.savefig(folder / "continuation-validation.png", dpi=220)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", default=Path("results/backtests/continuation"), type=Path)
    p.add_argument("--figures", default=Path("results/figures"), type=Path)
    args = p.parse_args()
    report(args.run, args.figures)


if __name__ == "__main__":
    main()
