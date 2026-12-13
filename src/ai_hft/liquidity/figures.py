"""Publication figures from aggregate tables only."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ai_hft.liquidity.analysis import TABLE
from ai_hft.liquidity.tape import OUT

NAVY = "#234968"
TEAL = "#007e78"
OCHRE = "#b35c17"
GREY = "#68747c"
LABELS = {
    "grid_two_side": "One second, both sides",
    "grid_sampled": "One second, sampled depth",
    "grid_event_depth": "One second, event depth",
    "grid_500ms": "Half second, event depth",
    "event_front": "Five-minute front load",
    "event_10min": "Ten-minute front load",
    "event_persistent": "Persistent debit",
    "event_pov1": "One percent of prints",
    "event_twap": "Five-minute TWAP",
    "entry_batch44": "44-share minimum request",
    "exit_pov10": "Paced liquidation",
}


def create_figures():
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.axisbelow": True,
            "savefig.facecolor": "white",
        }
    )
    folder = OUT / "figures"
    folder.mkdir(parents=True, exist_ok=True)

    def read(name):
        return pd.read_csv(TABLE / f"{name}.csv")

    def canvas():
        return plt.subplots(1, 2, figsize=(11, 4.7), layout="constrained")

    def save(fig, name):
        fig.savefig(folder / f"{name}.png", dpi=205, bbox_inches="tight")
        plt.close(fig)

    d = read("execution_comparison").set_index("name")
    p = read("intraday_profile")
    v = read("order_vs_window_volume").query("phase=='entry' and target_usd==2000000")
    fig, (a, b) = canvas()
    a.bar(p.minute + 7.5, p.median_shares / 1e6, width=13, color=NAVY)
    a.set(
        title="Nasdaq volume through the session",
        xlabel="Minutes after 09:30 New York time",
        ylabel="Median shares per 15 minutes (millions)",
    )
    b.plot(v.seconds, v.median_pct, "o-", color=TEAL, label="Median signal")
    b.fill_between(
        v.seconds, v.p10_pct, v.p90_pct, color=TEAL, alpha=0.16, label="10th–90th percentiles"
    )
    b.axhline(5, color=GREY, ls="--", label="5% of printed volume")
    b.set(
        xscale="log",
        yscale="log",
        title="$2 million relative to window volume",
        xlabel="Seconds after confirmation (log scale)",
        ylabel="Required shares / Nasdaq prints (%)",
    )
    b.legend(frameon=False)
    save(fig, "01_observed_volume")

    fig, (a, b) = canvas()
    p = read("cumulative_fills")
    for name, col in [
        ("grid_sampled", GREY),
        ("grid_event_depth", OCHRE),
        ("event_front", TEAL),
        ("event_10min", NAVY),
    ]:
        g = p[(p.name == name) & (p.seconds <= 600)]
        a.plot(g.seconds, g.mean_signal_ref_dollars / 1e6, ".-", color=col, label=LABELS[name])
    a.set(
        title="Cumulative simulated entry",
        xlabel="Seconds after signal",
        ylabel="Mean position at signal midpoint ($m)",
    )
    a.legend(frameon=False, fontsize=8)
    names = ["grid_sampled", "grid_event_depth", "grid_500ms", "event_front", "event_10min"]
    b.barh(range(len(names)), d.loc[names].entry_mean / 1e6, color=[GREY, NAVY, NAVY, TEAL, TEAL])
    b.axvline(2, ls="--", color=GREY)
    b.set(
        yticks=range(len(names)),
        yticklabels=[LABELS[n] for n in names],
        xlabel="Mean execution notional ($m)",
        title="$2 million requested before risk limits",
    )
    b.invert_yaxis()
    save(fig, "02_sampled_and_event_capacity")

    fig, (a, b) = canvas()
    names = ["target_100k", "target_500k", "target_1000k", "event_front", "target_5000k"]
    x = np.array([0.1, 0.5, 1, 2, 5])
    a.plot(x, x, color=GREY, ls=":", label="Full request")
    a.plot(x, d.loc[names].target_mean / 1e6, "s--", color=OCHRE, label="Risk-capped target")
    a.plot(x, d.loc[names].entry_mean / 1e6, "o-", color=TEAL, label="Simulated entry")
    a.set(
        title="Deployment at a fixed $25,000 risk budget",
        xlabel="Requested parent notional ($m)",
        ylabel="Mean dollars per signal ($m)",
    )
    a.legend(frameon=False, fontsize=8)
    i = read("impact_break_even").query("model=='daily_sqrt'")
    for y, col in [(0, NAVY), (0.5, TEAL), (1, OCHRE)]:
        b.plot(
            x,
            i[i.coef == y].set_index("name").loc[names].net / 1000,
            "o-",
            color=col,
            label=f"Y = {y:g}",
        )
    b.axhline(0, color=GREY, lw=0.8)
    b.set(
        title="Net after square-root impact scenarios",
        xlabel="Requested parent notional ($m)",
        ylabel="Net P&L, common 158 sessions ($000)",
    )
    b.legend(frameon=False)
    save(fig, "03_capacity_and_impact")

    fig, (a, b) = canvas()
    names = ["event_front", "event_10min", "event_pov1", "entry_batch44", "exit_pov10"]
    xs = np.arange(len(names))
    c = d.loc[names]
    bottom = np.zeros(len(names))
    for field, col, label in [
        ("spread", NAVY, "Spread"),
        ("slippage", TEAL, "Slippage"),
        ("fees", OCHRE, "Commission"),
        ("borrow", GREY, "Borrow"),
    ]:
        value = c[field].to_numpy() / 1000
        a.bar(xs, value, bottom=bottom, color=col, label=label)
        bottom += value
    short = ["Front 5m", "Front 10m", "POV 1%", "Batch 44", "Exit 10%"]
    a.set(
        xticks=xs,
        xticklabels=short,
        title="Cost before additional impact",
        ylabel="Total modeled cost ($000)",
    )
    a.tick_params(axis="x", rotation=22)
    a.legend(frameon=False, fontsize=8, ncol=2)
    b.bar(xs - 0.17, c.entry_part_median_pct, width=0.34, color=NAVY, label="Entry median")
    b.bar(xs + 0.17, c.exit_part_median_pct, width=0.34, color=TEAL, label="Exit median")
    b.scatter(
        xs + 0.17, c.exit_part_p90_pct, marker="_", s=100, color=OCHRE, label="Exit 90th percentile"
    )
    b.set(
        xticks=xs,
        xticklabels=short,
        title="Liquidity required to get flat",
        ylabel="Executed shares / actual Nasdaq volume (%)",
    )
    b.tick_params(axis="x", rotation=22)
    b.legend(frameon=False, fontsize=8)
    save(fig, "04_costs_and_participation")

    fig, (a, b) = canvas()
    s = read("fixed_exit_decay")
    a.plot(s.delay / 60, s["mean"], "o-", color=NAVY, label="Remaining gross midpoint move")
    a.plot(
        s.delay / 60,
        s.after_reference_cost_bps,
        "o--",
        color=OCHRE,
        label="Less reference modeled cost",
    )
    a.axhline(0, color=GREY, lw=0.8)
    a.set(
        title="Delayed entry at a fixed 30-minute exit",
        xlabel="Entry delay (minutes)",
        ylabel="Mean signed move (bp of signal price)",
    )
    a.legend(frameon=False, fontsize=8)
    s = read("subgroups").query("name=='event_front' and dimension=='month'")
    b.bar(s.group.str[-2:], s.net / 1000, color=np.where(s.net >= 0, TEAL, OCHRE))
    b.set(
        title="Five-minute reference by month",
        xlabel="2026 calendar month",
        ylabel="Simulated net P&L ($000)",
    )
    b.axhline(0, color=GREY, lw=0.8)
    save(fig, "05_delay_and_concentration")

    fig, (a, b) = canvas()
    names = [
        "grid_sampled",
        "grid_event_depth",
        "event_persistent",
        "event_front",
        "event_10min",
        "event_twap",
    ]
    g = d.loc[names]
    mu = g.net / g.sessions / 1000
    a.errorbar(
        mu,
        range(len(g)),
        xerr=[mu - g.hurdle_daily_ci_low / 1000, g.hurdle_daily_ci_high / 1000 - mu],
        fmt="o",
        color=NAVY,
        capsize=3,
    )
    a.axvline(0, color=GREY, ls="--")
    a.set(
        yticks=range(len(g)),
        yticklabels=[LABELS[n] for n in names],
        title="Five-session block bootstrap",
        xlabel="Mean net per session, pointwise 95% interval ($000)",
    )
    a.invert_yaxis()
    g = read("impact_break_even").query("name=='event_front' and model=='window_participation'")
    b.plot(g.coef, g.net / 1000, "o-", color=TEAL)
    b.axhline(0, color=GREY, ls="--")
    b.set(
        title="Sensitivity to participation cost",
        xlabel="Cost coefficient at 100% participation (bp/side)",
        ylabel="Net P&L, all 163 sessions ($000)",
    )
    save(fig, "06_uncertainty_and_break_even")
