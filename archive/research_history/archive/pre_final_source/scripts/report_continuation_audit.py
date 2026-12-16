"""Analyze attribution, dependent uncertainty and execution sensitivity."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def moving_intervals(series: pd.Series) -> list[dict]:
    """Bootstrap consecutive session blocks, retaining paired dates and idle days."""
    values = series.to_numpy()
    rows = []
    for length in (3, 5, 10):
        rng = np.random.default_rng(482)
        starts = rng.integers(
            0, len(values) - length + 1, (5_000, int(np.ceil(len(values) / length)))
        )
        idx = (starts[..., None] + np.arange(length)).reshape(5_000, -1)[:, : len(values)]
        means = values[idx].mean(axis=1)
        lo, hi = np.quantile(means, [0.025, 0.975])
        rows.append({"block_days": length, "mean_usd": values.mean(), "low": lo, "high": hi})
    return rows


def report(run: Path, figures: Path):
    matched = pd.read_csv(run / "trade-matches.csv")
    trades = pd.read_csv(run / "trades.csv")
    daily = pd.read_csv(run / "daily.csv")
    nvda = trades["recipe"].str.endswith("_nvda")
    focus = trades.loc[nvda & trades["scenario"].eq("latency_100")]
    fast = daily.loc[daily["scenario"].eq("latency_100") & daily["recipe"].str.endswith("_nvda")]
    joint = matched.loc[matched["match"].eq("both")]
    columns = ["entry_price_effect", "exit_price_effect", "size_fee_effect", "unmatched_effect"]
    parts = (
        matched[columns]
        .sum()
        .set_axis(["Matched entry", "Matched exit", "Size and fees", "Different trades"])
    )
    parts.to_csv(run / "attribution.csv", header=["usd"])
    disposition = matched.groupby(["match", "status_fast", "status_slow"], dropna=False)[
        "net_delta"
    ].agg(["size", "sum"])
    disposition.to_csv(run / "unmatched-dispositions.csv")
    totals = {}
    for name, series in (("trade", focus["net_pnl"]), ("session", fast["net_pnl"])):
        gains = series.nlargest(3)
        totals[name] = {
            "best": gains.iloc[0],
            "top_three": gains.sum(),
            "net_without_best": series.sum() - gains.iloc[0],
            "net_without_top_three": series.sum() - gains.sum(),
            "positive_total": series.loc[series.gt(0)].sum(),
            "negative_total": series.loc[series.lt(0)].sum(),
        }
    pd.DataFrame(totals).T.to_csv(run / "concentration.csv")
    estimates = []
    for scenario, d in daily.groupby("scenario"):
        board = d.pivot(index="date", columns="recipe", values="net_pnl").sort_index()
        base, filtered = sorted(board.columns)
        delta = board[filtered] - board[base]
        panels = {"all": board, **dict(tuple(board.groupby(board.index.str[:7])))}
        for period, subset in panels.items():
            x = delta.reindex(subset.index)
            for target, series in (("filtered_net", subset[filtered]), ("paired_increment", x)):
                for row in moving_intervals(series):
                    estimates.append(
                        {
                            "scenario": scenario,
                            "period": period,
                            "target": target,
                            "positive_sessions": int(series.gt(0).sum()),
                            "negative_sessions": int(series.lt(0).sum()),
                            "tied_sessions": int(series.eq(0).sum()),
                            **row,
                        }
                    )
    pd.DataFrame(estimates).to_csv(run / "uncertainty.csv", index=False)

    stages = joint.groupby(joint["exit_decision_ns_fast"].eq(joint["exit_decision_ns_slow"]))
    stages[["entry_price_effect", "exit_price_effect", "net_delta"]].agg(["size", "sum"]).to_csv(
        run / "exit-decision-comparison.csv"
    )
    folder = figures
    folder.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.2), layout="constrained")
    parts.plot.barh(ax=axes[0], color="#39708e")
    axes[0].axvline(0, color="#777", lw=0.7)
    axes[0].set(title="100 ms minus 500 ms | attribution", xlabel="USD")
    f = daily.loc[daily["recipe"].str.endswith("_nvda")]
    panel = f.pivot(index="date", columns="scenario", values="net_pnl").sort_index()
    panel.index = pd.to_datetime(panel.index)
    panel[["latency_100", "latency_500", "ioc_100", "ioc_500"]].rename(
        columns={
            "latency_100": "100 ms wait",
            "latency_500": "500 ms wait",
            "ioc_100": "100 ms IOC",
            "ioc_500": "500 ms IOC",
        }
    ).cumsum().plot(ax=axes[1])
    axes[1].set(title="Executable price sensitivity", ylabel="Cumulative net P&L (USD)", xlabel="")
    axes[1].tick_params(axis="x", labelrotation=25)
    series = fast.set_index(pd.to_datetime(fast["date"]))["net_pnl"]
    axes[2].bar(series.index, series, color=np.where(series.ge(0), "#39708e", "#ae7059"))
    axes[2].set(title="Daily P&L concentration | 100 ms", ylabel="USD", xlabel="")
    axes[2].tick_params(axis="x", labelrotation=25)
    fig.savefig(folder / "continuation-latency-audit.png", dpi=220)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", default=Path("results/backtests/continuation-audit"), type=Path)
    ap.add_argument("--figures", default=Path("results/figures"), type=Path)
    args = ap.parse_args()
    report(args.run, args.figures)


if __name__ == "__main__":
    main()
