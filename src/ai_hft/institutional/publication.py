"""Generate the institutional research paper, figures, executive summary and notebooks."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nbformat
import numpy as np
import pandas as pd

from ai_hft.final_figures import BLUE, GREEN, GREY, RED, save, style
from ai_hft.institutional.data import ROOT

LABELS = {
    "frozen_ioc": "Frozen IOC",
    "twap180_childfees": "TWAP 180s / child fees",
    "pov180_childfees": "POV 180s / child fees",
    "pov180_parentfees": "POV 180s / parent minimum",
    "front300_parentfees": "Front 300s / parent minimum",
    "front300_childfees": "Front 300s / child fees",
    "front300_childfees_depth10": "Front / 10% accessible depth",
    "front300_childfees_depth10_double": "Front / 10% depth + double costs",
    "pov300_parentfees": "POV 300s / parent minimum",
    "front300_childfees_decisionbound": "Front / decision + arrival bounds",
    "pov180_parentfees_decisionbound": "POV / decision + arrival bounds",
}
FIGURES = {
    "01_frozen_ioc_capacity": "Scaling risk, exposure and capital does not remove the unchanged 25% displayed-depth bottleneck. Both panels use real frozen-rule replays.",
    "02_deployment_completion": "Actual entry notional and risk-target completion across capital scales; target completion is quantity-weighted across all signal days.",
    "03_parent_capacity": "Positive modeled parent execution is not evidence of actual institutional fills or independently validated alpha.",
    "04_impact_scenarios": "All heatmap cells use the same 158 sessions with lagged forecasts. Y is an uncalibrated average-cost scenario coefficient.",
    "05_cost_attribution": "Costs per entry-notional basis point at 1,000x; spread/slippage are embedded in quoted execution gross. Added impact is not charged twice.",
    "06_period_comparison": "Previously explored April–September and later October–November are both reused. Periods have unequal session counts.",
    "07_execution_participation": "Entry participation is relative to historical venue volume known by child decisions. It is not consolidated-market participation.",
    "08_uncertainty": "Five-session moving-block bootstrap intervals for mean daily net P&L, conditional on the selected rule and execution scenario. No interval corrects all prior search.",
    "09_representative_trajectory": "Earliest completed conservative front-loaded 1,000x parent, selected chronologically; these are simulated fills against real records.",
    "10_capital_hurdle": "A hypothetical 3% annual capital hurdle is an opportunity-cost comparison, not an additional execution fee or a claim about current cash rates.",
    "11_signal_markouts": "Signed midpoint markouts are descriptive across accepted signals, not executable trading profits or independent predictive tests.",
}


def md(frame: pd.DataFrame) -> str:
    def fmt(v):
        if isinstance(v, (float, np.floating)):
            if not np.isfinite(v):
                return "unavailable"
            return f"{v:.6g}" if 0 < abs(v) < 0.01 else f"{v:,.3f}"
        return str(v)

    return "\n".join(
        [
            "| " + " | ".join(map(str, frame.columns)) + " |",
            "| " + " | ".join(["---"] * len(frame.columns)) + " |",
            *[
                "| " + " | ".join(fmt(x) for x in row) + " |"
                for row in frame.itertuples(index=False, name=None)
            ],
        ]
    )


def figures(metrics, impact):
    folder = ROOT / "figures"
    folder.mkdir(exist_ok=True)
    style()
    allmetrics = metrics.query("period == 'all'")
    ioc = allmetrics.query("method == 'frozen_ioc'").sort_values("scale")
    chosen = [
        "frozen_ioc",
        "pov180_childfees",
        "front300_childfees",
        "front300_childfees_decisionbound",
        "front300_childfees_depth10_double",
    ]
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
    axes[0].plot(ioc.scale, ioc.net_pnl, "o-", color=BLUE)
    axes[0].axhline(0, color="grey", lw=0.7)
    axes[0].set(
        ylabel="Net P&L (USD)", title="Frozen NVDA IOC | 163 examined sessions, April–November 2026"
    )
    axes[1].plot(ioc.scale, ioc.mean_entry_notional, "o-", color=GREEN)
    axes[1].set(
        xscale="log",
        xlabel="Proportional scale (1x–1,000x)",
        ylabel="Mean executed entry notional (USD)",
    )
    save(fig, "01_frozen_ioc_capacity", folder)
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    for method in chosen:
        g = allmetrics[allmetrics.method.eq(method)].sort_values("scale")
        axes[0].plot(g.allocated_capital, g.mean_entry_notional, "o-", label=LABELS[method])
        axes[1].plot(g.allocated_capital, 100 * g.quantity_completion, "o-", label=LABELS[method])
    axes[0].set(
        xscale="log",
        yscale="log",
        xlabel="Allocated capital (USD, log scale)",
        ylabel="Mean entry notional (USD, log scale)",
        title="Allocation is not deployment",
    )
    axes[1].set(
        xscale="log",
        xlabel="Allocated capital (USD, log scale)",
        ylabel="Filled risk-target quantity (%)",
        title="Entry completion | April–November 2026",
    )
    axes[1].legend(fontsize=8, loc="upper right")
    save(fig, "02_deployment_completion", folder)
    fig, ax = plt.subplots(figsize=(11, 5))
    for method in chosen[1:]:
        g = allmetrics[allmetrics.method.eq(method)].sort_values("scale")
        ax.plot(g.scale, g.net_pnl / 1000, "o-", label=LABELS[method])
    ax.axhline(0, color="grey", lw=0.7)
    ax.set(
        xscale="log",
        xlabel="Scale | April–November 2026",
        ylabel="Net P&L (USD thousands)",
        title="Parent-order capacity | no additional impact, modeled fills",
    )
    ax.legend(fontsize=9)
    save(fig, "03_parent_capacity", folder)
    methods = chosen
    h = (
        impact.query("period == 'all' and scale == 1000 and impact_model == 'square_root'")
        .pivot(index="method", columns="impact_y", values="net_pnl")
        .reindex(methods)
        / 1000
    )
    zero = (
        impact.query("period == 'all' and scale == 1000 and impact_model == 'common_zero'")
        .set_index("method")
        .net_pnl.reindex(methods)
        / 1000
    )
    h.insert(0, 0.0, zero)
    fig, ax = plt.subplots(figsize=(10, 5))
    im = ax.imshow(h.to_numpy(), aspect="auto", cmap="RdYlGn")
    ax.set_xticks(range(len(h.columns)), [str(x) for x in h.columns])
    ax.set_yticks(range(len(h)), [LABELS[x] for x in h.index])
    ax.set(
        xlabel="Uncalibrated square-root Y",
        title="1,000x impact scenarios | same 158 sessions, USD thousands",
    )
    for i in range(len(h)):
        for j in range(len(h.columns)):
            ax.text(j, i, f"{h.iloc[i, j]:.1f}", ha="center", va="center", color="black")
    fig.colorbar(im, ax=ax, label="Net P&L (USD thousands)")
    save(fig, "04_impact_scenarios", folder)
    cost = (
        impact.query(
            "period == 'all' and scale == 1000 and impact_model == 'square_root' and impact_y == 0.5"
        )
        .set_index("method")
        .reindex(chosen[1:])
    )
    fig, ax = plt.subplots(figsize=(11, 5))
    bottom = np.zeros(len(cost))
    denom = cost.mean_entry_notional * cost.trades
    for column, label, color in [
        ("spread_cost", "Crossed spread", GREY),
        ("slippage", "Adverse slippage", BLUE),
        ("fees", "Commission", GREEN),
        ("borrow_cost", "Borrow", "#a9b4c2"),
        ("impact_cost", "Added impact Y=.5", RED),
    ]:
        values = cost[column] / denom * 10000
        ax.bar(range(len(cost)), values, bottom=bottom, label=label, color=color)
        bottom += values
    ax.set_xticks(
        range(len(cost)), [LABELS[x].replace(" / ", "\n") for x in cost.index], fontsize=8
    )
    ax.set(
        ylabel="Cost (basis points of total entry notional)",
        title="1,000x cost attribution | common 158-session sample",
    )
    ax.legend(fontsize=8, ncols=3)
    save(fig, "05_cost_attribution", folder)
    fig, ax = plt.subplots(figsize=(11, 5))
    names = chosen[1:]
    x = np.arange(len(names))
    for offset, period, color, label in [
        (-0.18, "apr_sep", BLUE, "April–September"),
        (0.18, "oct_nov", GREEN, "October–November"),
    ]:
        values = (
            metrics.query("scale == 1000 and period == @period")
            .set_index("method")
            .net_pnl.reindex(names)
        )
        ax.bar(x + offset, values / 1000, width=0.36, label=label, color=color)
    ax.set_xticks(x, [LABELS[n].replace(" / ", "\n") for n in names], fontsize=8)
    ax.set(
        ylabel="Net P&L (USD thousands)",
        title="Reused periods separately | 1,000x, no added impact",
    )
    ax.axhline(0, color="grey", lw=0.7)
    ax.legend()
    save(fig, "06_period_comparison", folder)
    part = (
        pd.read_csv(ROOT / "tables/participation.csv")
        .query("scale == 1000")
        .set_index("method")
        .reindex(chosen[1:])
    )
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    x = np.arange(len(part))
    axes[0].bar(x, part.mean_entry_participation * 100, color=BLUE)
    axes[0].set_xticks(x, [LABELS[n].replace(" / ", "\n") for n in part.index], fontsize=7)
    axes[0].set(
        ylabel="Mean entry / known venue volume (%)",
        title="Execution intensity | April–November 2026",
    )
    for method in chosen[1:]:
        row = allmetrics.query("method == @method and scale == 1000").iloc[0]
        axes[1].scatter(
            row.mean_entry_span_seconds, 100 * row.quantity_completion, s=70, label=LABELS[method]
        )
    axes[1].set(
        xlabel="Mean first-to-last entry-fill span (seconds)",
        ylabel="Filled target quantity (%)",
        title="Completion versus duration | 1,000x",
    )
    axes[1].legend(fontsize=7)
    save(fig, "07_execution_participation", folder)
    ci = impact.query("period == 'all' and impact_model == 'square_root' and impact_y == 0.5")
    wanted = [
        ("frozen_ioc", 1),
        ("frozen_ioc", 1000),
        ("pov180_childfees", 1000),
        ("front300_childfees", 1000),
        ("front300_childfees_decisionbound", 1000),
        ("front300_childfees_depth10_double", 1000),
    ]
    fig, ax = plt.subplots(figsize=(11, 5))
    for i, (method, scale) in enumerate(wanted):
        row = ci.query("method == @method and scale == @scale").iloc[0]
        point = row.net_pnl / row.sessions
        ax.plot([row.mean_daily_ci_low, row.mean_daily_ci_high], [i, i], color=BLUE, lw=2)
        ax.scatter(point, i, color=GREEN, s=40)
    ax.axvline(0, color=RED, ls="--")
    ax.set_yticks(range(len(wanted)), [LABELS[m] + f" ({s}x)" for m, s in wanted])
    ax.set(
        xlabel="Mean daily net P&L (USD) and conditional 95% interval",
        title="Uncertainty | Y=.5 square-root cash overlay, same 158 sessions",
    )
    save(fig, "08_uncertainty", folder)
    parent = pd.read_csv(ROOT / "private/visibility_daily.csv")
    row = (
        parent.query(
            "method == 'front300_childfees_decisionbound' and scale == 1000 and completed_trades == 1"
        )
        .sort_values("date")
        .iloc[0]
    )
    fills = (
        pd.read_parquet(ROOT / "private/visibility_checkpoints" / f"{row.date}.parquet")
        .query("method == 'front300_childfees_decisionbound' and scale == 1000")
        .sort_values("fill_ns")
    )
    minutes = (fills.fill_ns - fills.fill_ns.min()) / 60e9
    entry = fills[fills.leg.eq("entry")]
    fig, axes = plt.subplots(2, 1, figsize=(11, 6))
    axes[0].step(minutes, fills.inventory, where="post", color=BLUE, label="Simulated inventory")
    axes[0].axhline(row.desired_shares, color=GREY, ls="--", label="Risk target")
    axes[0].set(
        title=f"Earliest conservative large parent | {row.date} | model net ${row.net_pnl:,.0f}",
        ylabel="Inventory (shares)",
    )
    axes[0].legend()
    axes[1].step(
        (entry.fill_ns - fills.fill_ns.min()) / 60e9,
        entry.shares.cumsum(),
        where="post",
        color=GREEN,
        label="Cumulative entry fills",
    )
    axes[1].set(xlabel="Minutes since first simulated fill", ylabel="Cumulative entry shares")
    axes[1].legend()
    save(fig, "09_representative_trajectory", folder)
    h = (
        pd.read_csv(ROOT / "tables/capital_hurdles.csv")
        .query("scale == 1000 and capital_hurdle_annual == 0.03")
        .set_index("method")
        .reindex(chosen[1:])
    )
    fig, ax = plt.subplots(figsize=(11, 5))
    x = np.arange(len(h))
    ax.bar(
        x - 0.18, h.net_before_hurdle / 1000, 0.36, label="Modeled net before hurdle", color=BLUE
    )
    ax.bar(
        x + 0.18,
        h.surplus_after_hurdle / 1000,
        0.36,
        label="Surplus after 3% allocated-capital hurdle",
        color=RED,
    )
    ax.axhline(0, color="grey", lw=0.7)
    ax.set_xticks(x, [LABELS[m].replace(" / ", "\n") for m in h.index], fontsize=8)
    ax.set(
        ylabel="USD thousands | $25m allocated",
        title="Economic capital hurdle | 163 sessions, hypothetical 3% annual",
    )
    ax.legend(fontsize=8)
    save(fig, "10_capital_hurdle", folder)
    mark = pd.read_csv(ROOT / "tables/signal_markouts.csv")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(mark.horizon_seconds, mark["mean"], "o-", label="Mean", color=BLUE)
    ax.plot(mark.horizon_seconds, mark["median"], "o-", label="Median", color=GREEN)
    ax.axhline(0, color="grey", lw=0.7)
    ax.set(
        xscale="log",
        xlabel="Seconds after accepted signal",
        ylabel="Signed midpoint markout (basis points)",
        title="Execution-delay context | accepted signals, April–November 2026",
    )
    ax.legend()
    save(fig, "11_signal_markouts", folder)
    (ROOT / "figure_manifest.json").write_text(json.dumps(FIGURES, indent=2))


def notebooks():
    folder = Path("notebooks/institutional")
    folder.mkdir(exist_ok=True)
    setup = """from pathlib import Path
import json
import pandas as pd
from IPython.display import display, Image
root = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p/'configs/institutional/research.json').exists())
results=root/'results/institutional'
def table(name): return pd.read_csv(results/'tables'/f'{name}.csv')
def figure(name): display(Image(filename=str(results/'figures'/f'{name}.png')))
assert json.loads((results/'baseline_audit.json').read_text())['status']=='passed'
"""
    books = {
        "01_baseline_and_capacity": [
            (
                "md",
                "# Institutional capacity I: baseline, scaling and binding constraints\n\nThe original signal and source are preserved on main. All 163 April–November 2026 sessions are examined history. This notebook reads actual saved summaries; expensive event processing occurs outside notebooks.",
            ),
            ("code", setup),
            (
                "code",
                "display(json.loads((results/'baseline_audit.json').read_text()))\ndisplay(table('capacity_no_additional_impact').query(\"method == 'frozen_ioc' and period == 'all'\")[['scale','trades','net_pnl','mean_entry_notional','quantity_completion','net_return']])",
            ),
            (
                "md",
                r"## Risk target and the capacity ceiling"
                + "\n\n"
                + r"The uncapped desired quantity is $Q_s=\lfloor\min(75s,10000s/m,25s/[m\max(0.008,\hat\sigma\sqrt{30})])\rfloor$. The frozen IOC additionally caps decision quantity at 25% of the smaller displayed side and rejects a full order exceeding 25% of arrival-side depth. Allocating capital does not create new shares to execute. The nominal maximum risk-derived entry notional is $25s/0.008=3125s$, even before volatility or liquidity constraints.",
            ),
            ("code", "figure('01_frozen_ioc_capacity')\nfigure('02_deployment_completion')"),
            (
                "code",
                "display(table('ioc_decomposition'))\ndisplay(table('binding_thresholds'))\ndisplay(table('allocation_only'))",
            ),
            (
                "md",
                "The matched decomposition separates size/fee amortization, exit-path changes and lost/new trade membership. No configuration is promoted from a pooled maximum. Original reports, datasets and notebooks remain unchanged.",
            ),
        ],
        "02_execution_and_impact": [
            (
                "md",
                "# Institutional capacity II: execution, liquidity and impact\n\nAll plotted orders are simulated against real Databento MBP-1 records. The one-level venue feed cannot prove counterfactual institutional fills, queue priority, hidden liquidity or endogenous impact.",
            ),
            ("code", setup),
            (
                "md",
                r"## Causal schedules and depletion"
                + "\n\n"
                + r"TWAP releases target quantity by elapsed time; POV releases at most $\rho[V(t)-V(t_0)]$ using observed volume only. The front-loaded schedule uses $1-\sinh[2(1-u)]/\sinh(2)$, an uncalibrated Almgren–Chriss-inspired scenario. Per-price available credit is depleted on fills, increases only with observed positive depth changes and stays depleted on an unchanged quote or price revisit. The stricter reference also caps usable arrival depth by the two-sided book known at the child decision. Entry is canceled permanently on a stop, target, timeout or session exit; liquidation is also partial.",
            ),
            ("code", "figure('03_parent_capacity')\nfigure('09_representative_trajectory')"),
            (
                "md",
                r"## Impact is a scenario, not a calibrated estimate"
                + "\n\n"
                + r"For each parent leg, cumulative adverse cost is proportional to $mY\sigma Q^{1+p}/V^p$, with $p=1/2$ or $1$. Incremental costs telescope across child fills at a constant price, so splitting does not erase concave impact. Volume and volatility forecasts are lagged twenty-session means with five observations required. Compare all impact coefficients on the same 158-date subset; the first five dates remain in no-added-impact results. Historical prices and stop paths are not endogenously changed by the overlay.",
            ),
            (
                "code",
                "figure('04_impact_scenarios')\nfigure('05_cost_attribution')\nfigure('07_execution_participation')",
            ),
            (
                "code",
                "display(table('participation').query('scale == 1000'))\ndisplay(table('fee_schedule_sensitivity').query('scale == 1000').head(8))",
            ),
            (
                "md",
                "Original $0.008/share, $0.35/order fees remain the benchmark. Parent-minimum aggregation is hypothetical. The public $0.0035 tiered example excludes exchange/regulatory charges unless separately scenario-added; it is not an all-in institutional quote. See the paper for primary sources and limitations.",
            ),
        ],
        "03_capital_uncertainty_and_conclusions": [
            (
                "md",
                "# Institutional capacity III: uncertainty, economic capital and conclusions\n\nThe experiment registry includes all execution/scenario configurations and failures. None is independently confirmed. A positive cash-flow simulation is distinct from an institutional allocation decision.",
            ),
            ("code", setup),
            (
                "code",
                "figure('06_period_comparison')\nfigure('08_uncertainty')\nfigure('10_capital_hurdle')",
            ),
            (
                "md",
                "## What capacity means\n\nOperational completion, positive point-estimate P&L, maximum modeled dollar P&L, maximum modeled Sharpe and statistically justified capital are different quantities. The 90% completion threshold is an explicit diagnostic convention, not a discovered optimum. No independent allocation is justified by these reused dates. A 3% capital hurdle is hypothetical and is not mixed into trading-cost accounting.",
            ),
            (
                "code",
                "display(table('capital_frontier'))\ndisplay(table('allocation_decisions'))\ndisplay(table('walkforward_allocation'))\ndisplay(table('marginal_capacity').query(\"method == 'frozen_ioc'\"))\ndisplay(table('regimes').query('scale == 1000').head(12))",
            ),
            (
                "md",
                "## Inference and next evidence\n\nFive-session moving-block intervals retain idle days and serial dependence but condition on the selected historical rule. They do not erase prior strategy selection or unrecorded research. The later period is not a pristine holdout. Additional NVDA MBO/MBP-10 can validate observed replenishment and deeper depth; consolidated quotes/trades improve routing and participation estimates; broker parent-child execution logs are needed for impact calibration. Unseen forward dates must follow the new freeze. No purchase or paid API request was made.",
            ),
            (
                "code",
                "registry=[json.loads(line) for line in (results/'experiment_registry.jsonl').read_text().splitlines()]\nprint('Recorded execution/scenario configurations:',len(registry))\nprint('All inference labels:',sorted({r['inference_status'] for r in registry}))",
            ),
            (
                "md",
                "Read `reports/institutional/RESEARCH_PAPER.md`, `EXECUTIVE_SUMMARY.md`, `RESEARCH_LOG.md` and `ADDITIONAL_DATA.md` for final numeric findings, assumptions, model weaknesses and research decisions. No strategy is presented as independently validated alpha.",
            ),
        ],
    }
    for name, sections in books.items():
        book = nbformat.v4.new_notebook(
            cells=[
                nbformat.v4.new_markdown_cell(text)
                if kind == "md"
                else nbformat.v4.new_code_cell(text)
                for kind, text in sections
            ]
        )
        book.metadata.kernelspec = {
            "name": "python3",
            "display_name": "Python 3 (institutional research)",
            "language": "python",
        }
        nbformat.validate(book)
        nbformat.write(book, folder / (name + ".ipynb"))


def paper(metrics, impact):
    out = Path("reports/institutional")
    out.mkdir(exist_ok=True)
    allm = metrics.query("period == 'all'")

    def row(method, scale=1000):
        return allm.query("method == @method and scale == @scale").iloc[0]

    row("frozen_ioc", 1)
    large = row("frozen_ioc")
    row("front300_childfees")
    strict = row("front300_childfees_decisionbound")
    double = row("front300_childfees_depth10_double")
    stress = impact.query(
        "period == 'all' and method == 'front300_childfees_decisionbound' and scale == 1000 and impact_model == 'square_root' and impact_y == 0.5"
    ).iloc[0]
    small = allm.query("method == 'frozen_ioc'").sort_values("scale")
    parent = allm.query('scale == 1000 and method != "frozen_ioc"').copy()
    selected = parent[
        [
            "method",
            "trades",
            "net_pnl",
            "mean_entry_notional",
            "quantity_completion",
            "mean_daily_ci_low",
            "mean_daily_ci_high",
        ]
    ]
    pd.read_csv(ROOT / "tables/participation.csv").query("scale == 1000")
    bestpoint = allm.loc[allm.net_pnl.idxmax()]
    registry = [
        json.loads(s) for s in (ROOT / "experiment_registry.jsonl").read_text().splitlines()
    ]
    chronological = metrics.query("method == 'front300_childfees_decisionbound' and scale == 1000")[
        [
            "period",
            "sessions",
            "trades",
            "net_pnl",
            "daily_sharpe",
            "mean_daily_ci_low",
            "mean_daily_ci_high",
        ]
    ]
    concentration = (
        pd.read_csv(ROOT / "tables/concentration.csv")
        .query("method == 'front300_childfees_decisionbound' and scale == 1000")
        .iloc[0]
    )
    text = f"""# From Retail Backtest to Institutional Capacity: NVDA Opening-Range Execution, Impact and Capital

## Abstract

This study asks whether a selected intraday signal can support one thousand times its original allocation. An exact event replay reproduces **163 sessions, 93 trades, $256.30 net and $120.56 modeled transaction costs** over April 1–November 20, 2026. The unchanged full-order IOC strategy does not scale: at 1,000× nominal capital it executes only **${large.mean_entry_notional:,.0f} mean entry notional**, completes **{large.quantity_completion * 100:.3f}%** of risk-target quantity and earns **${large.net_pnl:,.2f}**. Parent-order simulations execute materially more but change the execution policy and trade sample. A stricter front-loaded reference, bounded by both decision-visible and arrival-visible depth, executes **${strict.mean_entry_notional:,.0f} mean entry notional** and earns **${strict.net_pnl:,.0f}** before additional impact on 163 sessions. With an uncalibrated square-root coefficient Y=0.5, it earns **${stress.net_pnl:,.0f} on the common 158-session impact sample**. Its conditional 95% interval for mean daily net is **[${stress.mean_daily_ci_low:,.0f}, ${stress.mean_daily_ci_high:,.0f}]**, spanning zero. These are cash-flow scenarios using a sampled one-level venue book, not observed institutional fills or independently established strategy capacity. The central finding is that a dollar-risk multiplier is not a deployment multiplier; accessible replenishment, timing, partial liquidation, statistical uncertainty and the economic cost of reserved capital are separate constraints.

## 1. Research motivation and preservation

The professor's 1,000× question changes the research problem from finding a positive small-account backtest to determining whether a signal can be converted into an economically useful inventory path. A naive multiplication assumes identical fills, trade membership, execution speed and average costs. None is automatic. We distinguish a frozen-strategy capacity test, alternative execution policies, uncalibrated impact scenarios and a capital-allocation assessment.

The extension is isolated on `research/institutional-capacity`. The starting main commit and original tracked-file hashes are in `configs/institutional/original_freeze.json`. The original signal, backtest engine, configuration, published results and notebooks are preserved. Only a new README section and Git exclusion rules are appended. The local origin retains the earlier repository name; no remote configuration was changed, no push or merge occurred and no paid data call was made.

The original 15-minute rule uses **09:31–09:45 minute-end midpoints**, not conventional trade OHLC. A first breakout by minute 120 requires acceptance at the next minute; failed acceptance abandons the session. The $25 risk budget, 75-share/$10,000 caps, 80bp stop, 160bp target, 30-minute horizon and 500ms IOC remain authoritative. Risk and exposure caps scale proportionally only in the isolated capacity experiments. The inherited session liquidation trigger is 91 seconds before close and is not silently changed.

## 2. Data, coverage and baseline audit

Purchased Databento **XNAS.ITCH MBP-1** files contain venue BBO prices/quantities, exchange and capture timestamps, actions, flags, sizes, instrument identifiers and venue sequences. Normalized Parquet preserves those fields. Existing causal one-second features contain traded venue volume and volatility. Availability is the later of exchange and capture time, maximum quote age is two seconds, and arrival quotes use backward as-of matching. Invalidations are retained; the model never waits for a favorable future quote. [Databento's MBP-1 specification](https://databento.com/docs/schemas/mbp-1) describes a one-level event schema, not hidden liquidity or a consolidated national book.

The sample includes all **163 expected sessions**: 126 April–September and 37 October–November through November 20. These are reused development and diagnostic histories, not pristine holdouts. Earlier symbol-resolution warnings remain in the inherited provenance and are not interpreted as fabricated price observations. Original raw and processed inputs are read-only links. New projected arrival-book caches are private, licensed derivatives.

Fresh scale-one replay matches all 93 archived trade memberships, quantities, directions and decision/fill timestamps. Maximum trade-net discrepancy is below 4e-15 dollars. Mean executed entry notional is **$1,921.60**, mean quantity **9.29 shares**, maximum **17 shares**. The 75-share configured limit was therefore not binding in actual original fills. Midpoint-reference gross is $376.86; quoted execution gross is $321.89; spread is $19.25, adverse slippage $35.72, fees $65.10 and borrow $0.49. The reconciliation is gross minus these costs equals $256.30 net; midpoint gross is not a fill assumption.

Earlier cross-stock regressions, reversal, cointegration, passive CRWV MBO and quote-wait-sensitive continuation were reviewed. Increasing size does not itself repair their weak gross signal or unfavorable crossing economics. Their failure records are preserved. We do not reintroduce them without a new capacity mechanism; this extension instead isolates the selected signal's execution bottlenecks.

## 3. Mathematical capacity and risk target

For scale s, signal midpoint m and trailing RMS minute return sigma, the uncapped target is the floor of the minimum of 75s shares, 10,000s/m shares, and 25s divided by m times max(0.008, sigma times sqrt(30)). The frozen model further limits submitted quantity to 25% of the smaller displayed decision side and requires the entire quantity to fit within 25% of arrival-side depth. A failed full-size arrival admission is not replaced by a later favorable entry.

The sizing rule implies a nominal risk-derived notional ceiling of **25s/0.008 = 3,125s dollars**, before volatility or liquidity. Thus $25m allocated does not imply $25m deployed, even with infinite execution capacity: at 1,000× the risk-derived reference ceiling is about $3.125m at the initial mark. Price changes, partial entry and fees make this a sizing identity, not a guaranteed loss cap or a funding requirement.

Desired risk quantity, decision-capped quantity, submitted attempts, unique parent target released, executed entry shares, unfilled target and liquidated shares are distinct. Submitted child-share attempts can exceed a unique parent target because unfilled shares are retried; they are not counted as extra executed inventory. Completion is quantity-weighted executed shares divided by desired shares across signal days, including rejected parents. Liquidation completion is separate.

## 4. Frozen IOC results and the binding constraint

{md(small[["scale", "trades", "net_pnl", "mean_entry_notional", "quantity_completion", "net_return", "mean_daily_ci_low", "mean_daily_ci_high"]])}

![Frozen IOC curve](../../results/institutional/figures/01_frozen_ioc_capacity.png)

*Figure 1. Changing allocated capital eventually changes no actual inventory. Conditional intervals refer to mean daily dollars, including idle sessions.*

At and beyond 10× the same 78 trades and dollar P&L recur; nominal capital can rise from $250,000 to $25m without increasing executed notional. Here `net_return` and quantity completion are decimal fractions; intervals are daily USD. The median analytical decision-depth saturation threshold is 1.24×, the 95th percentile 4.70× and maximum 10.56× across the 120 accepted signals. The apparent pooled 2× improvement is not a monotone scalable edge. The matched-trade decomposition in `ioc_decomposition.csv` separates size/fee changes, persistent exit-path differences and lost/new trade membership. Analytic decision saturation thresholds explain where the displayed cap replaces the risk target; arrival depth can reject the resulting full order.

Holding trades fixed and changing only capital produces the allocation-only benchmark: at $25m, the original $256.30 is roughly 0.0010% of allocated capital. Multiplying the original P&L by 1,000 is arithmetic, not an executable result.

![Deployment and completion](../../results/institutional/figures/02_deployment_completion.png)

*Figure 2. Allocated capital, mean entry notional and completed target quantity describe different parts of the capacity problem.*

## 5. Parent execution and the liquidity-information boundary

We test causal TWAP, 1% venue-POV and a front-loaded schedule. TWAP releases cumulative target in proportion to elapsed entry-window time. POV releases no more than 0.01 times the volume observed since the parent signal, excluding future realized volume. The front-loaded schedule releases fraction 1 - sinh(2(1-u))/sinh(2), with u elapsed fraction of the window. It is inspired by the inventory-risk/temporary-impact tradeoff in [Almgren and Chriss](https://www.risk.net/ja/node/2161150), but the dimensionless curvature 2 is an illustrative fixed schedule, not an empirically calibrated optimum. There is no fitted future volume profile or forecast alpha model.

All children use 500ms arrival, crossed venue bid/ask, 1bp adverse slippage, freshness limits and per-price liquidity depletion. The simulator remembers consumed credit by side and price, including price revisits. Unchanged displayed quotes do not refill capacity. An observed positive size increase replenishes only the specified fraction; decreases do not replenish. This conservative endpoint rule misses intrasecond refill, while counterfactual consumption still cannot model how other participants would react to our orders.

The initial parent cases release a causal remainder and permit partial fills against the arrival book. Importantly, arrival size can exceed decision size: that is a different execution assumption from the original full-order IOC. The diagnostic audit quantifies this distinction rather than concealing it. The more conservative decision-bounded references also cap usable arrival depth by the smaller two-sided book known at each child decision, so no fill can exceed that known quantity. This remains an idealized partial router, not a queue or matching-engine reconstruction.

Entry is permanently canceled on any stop, target, timeout or session liquidation. The first actual fill sets the reference midpoint and holding clock; thresholds remain 80/160bp and 1,800 seconds. Entry windows of 180/300 seconds are explicit new execution policies. Both entry and exit can be partial, and exits retry until flat. The shared cash ledger tracks signed inventory, commissions and FIFO short borrowing at the original 10% annual assumption. No unresolved position is marked as a realized profit; such a scenario is invalid for reported net performance.

Two fee conventions are deliberately separate. The benchmark charges max($0.008 per share,$0.35 per child order). Parent-minimum aggregation charges the per-share rate but applies the minimum once per parent leg, an unverified negotiated-contract scenario. The matched POV pair isolates this fee effect. The original study's costs are not retroactively changed.

## 6. Parent results, adaptive diagnostics and economic mechanism

{md(selected)}

![Parent capacity](../../results/institutional/figures/03_parent_capacity.png)

*Figure 3. No-additional-impact cash-flow scenarios using the same original signal; they are not the frozen IOC scaled up.*

The initial 300-second parent-minimum case earns $217,165 and reaches $1.56m mean entry notional at 1,000×, but completes only 61% of risk-target shares. The 180-second child-fee POV case reaches about $553k and 22% completion. Allowing more time and non-POV liquidity access raises completion, while changing which price path the parent accumulates. The improvement is not simply minimum-fee amortization.

Subsequent diagnostics were motivated by these differences: 300-second POV isolates the time window; front-loaded child fees isolate the hypothetical parent contract; an accessible-depth haircut to 40% of recorded depth gives effective 10% rather than 25% participation; doubled fees/slippage stress that case. Finally, known-decision-depth bounds address the information-set distinction. All adaptive cases and unsuccessful outcomes remain in the registry. There is no post-hoc optimization of the signal, stop, target or confirmation.

The stricter front-loaded result is **${strict.net_pnl:,.0f}** on **{int(strict.trades)}** completed parents, mean entry notional **${strict.mean_entry_notional:,.0f}**, quantity completion **{strict.quantity_completion * 100:.1f}%**. The reduced-access doubled-cost front case earns **${double.net_pnl:,.0f}** before additional impact, with **${double.mean_entry_notional:,.0f}** mean entry notional. Positive figures remain model-conditional and small relative to the nominal $25m reservation.

![Execution participation](../../results/institutional/figures/07_execution_participation.png)

*Figure 4. Historical venue volume is not consolidated market volume; exit urgency can imply substantially higher participation than the entry POV cap.*

![Representative simulated execution](../../results/institutional/figures/09_representative_trajectory.png)

*Figure 5. The earliest completed conservative front-loaded parent is selected chronologically, not for profitability. Inventory changes are simulated, not actual investor executions.*

## 7. Impact, costs and implementation shortfall

For each parent leg, use average adverse impact I(Q)=Y sigma (Q/V)^p, with p=1/2 or 1. Y is a scenario coefficient in [0,0.25,0.5,1], not an estimate from these data. The cumulative dollar-cost functional is m Y sigma Q^(1+p)/V^p. Each child pays the incremental change in that functional at its current midpoint. At a constant price, fragments telescope to the same parent cost; slicing cannot erase concave impact. Entry and liquidation are charged separately. The convention describes average execution cost, not an assertion that peak impact equals average impact.

Only prior-session 20-day mean venue volume and realized volatility enter these scenarios, with a five-observation minimum. The first five dates remain in no-added-impact analysis but cannot support a lagged-volume forecast. All added-impact comparisons, including their zero-impact reference, therefore use the **same 158 sessions**. Mixing 163-date zero-impact P&L with a 158-date stressed figure would conflate dates and costs.

Impact theory motivates concavity but does not identify a universal coefficient or guarantee the square-root form at these durations and participation rates. [Jaisson](https://arxiv.org/abs/1402.1288) derives concave impact under order-flow assumptions; [Farmer et al.](https://arxiv.org/abs/1102.5457) and [Mastromatteo et al.](https://arxiv.org/abs/1311.6262) discuss efficiency and liquidity mechanisms. Here there are no observed investor metaorders, so linear versus square-root curves are sensitivity models, not empirical model selection. The overlays alter cash costs, not the historical book, stop path or other traders' behavior; they do not identify permanent impact or resilience. Stressed intraday drawdown is left unavailable rather than reusing an unstressed mark path as if it were impact-aware.

![Impact scenarios](../../results/institutional/figures/04_impact_scenarios.png)

*Figure 6. Same-date scenario costs, not alternative forecasts. Coefficients above this grid or endogenous liquidity withdrawal remain possible.*

![Cost attribution](../../results/institutional/figures/05_cost_attribution.png)

*Figure 7. Spread, slippage, commissions, borrow and impact reconcile to net. Quoted execution gross already subtracts spread/slippage; impact-adjusted gross subtracts additional impact. Costs must not be deducted twice.*

The fixed-clock shortfall benchmark values desired risk shares at the signal midpoint and a midpoint 1,800 seconds later. Opportunity cost is unfilled shares times that signed midpoint move; delay/path shortfall is the corresponding filled-share benchmark less actual midpoint-reference gross. Total shortfall equals these components plus modeled execution costs. This identity reconciles exactly, but the benchmark is **not a foregone executable strategy**: it deliberately omits the original stop/target path and can assign negative opportunity cost when non-execution avoided a loss.

A secondary fee repricing uses the publicly displayed [IBKR tier-one US stock commission](https://portal.interactivebrokers.com/en/pricing/commissions-stocks.php), $0.0035/share with $0.35 minimum, plus separately labeled zero/$0.003 venue-fee illustrations. Public commission is not an all-in institutional quote, and rebates, routing, regulatory charges, monthly tiers and actual account terms are unverified. The parent-minimum experiment is not represented as that public schedule.

## 8. Chronological stability, uncertainty and capital allocation

April–July is historical development, August–September reused diagnostic validation, and October–November later reused history. All results are saved jointly, separately by April–September/October–November, monthly, by direction, and by lagged liquidity/volatility regimes. Regime thresholds are training-period medians and are held fixed for later dates; no future realized volume is used in schedule decisions. This is causal construction, not proof of an untouched evaluation sample.

{md(chronological)}

For the conservative reference, excluding the five largest winning parents leaves **${concentration.net_excluding_best_five:,.0f}** net; those parents account for **{concentration.top_five_share_of_winning_pnl * 100:.1f}%** of all winning-parent P&L. This is a deletion sensitivity only; no actual reported return excludes those outcomes. `concentration.csv` retains the same diagnostic for every operating case.

![Period comparison](../../results/institutional/figures/06_period_comparison.png)

*Figure 8. Reused periods have different lengths; aggregate dollars alone do not establish stable expected returns.*

A five-session moving-block bootstrap with 2,000 replications and deterministic seed retains idle sessions. Confidence intervals describe mean daily net conditional on a selected rule, policy and cost model. **The positive modeled maxima do not have a positive pooled lower confidence bound.** There are {len(registry)} recorded execution/scenario configurations, including common-sample cost overlays; these are not {len(registry)} independent alpha hypotheses. The earlier search history adds further selection uncertainty. No lowest-p-value or highest-Sharpe configuration is promoted as confirmatory evidence.

![Statistical uncertainty](../../results/institutional/figures/08_uncertainty.png)

*Figure 9. Conditional intervals span zero even when dollar point estimates appear substantial. More allocated capital cannot create more independent observations.*

Operational capacity, positive point-estimate capacity, dollar-optimal allocation, Sharpe-optimal allocation and statistically justified allocation answer different questions. The `capital_frontier.csv` table reports the largest tested scale with at least 90% quantity completion, the largest tested positive point estimate and the observed grid maxima. The 90% convention is a research diagnostic, not an optimized threshold. A profitable point at 1,000× is not an estimate of the maximum profitable scale beyond the tested domain.

Capital allocation need not scale proportionally with trade risk. Full-funding requirements, margin, overnight funding and locate availability are not inferred from mean notional. We report observed peak/mean/time-weighted deployment and return divided by mean entry notional, but the latter is a repeated-trade dollar-efficiency ratio, **not a NAV return or a verified funding requirement**. Freed intraday capital may support other strategies; no such portfolio is fabricated here.

![Capital hurdle](../../results/institutional/figures/10_capital_hurdle.png)

*Figure 10. A hypothetical 3% annual hurdle on $25m reserved for 163 sessions is about $485k. This comparison is separate from the execution-cost ledger and is not a current risk-free-rate claim.*

The most favorable no-added-impact point on this tested grid is {LABELS.get(bestpoint.method, bestpoint.method)} at {bestpoint.scale:g}×, **${bestpoint.net_pnl:,.0f}**. Its status is a model maximum on reused history, not a recommended allocation. Until independently new evidence and execution calibration exist, the supported **production allocation is zero**; this does not assert that all possible future institutional execution is unprofitable. It distinguishes insufficient evidence from a mathematically impossible market size.

### Chronological allocation diagnostic

A separate adaptive diagnostic freezes a conservative front schedule and Y=.5, then reconsiders capital only at month starts. It requires 60 strictly prior sessions, computes simultaneous one-sided 95% lower mean bounds across scales 100/500/1,000 using joint five-session blocks, and allocates the smallest scale exceeding a hypothetical 3% annual capital hurdle. This corrects scale selection within that gate, not the entire research program. **No month passes the gate; it allocates zero sessions and earns zero trading P&L.** Cash is a policy decision, not an imputed zero stock return. The monthly lower bounds and choices are saved in `allocation_decisions.csv`; this result is an exploratory uncertainty diagnostic, not proof that any universal threshold is optimal.

## 9. Limitations and further evidence

The one-level venue feed cannot reveal deeper liquidity, hidden orders, consolidated routing, our queue position or causal price response to our own order. Positive observed depth differences are not guaranteed accessible replenishment. One-second projection misses intrasecond supply and races; the original per-event arrival reference does not solve that counterfactual. Accessible-depth haircuts and known-book bounds expose sensitivity, but no combination validates a real router. Short borrow remains a modeled 10% rate without locates or stock-loan capacity evidence.

Entry cancellation, partial exits, FIFO borrow and child/parent fees are explicit. All tested scenarios finish flat; an unresolved scenario would invalidate its net results, not be dropped. Intraday marked risk uses sampled quotes and, for parents, does not accrue uncharged borrow between exit fills; it is an observable mark diagnostic, not a complete stressed liquidation risk measure. Spread and adverse slippage are retained even when a separate impact overlay is applied; the overlay is defined as additional adverse cost, not a claim that the original slippage is impact-free in reality.

The next useful evidence is a small NVDA MBO/MBP-10 pilot to validate the replenishment/deeper-depth assumptions, consolidated quotes/trades for routing/participation, broker parent-child execution/TCA for impact and locate costs, and genuinely future sessions after a new freeze. The prioritized exact pilot and data questions are in `ADDITIONAL_DATA.md`. Nothing was purchased or requested through a paid API.

## 10. Conclusions

The frozen IOC cannot produce a 1,000× executed strategy merely by multiplying account parameters. It reaches a small displayed-liquidity ceiling, changes its admitted trade sample and leaves nearly all nominal capital unused. Parent execution can produce economically larger inventory and positive modeled dollar P&L; the outcome depends on available replenishment, execution timing, decision/arrival information and costs. Conservative visible-depth references and impact overlays improve the credibility of the comparison but cannot establish actual institutional capacity from MBP-1 alone.

The original alpha remains selected on short, repeatedly examined history. Conditional uncertainty spans zero, and reserving $25m is economically different from deploying a fraction of it for minutes. The useful result is a reproducible capacity framework and a set of testable execution mechanisms, not a proof that 1,000× profits are attainable.

## References and reproducibility

Primary sources are linked where used: Databento MBP-1 specification; Almgren and Chriss, *Optimal Execution of Portfolio Transactions*; Jaisson, *Market Impact as Anticipation of Order Flow Imbalance*; Farmer et al., *How Efficiency Shapes Market Impact*; Mastromatteo et al., *Agent-Based Models for Latent Liquidity and Concave Price Impact*; and the IBKR public commission schedule. Original strategy-selection and negative-result references remain in the preserved original reports.

Run `python scripts/run_institutional_capacity.py --workers 2` from the repository after installing `requirements-final.txt` and the editable package. No API key is needed for supplied files. Checkpoints refuse source/configuration mismatches. Expensive raw preparation remains outside notebooks; the three new notebooks read saved aggregate artifacts and figures. Licensed raw events, per-order fills and projected quote caches remain Git-ignored. The original pipeline remains independently executable. See `REPRODUCIBILITY.md`, `RESEARCH_LOG.md` and `results/institutional/validation.json` for commands, decisions, commits and checks.
"""
    risk_equation = r"$$Q_s=\left\lfloor\min\left(75s,\frac{10000s}{m_t},\frac{25s}{m_t\max(0.008,\widehat\sigma_t\sqrt{30})}\right)\right\rfloor.$$"
    impact_equation = r"$$\Delta C_i=\frac{m_iY\widehat\sigma}{\widehat V^p}\left[(Q_{i-1}+q_i)^{1+p}-Q_{i-1}^{1+p}\right],\quad p\in\{1/2,1\}.$$"
    text = text.replace(
        "For scale s, signal midpoint m", risk_equation + "\n\nFor scale s, signal midpoint m"
    )
    text = text.replace(
        "Only prior-session 20-day mean", impact_equation + "\n\nOnly prior-session 20-day mean"
    )
    (out / "RESEARCH_PAPER.md").write_text(text)
    executive = f"""# Executive summary: institutional capacity of the NVDA opening-range strategy

The professor's 1,000× proposal is not achievable by changing the original account parameters alone. The independently reproduced small-account baseline is **$256.30 net on 93 trades across 163 sessions**, with $120.56 modeled costs. The unchanged IOC at 1,000× earns **${large.net_pnl:.2f}**, executes **${large.mean_entry_notional:,.0f}** mean entry notional and completes only **{large.quantity_completion * 100:.3f}%** of its risk target. Displayed depth binds long before allocated capital.

Alternative parent execution is materially different. The conservative front-loaded case, constrained by both decision-visible and arrival-visible depth, executes **${strict.mean_entry_notional:,.0f}** mean entry notional at the 1,000× nominal allocation and earns **${strict.net_pnl:,.0f}** on the full 163-session no-added-impact sample. A Y=.5 square-root cash overlay leaves **${stress.net_pnl:,.0f} on the common 158-session sample**. Those are conditional simulated outcomes, not observed fills or evidence that the original IOC scales. Its conditional mean-daily 95% interval **[${stress.mean_daily_ci_low:,.0f}, ${stress.mean_daily_ci_high:,.0f}]** spans zero.

The research contribution is the separation of risk demand, actual deployment, liquidity completion, execution timing, costs and statistical evidence. Positive modeled dollar profits do not resolve counterfactual replenishment, impact calibration or capital reservation. A hypothetical 3% annual hurdle on $25m for this sample is about $485k, separate from execution costs. Lower reserved capital could change economic efficiency but requires a genuine funding/margin and risk model.

**Recommendation:** no production capital allocation is supported yet. Validate the mechanism with a small NVDA depth/MBO pilot, broker execution and locate data, and genuinely new forward sessions after freezing the extension. The existing-data pipeline is complete and reproducible without additional purchases. All history is reused; the original strategy and published results remain preserved.

For a professor discussion: explain why the small strategy's 25% depth cap makes execution saturate, why a parent order changes both the trade sample and inventory path, why a square-root model is a scenario rather than a calibrated fact here, and why a $25m budget is not a $25m deployed position. The point estimate is conditional; the evidence threshold for allocating institutional capital is higher.
"""
    (out / "EXECUTIVE_SUMMARY.md").write_text(executive)
    (out / "PROFESSOR_DISCUSSION.md").write_text(executive)
    marker = "<!-- INSTITUTIONAL_CAPACITY_EXTENSION -->"
    readme = Path("README.md")
    old = readme.read_text().split(marker)[0].rstrip()
    readme.write_text(
        old
        + "\n\n"
        + marker
        + f"""\n\n## Institutional-capacity extension\n\nDevelopment is isolated on `research/institutional-capacity`; no merge or remote push is performed. Original source, configurations, notebooks and published results remain reproducible. The 163-session baseline reproduces $256.30 net on 93 trades. The frozen IOC saturates at roughly $3,151 mean entry notional and earns $80.71 at 1,000× nominal capital. Parent execution produces larger but model-dependent inventory and profits; the more conservative decision/arrival-bounded front-loaded case earns ${strict.net_pnl:,.0f} before additional impact, and ${stress.net_pnl:,.0f} under Y=.5 on the **common 158-date subset**. No independent positive expectancy or production allocation is established.\n\n[Research paper](reports/institutional/RESEARCH_PAPER.md) · [Executive summary](reports/institutional/EXECUTIVE_SUMMARY.md) · [Research log](reports/institutional/RESEARCH_LOG.md) · [Additional-data recommendations](reports/institutional/ADDITIONAL_DATA.md) · [Reproducibility](reports/institutional/REPRODUCIBILITY.md)\n\n![Frozen IOC scaling](results/institutional/figures/01_frozen_ioc_capacity.png)\n\n```sh\npython scripts/run_institutional_capacity.py --workers 2\n```\n\nThe command uses local licensed caches, bounded workers and versioned checkpoints; it makes no paid API requests. New notebooks are under `notebooks/institutional/`; public aggregate tables, the full experiment registry and figures are under `results/institutional/`. Detailed order/quote data remain private and Git-ignored. Both historical periods are reused, and reported curve maxima are exploratory.\n"""
    )


def main():
    metrics = pd.read_csv(ROOT / "tables/capacity_no_additional_impact.csv")
    impact = pd.read_csv(ROOT / "tables/impact_sensitivity.csv")
    figures(metrics, impact)
    paper(metrics, impact)
    notebooks()
    print(
        "Institutional figures, research paper, executive summary, README and three notebooks generated."
    )


if __name__ == "__main__":
    main()
