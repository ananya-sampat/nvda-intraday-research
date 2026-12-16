"""Summarize and visualize the frozen intraday dislocation study."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from run_dislocation import BASE, RISK, run_session

from ai_hft.backtest.metrics import selection_adjusted_probability
from ai_hft.research import VALID, partitions
from ai_hft.strategy.path_returns import outcomes


def analyze(run: Path, figures: Path) -> None:
    """Replay frozen-signal diagnostics and export exposure and validation charts."""
    freeze = json.loads((run / "freeze.json").read_text())
    saved = json.loads((run / "validation" / "run.json").read_text())
    if saved["frozen_candidate"] != freeze["candidate"]:
        raise ValueError("Validation does not match the frozen recipe.")
    development = pd.read_csv(run / "development" / "daily.csv")
    validation = pd.read_csv(run / "validation" / "daily.csv")
    selection_adjusted_probability(
        development.loc[development["scenario"].eq("latency_100")]
    ).to_csv(run / "development" / "selection-adjustment.csv")
    exposures = []
    for (scenario, month), rows in validation.groupby(["scenario", validation["date"].str[:7]]):
        exposures.append(
            {
                "month": month,
                "scenario": scenario,
                "session_count": len(rows),
                "entry_notional_peak_usd": rows["peak_entry_notional"].max(),
                "invested_seconds": rows["invested_seconds"].sum(),
                "time_in_market": rows["invested_seconds"].sum() / rows["session_seconds"].sum(),
            }
        )
    pd.DataFrame(exposures).to_csv(run / "validation" / "exposure.csv", index=False)

    labels = []
    root = Path("data/processed/research")
    for day, path in partitions(root, *VALID).items():
        frame, grids, signals, _ = run_session(path)
        direction = signals[freeze["mechanism"]]
        replay = outcomes(frame, grids[100], direction, day, BASE, RISK, horizon=freeze["horizon"])
        if not replay.empty:
            labels.append(replay.assign(date=day, side=direction.reindex(replay.index)))
    opportunities = pd.concat(labels) if labels else pd.DataFrame(columns=["status", "net_bps"])
    opportunities.to_parquet(run / "validation" / "opportunities.parquet")
    observed = opportunities.loc[opportunities["status"].eq("completed"), "net_bps"].astype(float)
    print("Frozen opportunity dispositions")
    print(opportunities["status"].value_counts().to_string())
    if len(observed):
        print(f"Completed conditional net outcome mean: {observed.mean():.4f} bp")

    figures.mkdir(parents=True, exist_ok=True)
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(15, 4.7), layout="constrained")
    dev = development.loc[development["scenario"].eq("latency_100")].assign(
        month=lambda table: table["date"].str[:7]
    )
    table = dev.groupby(["recipe", "month"])["net_pnl"].sum(min_count=1).unstack()
    table.index = [name.replace("_", " ") for name in table.index]
    table.plot.barh(ax=a, color=["#386888", "#a7794e"])
    a.set(title="Development | 100 ms", ylabel="", xlabel="Net P&L (USD)")
    a.axvline(0, color="#999999", lw=0.75)
    daily = validation.pivot(index="date", columns="scenario", values="net_pnl").sort_index()
    daily.index = pd.to_datetime(daily.index)
    daily.rename(
        columns={"latency_100": "100 ms", "latency_500": "500 ms", "double_cost": "Double costs"}
    ).cumsum().plot(ax=b, lw=2)
    b.set(title="Frozen validation | cumulative net", ylabel="USD", xlabel="")
    b.tick_params(axis="x", labelrotation=25)
    if len(observed):
        c.scatter(observed.to_numpy(), np.zeros(len(observed)), color="#386888", alpha=0.65)
        c.axvline(0, color="#999999", lw=0.75)
    else:
        c.text(0.5, 0.5, "No completed standalone paths", ha="center", transform=c.transAxes)
    c.set(title=f"Standalone validation outcomes | n={len(observed)}", xlabel="Net return (bp)")
    c.set_yticks([])
    fig.savefig(figures / "dislocation-validation.png", dpi=220)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("results/backtests/dislocation"))
    parser.add_argument("--figures", type=Path, default=Path("results/figures"))
    args = parser.parse_args()
    analyze(args.run, args.figures)


if __name__ == "__main__":
    main()
