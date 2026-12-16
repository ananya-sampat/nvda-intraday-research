"""Generate presentation figures and a reproducible Markdown research report."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.metrics import summary


def read_tables(run: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read durable audit tables, including runs with zero completed trades."""
    daily = pd.read_csv(run / "daily.csv", dtype={"date": str})
    metrics = pd.read_csv(run / "metrics.csv", dtype={"period": str})
    try:
        trades = pd.read_csv(run / "trades.csv", dtype={"date": str})
    except pd.errors.EmptyDataError:
        trades = pd.DataFrame()
    return daily, trades, metrics


def base_case(table: pd.DataFrame) -> pd.DataFrame:
    """Filter to the predetermined primary execution case."""
    return table.loc[table["scenario"].eq("latency_100")] if not table.empty else table


def calibration(run: Path) -> pd.DataFrame:
    """Compare average predicted and realized midpoint moves by prediction decile."""
    predictions = pd.read_parquet(run / "forecasts.parquet")
    rows = []
    for recipe, sample in predictions.groupby("recipe"):
        bins = pd.qcut(sample["prediction_bps"], 10, duplicates="drop")
        for _, group in sample.groupby(bins, observed=True):
            rows.append(
                {
                    "recipe": recipe,
                    "prediction_bps": group["prediction_bps"].mean(),
                    "realized_bps": group["realized_bps"].mean(),
                    "count": len(group),
                }
            )
    return pd.DataFrame(rows)


def markdown_table(table: pd.DataFrame) -> str:
    """Render a compact Markdown table without notebook-only dependencies."""
    columns = [str(column) for column in table.columns]
    body = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for row in table.itertuples(index=False, name=None):
        body.append(
            "| "
            + " | ".join(
                "—"
                if pd.isna(value)
                else f"{value:,.4g}"
                if isinstance(value, float)
                else str(value)
                for value in row
            )
            + " |"
        )
    return "\n".join(body)


def validation_figure(metrics: pd.DataFrame, path: Path) -> None:
    """Export comparable monthly net results using the same zero baseline."""
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(10, 7), layout="constrained")
    monthly = base_case(metrics).loc[lambda rows: rows["period"].ne("all")]
    data = monthly.pivot(index="recipe", columns="period", values="net_pnl")
    data.plot.barh(ax=axis, color=["#2c6684", "#d58b56"])
    axis.axvline(0, color="#363636", linewidth=0.8)
    axis.set(title="Walk-forward validation | 100 ms", xlabel="Net P&L (USD)", ylabel="")
    figure.savefig(path, dpi=220)
    plt.close(figure)


def final_figure(daily: pd.DataFrame, trades: pd.DataFrame, capital: float, path: Path) -> bool:
    """Report daily P&L, equity, drawdown and completed-trade distribution."""
    import matplotlib.pyplot as plt

    sample = base_case(daily).sort_values("date")
    if sample["net_pnl"].isna().any():
        return False
    sample = sample.set_index(pd.to_datetime(sample["date"]))
    equity = capital + sample["net_pnl"].cumsum()
    drawdown = equity / equity.cummax().clip(lower=capital) - 1
    figure, axes = plt.subplots(2, 2, figsize=(12, 7), layout="constrained")
    axes[0, 0].plot(equity.index, equity, color="#2c6684")
    axes[0, 0].set(title="Equity", ylabel="USD")
    axes[0, 1].plot(drawdown.index, 100 * drawdown, color="#b75249")
    axes[0, 1].set(title="Drawdown", ylabel="%")
    axes[1, 0].bar(sample.index, sample["net_pnl"], color="#2c6684")
    axes[1, 0].set(title="Daily net P&L", ylabel="USD")
    trade_sample = base_case(trades)
    if not trade_sample.empty:
        axes[1, 1].hist(trade_sample["net_pnl"], bins=25, color="#2c6684")
    else:
        axes[1, 1].text(
            0.5, 0.5, "No completed trades", ha="center", transform=axes[1, 1].transAxes
        )
    axes[1, 1].set(title="Completed trade P&L", xlabel="USD", ylabel="Trades")
    for axis in axes.ravel()[:3]:
        axis.tick_params(axis="x", labelrotation=20)
    figure.savefig(path, dpi=220)
    plt.close(figure)
    return True


def regimes(daily: pd.DataFrame, trades: pd.DataFrame) -> pd.DataFrame:
    """Describe final performance by entry volatility, time of day and volatile sessions."""
    days = base_case(daily).copy()
    fills = base_case(trades).copy()
    if not fills.empty:
        fills["regime"] = (
            pd.cut(
                fills["volatility_percentile"],
                [0.0, 0.33, 0.67, 1.0],
                include_lowest=True,
                labels=["Low", "Middle", "High"],
            )
            .astype("str")
            .fillna("Unavailable")
        )
        timestamps = pd.to_datetime(fills["decision_ns"], utc=True, unit="ns")
        hours = timestamps.dt.tz_convert("America/New_York").dt.hour
        fills["time"] = np.select(
            [hours < 11, hours < 14], ["Open–11", "11–14"], default="14–close"
        )
    november = days.loc[days["date"].str.startswith("2026-11")]
    extreme = november.nlargest(3, "session_nvda_rv")["date"]
    groups = {
        "Highest NVDA volatility in November": days["date"].isin(extreme),
        "Excluding those sessions": ~days["date"].isin(extreme),
    }
    rows = [
        {
            "group": name,
            "sessions": int(mask.sum()),
            "net_pnl": days.loc[mask, "net_pnl"].sum(min_count=1),
        }
        for name, mask in groups.items()
    ]
    if not fills.empty:
        for column in ("regime", "time"):
            rows.extend(
                {
                    "group": f"{column} | {name}",
                    "trades": len(group),
                    "net_pnl": group["net_pnl"].sum(),
                }
                for name, group in fills.groupby(column, observed=True)
            )
    return pd.DataFrame(rows)


def generate(validation: Path, final: Path | None, figures: Path, output: Path) -> None:
    """Write the report from archived outputs, with figures only when supported."""
    figures.mkdir(parents=True, exist_ok=True)
    _, _, validation_metrics = read_tables(validation)
    validation_figure(validation_metrics, figures / "validation-net-pnl.png")
    robust = validation_metrics.loc[validation_metrics["period"].eq("all")]
    table = robust.pivot(index="recipe", columns="scenario", values="net_pnl").reset_index()
    text = [
        "# Strategy evaluation",
        "All P&L is in USD. Signals were evaluated on Nasdaq CRWV displayed liquidity.",
        "## Walk-forward validation",
        (
            "The rule candidates were Nvidia lead-lag momentum, CRWV order-flow momentum and "
            "CRWV reversion after a liquidity shock. Ridge extensions used the same order-flow "
            "gate with and without Nvidia features. The table reports August–September net P&L."
        ),
        markdown_table(table),
    ]
    multiple_testing = validation / "selection_adjusted.csv"
    if multiple_testing.exists():
        text += [
            "### Candidate-search adjustment",
            (
                "One-sided max-statistic bootstrap p-values use joint five-session blocks in "
                "the base execution case. Candidate ranking uses the trading gate."
            ),
            markdown_table(pd.read_csv(multiple_testing)),
        ]
    if final is None:
        text += ["## Final evaluation", "Held-out results are unavailable."]
    else:
        daily, trades, metrics = read_tables(final)
        run = json.loads((final / "run.json").read_text())
        freeze = run["frozen"]
        capital = freeze["risk"]["capital"]
        primary = base_case(metrics).loc[lambda rows: rows["period"].eq("all")].iloc[0]
        valid_gate = freeze["passed_validation_gate"]
        supported = (
            valid_gate
            and primary["net_pnl"] > 0
            and primary["mean_daily_ci_low"] > 0
            and primary["unresolved_sessions"] == 0
        )
        text += [
            "## Frozen strategy",
            f"Recipe **{primary['recipe']}** was selected from {freeze['candidate_count']} variants. "
            + (
                "It passed the prespecified validation gate."
                if valid_gate
                else "No candidate passed the prespecified validation gate. "
                "This recipe was carried forward for diagnostic evaluation."
            ),
            freeze["selection_rule"],
            "## Untouched evaluation",
            f"{daily['date'].min()} through {daily['date'].max()}. "
            + (
                "The base-case result met the prespecified credibility criteria."
                if supported
                else "The evidence did not establish credible after-cost profitability."
            ),
            markdown_table(
                metrics.loc[metrics["period"].eq("all")].reindex(
                    columns=[
                        "scenario",
                        "sessions",
                        "trades",
                        "net_pnl",
                        "net_return",
                        "sharpe",
                        "sortino",
                        "max_drawdown",
                        "profit_factor",
                        "win_rate",
                    ]
                )
            ),
            "### Base-case economics",
            (
                f"The 95% moving-block interval for mean daily P&L was "
                f"${primary['mean_daily_ci_low']:.2f} to ${primary['mean_daily_ci_high']:.2f}. "
                "The flat cash benchmark earned $0 in this simulator."
            ),
            markdown_table(
                pd.DataFrame([summary(base_case(daily), base_case(trades), capital)])
                .T.reset_index()
                .set_axis(["Metric", "Value"], axis=1)
            ),
            "### Conditional midpoint forecasting",
            markdown_table(pd.read_csv(final / "prediction_metrics.csv")),
            "### Month, volatility and time-of-day slices",
            markdown_table(
                base_case(metrics).loc[
                    lambda rows: rows["period"].ne("all"),
                    [
                        "period",
                        "sessions",
                        "trades",
                        "net_pnl",
                    ],
                ]
            ),
            markdown_table(regimes(daily, trades)),
            (
                "The three largest realized NVDA volatility sessions in November define the "
                "extraordinary-session sensitivity. This ex-post slice did not affect selection."
            ),
        ]
        if not final_figure(daily, trades, capital, figures / "final-trading-performance.png"):
            text.append(
                "The equity figure is unavailable because at least one position could not be liquidated."
            )
    text += [
        "## Interpretation",
        (
            "The simulator conditions on observed Nasdaq top-of-book prices and sizes, with "
            "capture-clock timing, finite order timeout, displayed-depth limits, commissions and "
            "modeled slippage. Short availability, borrow economics, hidden liquidity, other venues "
            "and actual order routing require separate evidence. The moving-block interval is "
            "descriptive and does not adjust for the candidate search. Sharpe and Sortino use "
            "daily fixed-capital P&L and 252-session annualization."
        ),
    ]
    output.write_text("\n\n".join(text) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--final", type=Path)
    parser.add_argument("--figures", type=Path, default=Path("results/figures"))
    parser.add_argument("--output", type=Path, default=Path("reports/results.md"))
    args = parser.parse_args()
    generate(args.validation, args.final, args.figures, args.output)
    return 0
