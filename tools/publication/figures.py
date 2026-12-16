"""Render the four publication figures from disclosure-reviewed aggregates only."""

import argparse
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parents[2] / "results"
NAVY, TEAL, RED = "#183653", "#007968", "#b34128"
GREY, LIGHT, GRID = "#455e71", "#9db5c7", "#dce5e9"


def data(name):
    return pd.read_csv(ROOT / "evidence" / f"{name}.csv")


def style(ax, grid="y"):
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=7)
    ax.grid(axis=grid, lw=0.65, color=GRID)
    ax.set_axisbelow(True)


def page(title, sub, height=4.45):
    fig = plt.figure(figsize=(9.3, height), facecolor="white")
    fig.text(0.018, 1 - 0.31 / height, title, size=15.2, weight="bold", color=NAVY)
    fig.text(0.019, 1 - 0.56 / height, sub, size=10.4, color=GREY)
    return fig


def capacity():
    frame = (
        data("capacity")
        .set_index("method")
        .loc[
            [
                "small_ioc",
                "frozen_ioc",
                "front300_childfees_decisionbound",
                "consumed_side",
                "event_front",
                "event_10min",
            ]
        ]
    )
    fig = page(
        "Execution changed how much of the order could trade",
        "NVDA   /   1 Apr – 20 Nov 2026    ·    163 sessions    ·    Net of base costs, before additional impact",
    )
    names = [
        "Original IOC",
        "Scaled IOC",
        "Both sides, 1 s",
        "Trading side, 1 s",
        "Event, 5 min",
        "Event, 10 min",
    ]
    y = np.arange(len(names))[::-1]
    for i, (col, heading, x, limit, ticks) in enumerate(
        [
            ("mean_entry_usd", "Mean entry per trade  ·  USD", 0.203, 2_690_000, [0, 1e6, 2e6]),
            ("base_net_usd", "Total net P&L  ·  USD", 0.634, 252000, [0, 1e5, 2e5]),
        ]
    ):
        ax = fig.add_axes((x, 0.115, 0.345, 0.61))
        style(ax, "x")
        ax.set_title(heading, color=NAVY, size=11, weight="bold", loc="left", pad=9)
        colors = [GREY, GREY, LIGHT, LIGHT, TEAL, NAVY]
        ax.set(ylim=(-0.5, 5.5), xlim=(0, limit))
        ax.set_yticks(y, names if i == 0 else [""] * len(y))
        ax.set_xticks(ticks, ["0", "1m", "2m"] if i == 0 else ["0", "100k", "200k"])
        for value, hue, level in zip(frame[col], colors, y, strict=True):
            ax.barh(level, value, height=0.52, color=hue)
            ax.text(value + limit * 0.02, level, f"{value:,.0f}", size=10, color=NAVY, va="center")
    return fig


def selection():
    frame = pd.read_csv(ROOT / "alpha/tables/concentration.csv")
    frame = (
        frame[frame.period == "late"].set_index("strategy").loc[["orb", "ridge_gross", "ridge_net"]]
    )
    assert frame.best_month.eq("2026-11").all()
    fig = page(
        "The gross ridge result depended on a few large gains",
        "NVDA   /   3 Aug – 20 Nov 2026    ·    79 sessions    ·    Square-root impact, Y = 0.5, one-second volatility",
    )
    ax = fig.add_axes((0.114, 0.165, 0.863, 0.55))
    style(ax)
    ax.set(ylim=(-61, 154))
    ax.set_ylabel("Net P&L  (USD thousands)", labelpad=6)
    x = np.arange(3)
    ax.set_xticks(x, ["All sessions", "Excluding November", "Excluding five best days"])
    ax.axhline(0, color=GREY, lw=0.95)
    for k, (name, col) in enumerate(
        [("Five-minute ORB", NAVY), ("Gross ridge", TEAL), ("Net ridge", RED)]
    ):
        scores = frame.iloc[k][["y05", "drop_best_month", "drop_top5"]].to_numpy(float) / 1e3
        bars = ax.bar(x + 0.237 * (k - 1), scores, 0.211, label=name, color=col)
        ax.bar_label(
            bars, fmt=lambda v: f"{v:,.1f}".replace("-", "−"), color=NAVY, padding=3, size=9.7
        )
    ax.legend(ncols=3, frameon=False, loc="lower left", bbox_to_anchor=(-0.02, 1.012))
    fig.text(
        0.018,
        0.022,
        "Each policy loses its own five best days in the last group. These exclusions are retrospective diagnostics.",
        size=9.35,
        color=GREY,
    )
    return fig


def reversal():
    df = data("markouts")
    fig = page(
        "Eight of eleven forward markouts were negative at five minutes",
        "NVDA   /   1 Apr – 20 Nov vs 23 Nov – 11 Dec 2026    ·    Signed midpoint changes after confirmation",
        4.65,
    )
    ax = fig.add_axes((0.106, 0.17, 0.868, 0.56))
    style(ax)
    ax.axhline(0, color=GREY, lw=0.9)
    x = np.arange(6)
    for period, offset, col, fmt, label in [
        ("training", -0.17, NAVY, "o", "Earlier mean (120 signals)"),
        ("forward", 0.075, RED, "s", "Forward mean (11 signals)"),
    ]:
        d = df[df.period == period].sort_values("horizon_minutes")
        mean = d.mean_signed_markout_bp
        ax.errorbar(
            x + offset,
            mean,
            yerr=[mean - d.mean_ci_low, d.mean_ci_high - mean],
            color=col,
            lw=1.45,
            fmt=fmt,
            capsize=4,
            markersize=5.6,
            label=label,
        )
        if period == "forward":
            ax.plot(
                x + 0.245,
                d.median_signed_markout_bp,
                marker="D",
                markersize=5.4,
                color=TEAL,
                linestyle="none",
                label="Forward median",
            )
    ax.legend(
        ncols=3,
        frameon=False,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.006),
        handletextpad=0.25,
        columnspacing=1.35,
    )
    ax.set(ylim=(-65, 103), xlim=(-0.54, 5.54))
    ax.set_ylabel("Signed markout  (bp)", labelpad=5)
    ax.set_xticks(x, [f"{t} min" for t in sorted(df.horizon_minutes.unique())])
    fig.text(
        0.018,
        0.021,
        "Whiskers show pointwise 95% block intervals. Positive values indicate continuation. These are price changes before fills or costs.",
        size=9.15,
        color=GREY,
    )
    return fig


def timing():
    ids = [
        "orb_5min_fixed_deadline",
        "delay_5m_fixed_deadline",
        "delay_5m_matched_hold",
        "lsmc_entry_fixed_deadline",
        "exit_only_fixed_deadline",
        "lsmc_combined_fixed_deadline",
    ]
    df = data("timing_inference").set_index("strategy").loc[ids]
    fig = page(
        "The timing advantage is uncertain after joint inference",
        "NVDA   /   3 Aug – 11 Dec 2026    ·    Paired daily base net P&L relative to original ORB    ·    93 sessions",
        4.77,
    )
    ax = fig.add_axes((0.27, 0.177, 0.692, 0.56))
    style(ax, "x")
    ax.axvline(0, color=RED, ls=(0, (3, 2)), lw=1.25)
    y = np.arange(len(df))[::-1]
    for kind, col, lw in [("simultaneous", LIGHT, 2.8), ("pointwise", TEAL, 5.4)]:
        ax.hlines(y, df[kind + "_ci_low"], df[kind + "_ci_high"], color=col, lw=lw)
    ax.scatter(
        df.mean_paired_difference_usd, y, color=NAVY, s=55, edgecolor="white", lw=1.1, zorder=4
    )
    ax.set_yticks(
        y,
        [
            "Immediate control",
            "5 min wait · deadline",
            "5 min wait · full hold",
            "LSMC entry",
            "Learned exit only",
            "Learned entry + exit",
        ],
    )
    ax.set(ylim=(-0.58, 5.58), xlim=(-4480, 3600))
    ax.set_xticks(
        np.arange(-4000, 4000, 1000), [f"{v:,}".replace("-", "−") for v in range(-4000, 4000, 1000)]
    )
    ax.set_xlabel("Mean difference  (USD per session)", labelpad=6)
    handles = [
        Line2D([], [], linestyle="none", marker="o", color=NAVY, label="Estimate"),
        Line2D([], [], color=TEAL, lw=5, label="Pointwise 95%"),
        Line2D([], [], color=LIGHT, lw=3, label="Simultaneous 95%"),
    ]
    ax.legend(
        handles=handles, ncols=3, frameon=False, loc="lower right", bbox_to_anchor=(1.012, 1.01)
    )
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "publication")
    folder = parser.parse_args().out
    folder.mkdir(exist_ok=True, parents=True)
    with mpl.rc_context(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10.3,
            "axes.labelcolor": NAVY,
            "text.color": NAVY,
            "xtick.color": GREY,
            "ytick.color": GREY,
            "text.parse_math": False,
        }
    ):
        for render in [capacity, selection, reversal, timing]:
            fig = render()
            # Check all visible text for cut-off axes labels at export size.
            fig.canvas.draw()
            for label in fig.findobj(mpl.text.Text):
                if label.get_visible() and label.get_text().strip():
                    bb = label.get_window_extent()
                    if (
                        bb.xmin < -1
                        or bb.xmax > fig.bbox.width + 1
                        or bb.ymin < -1
                        or bb.ymax > fig.bbox.height + 1
                    ):
                        raise ValueError(f"Text exceeds canvas: {label.get_text()}")
            fig.savefig(
                folder / f"{render.__name__}.png",
                dpi=240,
                metadata={"Software": "NVDA intraday research"},
            )
            plt.close(fig)


if __name__ == "__main__":
    main()
