"""Visualize the matched clean-session passive experiment and fill markouts."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from ai_hft.backtest.metrics import block_interval, summary

ATTEMPTED = {"completed", "expired", "post_only_rejected", "ambiguous_cross", "unresolved"}


def fill_summary(attempts: pd.DataFrame) -> pd.DataFrame:
    """Calculate observed fill counts with explicit ambiguity and acceptance denominators."""
    reports = []
    for (month, scenario), rows in attempts.groupby([attempts["date"].str[:7], "scenario"]):
        sent = rows.loc[rows["status"].isin(ATTEMPTED)]
        accepted = sent.loc[sent["status"].ne("post_only_rejected")]
        fills = accepted.loc[accepted["filled"].fillna(0).gt(0)]
        reports.append(
            {
                "month": month,
                "scenario": scenario,
                "submitted": len(sent),
                "post_only_accepted": len(accepted),
                "known_any_fill": len(fills),
                "fill_per_submission": len(fills) / len(sent) if len(sent) else float("nan"),
                "fill_per_accepted": len(fills) / len(accepted) if len(accepted) else float("nan"),
                "ambiguous_crosses": int(accepted["status"].eq("ambiguous_cross").sum()),
                "unresolved_exits": int(accepted["status"].eq("unresolved").sum()),
                "feed_unknown": int(rows["status"].eq("feed_integrity_unknown").sum()),
                "known_filled_shares": fills["filled"].sum(),
                "accepted_requested_shares": accepted["requested"].sum(),
            }
        )
    return pd.DataFrame(reports)


def comparison(daily: pd.DataFrame, trades: pd.DataFrame, capital: float) -> pd.DataFrame:
    """Report matched results by research window, including exclusions and paired intervals."""
    values = []
    daily = daily.assign(
        window=daily["date"]
        .str[:7]
        .map(lambda month: "validation" if month >= "2026-08" else "development")
    )
    resolved = (
        daily.loc[daily["recipe"].eq("passive")]
        .pivot(index="date", columns="scenario", values="unresolved_shares")
        .eq(0)
    )
    common = resolved.index[resolved.all(axis=1)]
    for (window, scenario), rows in daily.groupby(["window", "scenario"]):
        passive = rows.loc[rows["recipe"].eq("passive")].sort_values("date")
        valid = passive.loc[passive["unresolved_shares"].eq(0), "date"]
        for cohort, dates in (
            ("resolved_for_scenario", valid),
            ("resolved_all_scenarios", valid[valid.isin(common)]),
        ):
            selected = rows.loc[rows["date"].isin(dates)].sort_values("date")
            wide = selected.pivot(index="date", columns="recipe", values="net_pnl")
            diff = wide["passive"] - wide["marketable"] if len(wide) else pd.Series(dtype=float)
            lower, upper = block_interval(diff.to_numpy(dtype=float))
            for recipe, days in selected.groupby("recipe"):
                fills = trades.loc[
                    trades["recipe"].eq(recipe)
                    & trades["scenario"].eq(scenario)
                    & trades["date"].isin(dates)
                ]
                values.append(
                    {
                        "window": window,
                        "scenario": scenario,
                        "cohort": cohort,
                        "recipe": recipe,
                        "audited_sessions": len(passive),
                        "excluded_sessions": len(passive) - len(dates),
                        **summary(days, fills, capital),
                        "paired_delta_ci_low": lower,
                        "paired_delta_ci_high": upper,
                    }
                )
    report = pd.DataFrame(values)
    report.loc[report["recipe"].eq("passive"), ["gross_pnl", "spread_cost", "slippage"]] = float(
        "nan"
    )
    return report


def figures(run: Path, folder: Path) -> None:
    """Export net results on paired clean dates alongside trade-level passive markouts."""
    daily = pd.read_csv(run / "daily.csv")
    trades = pd.read_csv(run / "trades.csv")
    attempts = pd.read_csv(run / "attempts.csv")
    fill_summary(attempts).to_csv(run / "fill-summary.csv", index=False)
    capital = json.loads((run / "run.json").read_text())["risk"]["capital"]
    comparison(daily, trades, capital).to_csv(run / "window-comparison.csv", index=False)
    keys = ["date", "scenario", "decision_ns", "side"]
    fields = [*keys, "fill_ns", "price", "shares", "net_pnl"]
    pairs = trades.query('recipe == "marketable"')[fields].merge(
        trades.query('recipe == "passive"')[fields],
        on=keys,
        suffixes=("_marketable", "_passive"),
        validate="one_to_one",
    )
    pairs["entry_improvement_per_share"] = pairs["side"] * (
        pairs["price_marketable"] - pairs["price_passive"]
    )
    for execution in ("marketable", "passive"):
        pairs[f"net_per_share_{execution}"] = (
            pairs[f"net_pnl_{execution}"] / pairs[f"shares_{execution}"]
        )
    pairs.to_csv(run / "same-signal-fills.csv", index=False)
    dates = daily.query('recipe == "passive" and unresolved_shares == 0')[["date", "scenario"]]
    matched = daily.merge(dates, on=["date", "scenario"], validate="many_to_one")
    base = matched.loc[matched["scenario"].eq("latency_100")]
    figure, axes = plt.subplots(1, 2, figsize=(11.5, 4.2), layout="constrained")
    pnl = base.pivot(index="date", columns="recipe", values="net_pnl").sort_index()
    pnl.index = pd.to_datetime(pnl.index)
    pnl.cumsum().plot(ax=axes[0], color=["#446a85", "#b07048"])
    axes[0].axvline(pd.Timestamp("2026-08-01"), color="#aaa", ls="--")
    axes[0].set(
        title="Matched sessions with resolved inventory | 100 ms",
        xlabel="Session",
        ylabel="Cumulative net P&L (USD)",
    )
    validation = trades.query('recipe == "passive" and scenario == "latency_100"').loc[
        lambda x: x["date"].ge("2026-08-01")
    ]
    if not validation.empty:
        columns = [f"markout_{h}s_bps" for h in (1, 5, 30)]
        for index, column in enumerate(columns, start=1):
            values = validation[column].dropna()
            axes[1].scatter([index] * len(values), values, color="#326680", alpha=0.8)
            axes[1].hlines(values.median(), index - 0.18, index + 0.18, color="#b07048", lw=2)
        axes[1].set_xticks([1, 2, 3], ["1 s", "5 s", "30 s"])
        axes[1].axhline(0, color="#aaa", ls="--")
    else:
        axes[1].text(
            0.5, 0.5, "No completed validation fills", ha="center", transform=axes[1].transAxes
        )
    axes[1].set(title="Passive fill-to-mid markouts | validation", ylabel="Signed basis points")
    folder.mkdir(parents=True, exist_ok=True)
    figure.savefig(folder / "passive-mbo-validation.png", dpi=220)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("results/backtests/passive-mbo"))
    parser.add_argument("--figures", type=Path, default=Path("results/figures"))
    args = parser.parse_args()
    figures(args.run, args.figures)


if __name__ == "__main__":
    main()
