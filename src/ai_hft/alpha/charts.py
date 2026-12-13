"""Aggregate-only statistical graphics for the historical signal study."""

from io import BytesIO

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MultipleLocator

from ai_hft.liquidity.tape import file_signature

INK = "#142D42"
GRAY = "#516777"
PALE = "#DDE6EB"
BLUE = "#205E9B"
GREEN = "#00826F"
RED = "#B24635"
OCHRE = "#B07911"
ALL = "1 Apr – 20 Nov 2026"
LATE = "3 Aug – 20 Nov 2026"
NAMES = {
    "orb": "Five-minute ORB",
    "ten_minute": "Ten-minute ORB",
    "ridge_net": "Net ridge",
    "ridge_gross": "Gross ridge",
    "no_flow": "Ridge without flow",
    "tree_net": "Shallow tree",
    "cost_mean": "Mean forecast",
    "book_confirm": "Book confirmation",
    "pm_sync": "Afternoon trend",
    "pm_absorb": "Afternoon reversal",
    "exclusive": "Exclusive portfolio",
    "failure": "Failed breakout",
    "risk_budget": "Volatility sizing",
    "queue_against": "Opposing queue*",
    "less_pressure": "Lower pressure*",
    "clock_trend": "Clock trend*",
    "clock_against": "Clock and queue*",
}
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 10.5,
    "text.color": INK,
    "axes.labelcolor": GRAY,
    "xtick.color": GRAY,
    "ytick.color": GRAY,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.spines.left": False,
    "axes.edgecolor": PALE,
    "axes.titleweight": "bold",
    "axes.titlesize": 12,
    "axes.titlepad": 12,
    "axes.labelpad": 9,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "xtick.major.pad": 7,
    "ytick.major.pad": 7,
    "axes.axisbelow": True,
    "legend.frameon": False,
    "legend.fontsize": 10,
    "grid.color": PALE,
    "grid.linewidth": 0.7,
    "lines.linewidth": 2.15,
    "figure.facecolor": "#FFFFFF",
    "savefig.facecolor": "#FFFFFF",
    "text.parse_math": False,
}
PALETTE = {"orb": BLUE, "ridge_net": GREEN, "queue_against": OCHRE, "ridge_gross": RED}


def page(title, subtitle, note, rows=1, cols=2, height=6.05, **kw):
    fig = Figure(figsize=(12.5, height))
    FigureCanvasAgg(fig)
    fig.text(0.04, 0.925, title, weight="bold", fontsize=17.8, va="center")
    fig.text(0.04, 0.86, subtitle, color=GRAY, fontsize=10.6, va="center")
    fig.text(0.04, 0.047, note, color=GRAY, fontsize=9.5, va="center")
    axes = fig.subplots(rows, cols, **kw)
    fig.subplots_adjust(left=0.09, right=0.967, bottom=0.205, top=0.738, wspace=0.28, hspace=0.28)
    return fig, axes


def zero(ax):
    ax.grid(axis="y")
    ax.axhline(0, color="#8AA1AA", lw=1.0, zorder=1)


def marks(frames):
    m = frames["markouts"]
    fig, (a, b) = page(
        "The breakout drift builds after the entry window",
        f"NVDA  /  {ALL}    •    120 accepted breakouts    •    Signed midpoint returns, basis points",
        "The shaded band is a pointwise 95% session-block interval. The vertical rule marks the five-minute entry deadline. Time is logarithmic.",
    )
    o = m[m["sample"] == "orb"]
    a.fill_between(o.seconds, o.low, o.high, color=BLUE, alpha=0.15, lw=0)
    a.plot(o.seconds, o.mean_bp, "o-", color=BLUE, ms=4.5, label="Mean")
    a.plot(o.seconds, o.median_bp, "--", color=GREEN, label="Median")
    for side, color, label in [("orb_long", BLUE, "Long"), ("orb_short", RED, "Short")]:
        g = m[m["sample"] == side]
        b.plot(g.seconds, g.mean_bp, marker="o", color=color, ms=4.5, label=label)
    for ax, title in [(a, "All decisions"), (b, "Mean by direction")]:
        ax.set_title(title, loc="left")
        ax.set_xscale("log")
        ax.set_xticks(
            [1, 5, 15, 60, 300, 900, 1800, 3600],
            ["1s", "5s", "15s", "1m", "5m", "15m", "30m", "60m"],
        )
        ax.minorticks_off()
        ax.set_xlabel("Time since acceptance")
        ax.set_ylabel("Signed return (bp)")
        ax.set_ylim(-12, 36)
        ax.axvline(300, ls=":", c=GRAY, lw=1.2)
        zero(ax)
        ax.legend(loc="upper left")
    return fig


def asymmetry(frames):
    fig, (a, b) = page(
        "Shorts captured larger moves and lost less to timing",
        f"NVDA  /  {ALL}    •    60 long and 60 short parents    •    Five-minute ORB, USD thousands",
        "The bridge uses actual filled quantities. Monthly totals include base costs. November ends on the 20th. Additional market impact is excluded.",
    )
    t = frames["shortfall"].query("strategy=='orb' and period=='full'").set_index("side")
    categories = [
        "30-minute\nreference",
        "At exit\ntrigger",
        "At fill\nmidpoints",
        "After base\ncosts",
    ]
    for side, color, offset in [("long", BLUE, -0.185), ("short", RED, 0.185)]:
        x = np.arange(4) + offset
        h = t.loc[side, ["fixed_gross", "decision_gross", "gross", "net"]].to_numpy(float) / 1000
        bars = a.bar(x, h, width=0.34, color=color, label=side.capitalize())
        a.bar_label(bars, fmt="%.0f", padding=3, fontsize=9.2, color=INK)
    a.set_xticks(np.arange(4), categories)
    a.set_ylim(-42, 300)
    a.set_title("P&L bridge by trade direction", loc="left")
    a.legend(ncol=2, loc="upper right", bbox_to_anchor=(1, 1.09))
    z = frames["months"].query("strategy=='orb' and side=='both'")
    v = z.net / 1000
    b.bar(np.arange(8), v, color=np.where(v >= 0, GREEN, RED), width=0.68)
    b.set_xticks(np.arange(8), ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"])
    b.set_title("Both directions by calendar month", loc="left")
    b.set_ylim(-55, 160)
    b.annotate(
        f"{v.iloc[-1]:.1f}",
        xy=(7, v.iloc[-1]),
        xytext=(0, 6),
        textcoords="offset points",
        ha="center",
        weight="bold",
    )
    for ax in (a, b):
        ax.set_ylabel("P&L (USD thousands)")
        zero(ax)
    return fig


def paired(frames):
    z = frames["paired"].query("family=='initial'").copy().sort_values("incremental_mean")
    fig, a = page(
        "No initial challenger clears the paired comparison",
        f"NVDA  /  {LATE}    •    79 sessions    •    Change in daily P&L versus five-minute ORB under Y = 0.5",
        "Dots show the mean across all 79 sessions, including zeros. Thick intervals are pointwise. Thin intervals cover the ten comparisons jointly.",
        cols=1,
        height=6.85,
    )
    fig.subplots_adjust(left=0.21, top=0.76, bottom=0.18, right=0.94)
    y = np.arange(len(z))
    a.axvline(0, color=RED, lw=1.35)
    a.grid(axis="x")
    a.hlines(y, z.simul_low / 1e3, z.simul_high / 1e3, color="#7797AE", lw=1.6)
    a.hlines(y, z.point_low / 1e3, z.point_high / 1e3, color=BLUE, lw=5)
    a.scatter(z.incremental_mean / 1e3, y, s=62, c=INK, zorder=5, edgecolors="white")
    a.set_yticks(y, [NAMES[n] for n in z.strategy])
    a.set_xlabel("Incremental P&L per session (USD thousands)")
    a.set_ylim(-0.7, len(z) - 0.3)
    a.set_xlim(-6.4, 2.7)
    a.xaxis.set_major_locator(MultipleLocator(1))
    return fig


def stress(frames):
    z = frames["execution_sensitivity"].query("period=='late' and request==2000000")
    names = [
        "orb",
        "book_confirm",
        "failure",
        "pm_sync",
        "exclusive",
        "risk_budget",
        "ridge_gross",
        "ridge_net",
        "tree_net",
        "queue_against",
        "less_pressure",
        "clock_trend",
        "clock_against",
    ]
    wide = z.pivot(index="strategy", columns="contract", values="net")
    base = z[z.contract == "base"].set_index("strategy")
    for k in ("double_fee_slip", "y05", "k25"):
        wide[k] = base[k]
    show = (
        wide.loc[
            names,
            [
                "base",
                "latency1000",
                "persistent",
                "half_depth",
                "exit_paced",
                "double_fee_slip",
                "y05",
                "k25",
            ],
        ]
        / 1000
    )
    fig, a = page(
        "Execution assumptions change the ranking",
        f"NVDA  /  {LATE}    •    Simulated net P&L (USD thousands)    •    Identical selection within each row",
        "Each column changes one assumption. Y and K are alternative impact overlays. Asterisks denote post-screen rules. The color scale is centered at zero.",
        cols=1,
        height=7.45,
    )
    fig.subplots_adjust(left=0.205, top=0.738, bottom=0.117, right=0.967)
    limit = np.abs(show.to_numpy()).max()
    cmap = LinearSegmentedColormap.from_list("cash", [RED, "#FAF9F6", GREEN])
    a.imshow(show, aspect="auto", cmap=cmap, vmin=-limit, vmax=limit)
    a.set_yticks(np.arange(len(names)), [NAMES[n] for n in names])
    a.set_xticks(
        np.arange(8),
        [
            "Base",
            "1 s\nlatency",
            "No\nrenewal",
            "Half\ndepth",
            "Paced\nexit",
            "2× fees\n& slip",
            "Y = 0.5",
            "K = 25",
        ],
    )
    a.xaxis.tick_top()
    for (i, j), val in np.ndenumerate(show.to_numpy()):
        a.text(
            j,
            i,
            f"{val:,.1f}",
            ha="center",
            va="center",
            fontsize=10.1,
            color="white" if abs(val) > 0.56 * limit else INK,
        )
    a.spines["bottom"].set_visible(False)
    return fig


def size_curves(frames):
    z = frames["execution_sensitivity"].query("period=='late' and contract=='base'")
    fig, (a, b) = page(
        "A wider cost cushion can coexist with lower total profit",
        f"NVDA  /  {LATE}    •    Parent requests from USD 0.1m to 2m    •    Selection fixed at the USD 2m specification",
        "Left uses round-trip net divided by entry dollars, before additional impact. Right uses the daily square-root overlay. *Post-screen rule.",
    )
    for n, color in PALETTE.items():
        g = z[z.strategy == n].sort_values("request")
        for ax, y in [(a, g.breakeven_bp), (b, g.y05 / 1000)]:
            ax.plot(g.request / 1e6, y, label=NAMES[n], color=color, marker="o", ms=5)
    for ax, title in [(a, "Additional cost to break even"), (b, "Net after Y = 0.5")]:
        ax.set_xscale("log")
        ax.set_xticks([0.1, 0.25, 0.5, 1, 2], ["0.10", "0.25", "0.50", "1.00", "2.00"])
        ax.minorticks_off()
        ax.set_title(title, loc="left")
        ax.set_xlabel("Requested entry (USD millions)")
        zero(ax)
    a.set_ylabel("Round-trip headroom (bp)")
    b.set_ylabel("P&L (USD thousands)")
    b.legend(loc="upper left")
    return fig


def queue(frames):
    names = [
        "earlier_five",
        "previous_day",
        "confirmation",
        "total",
        "pre_unweighted",
        "pre_confirmation",
    ]
    labels = [
        "Earlier five minutes",
        "Prior session",
        "Confirmation minute",
        "Full five minutes",
        "Pre-confirmation depth",
        "Pre-confirmation",
    ]
    fig, (a, b) = page(
        "Queue timing and forecast uncertainty",
        "NVDA  /  Apr – Nov 2026    •    Forecasts from August    •    Net basis points after Y = 0.5    •    95% simultaneous intervals",
        "Pre-confirmation ends at the first break. Forecast skill equals one minus relative MSE. The predictor was identified after inspecting this sample.",
        height=6.2,
    )
    fig.subplots_adjust(left=0.2, wspace=0.16, top=0.71)
    xs = frames["queue_falsifications"].query("label=='net_target'").set_index("feature").loc[names]
    ys = frames["forecast_family"].query("outcome=='net_target'").set_index("test").loc[names]
    y = np.arange(len(names))
    for ax, frame, scale, title, xlabel in [
        (a, xs, 1, "Rank association, 117 breakouts", "Spearman correlation"),
        (b, ys, 100, "Forecast gain, 55 later breakouts", "MSE reduction vs. expanding mean (%)"),
    ]:
        ax.axvline(0, color=RED, lw=1.4)
        ax.grid(axis="x")
        colors = [BLUE] * 5 + [GREEN]
        ax.hlines(y, scale * frame.simul_low, scale * frame.simul_high, colors, lw=2)
        ax.scatter(scale * frame.estimate, y, color=colors, s=68, edgecolor="white", zorder=4)
        ax.set_title(title, loc="left", fontsize=11.5)
        ax.set_xlabel(xlabel)
        ax.set_yticks(y, labels if ax is a else [""] * len(y))
        ax.set_ylim(-0.65, 5.65)
    return fig


def equity(frames):
    z = frames["equity_blocks"].query("scenario=='y05'")
    fig, (a, b) = page(
        "Late gains mask long stretches below the prior peak",
        f"NVDA  /  {LATE}    •    After Y = 0.5    •    USD thousands, sampled every five sessions and at the final close",
        "Drawdowns use the previous daily-close high, including starting equity. Lines connect checkpoints. *Post-screen rule. This history has been reused.",
        rows=2,
        cols=1,
        height=7.3,
        gridspec_kw={"height_ratios": [1.5, 1]},
    )
    fig.subplots_adjust(top=0.744, bottom=0.155, right=0.96, hspace=0.13, left=0.1)
    for n, color in PALETTE.items():
        g = z[z.strategy == n]
        for ax, series in [(a, g.cumulative), (b, g.drawdown)]:
            ax.plot(
                np.r_[0, g.through_session],
                np.r_[0, series / 1e3],
                color=color,
                label=NAMES[n],
                lw=2.3,
            )
    for ax in [a, b]:
        ax.set_xlim(0, 79)
        ax.set_xticks([0, 10, 20, 30, 40, 50, 60, 70, 79])
        ax.axvline(42, color=GRAY, ls=":", lw=1.3)
        zero(ax)
    a.text(43, 115, "October begins", color=GRAY, size=9.5)
    a.set_ylabel("Cumulative P&L (USD k)")
    b.set_ylabel("Drawdown (USD k)")
    b.set_xlabel("Session since 3 August")
    a.tick_params(labelbottom=False)
    a.legend(ncol=4, loc="lower left", bbox_to_anchor=(0, 1.01), borderaxespad=0)
    return fig


def batching(frames):
    p = frames["archive_policies"].query("strategy=='orb'").set_index("policy")
    fig, (a, b) = page(
        "Minimum commissions explain most of the small-order benefit",
        f"NVDA  /  {LATE}    •    Same 55 accepted breakouts    •    Standard schedule versus a 44-share entry request minimum",
        "Removing the minimum keeps each policy’s simulated fills fixed. The batch rule relaxes in the final five seconds of entry.",
    )
    s = p.loc[["target_100k", "small_batch44"]]
    for j, key, color, name in [
        (-0.17, "y05", BLUE, "Original fees"),
        (0.17, "no_minimum_y05", GREEN, "No minimum"),
    ]:
        v = s[key] / 1000
        bars = a.bar(np.arange(2) + j, v, width=0.32, color=color, label=name)
        a.bar_label(bars, fmt="%.2f", padding=4, size=10)
    a.set_xticks([0, 1], ["Standard", "Batched"])
    a.set_ylim(-1.9, 10)
    a.set_title("USD 100k parent under Y = 0.5", loc="left")
    a.set_ylabel("P&L (USD thousands)")
    a.legend(ncol=2, loc="upper center")
    a.set_xlabel("Entry instruction")
    zero(a)
    g = p.loc[["event_front", "entry_batch44"]]
    for j, key, color, name in [
        (-0.17, "mean_entry", BLUE, "Mean deployment"),
        (0.17, "y05", GREEN, "Profit after impact"),
    ]:
        v = 100 * g[key] / g[key].iloc[0]
        bars = b.bar(np.arange(2) + j, v, width=0.32, color=color, label=name)
        b.bar_label(bars, fmt="%.1f", padding=4, size=10)
    b.set_xticks([0, 1], ["Standard", "Batched"])
    b.set_ylim(0, 144)
    b.set_title("USD 2m parent under Y = 0.5", loc="left")
    b.set_ylabel("Index (standard schedule = 100)")
    b.set_xlabel("Entry instruction")
    b.legend(ncol=2, loc="upper center", fontsize=9.1)
    zero(b)
    return fig


def stability(frames):
    z = frames["feature_screen"].query("outcome=='net_target'")
    keys = [
        "strength",
        "velocity",
        "gap",
        "rv30",
        "spread",
        "relative_volume",
        "peer_move",
        "ofi",
        "refill",
        "pressure",
        "microprice_now",
        "microprice",
        "queue_early",
    ]
    names = [
        "Acceptance distance",
        "Confirmation return",
        "Overnight gap",
        "Projected volatility",
        "Spread",
        "Relative volume",
        "CRWV move",
        "Event OFI",
        "Depth additions",
        "Trade pressure",
        "Instantaneous queue",
        "Five-minute queue",
        "Pre-confirmation*",
    ]
    periods = ["dev", "aug_sep", "oct_nov", "full"]
    g = z.pivot(index="feature", columns="period", values="rho").loc[keys, periods]
    fig, a = page(
        "Queue pressure is more consistent than breakout distance",
        "NVDA  /  2026    •    Spearman correlation with realized net basis points after Y = 0.5    •    Selected diagnostics",
        "Positive values indicate association with better outcomes. Columns overlap with full history. *Post-screen diagnostic. See all 70 tests in the feature table.",
        cols=1,
        height=7.3,
    )
    fig.subplots_adjust(left=0.25, right=0.94, bottom=0.116, top=0.745)
    lim = max(0.5, np.abs(g.to_numpy()).max())
    cmap = LinearSegmentedColormap.from_list("assoc", [RED, "#FBFAF7", BLUE])
    a.imshow(g, cmap=cmap, vmin=-lim, vmax=lim, aspect="auto")
    a.set_yticks(np.arange(len(keys)), names)
    n = z[z.feature == "queue_early"].set_index("period").loc[periods, "n"]
    a.set_xticks(
        range(4),
        [
            f"{p}\n(n = {c})"
            for p, c in zip(["Apr–Jul", "Aug–Sep", "Oct–Nov", "All"], n, strict=True)
        ],
    )
    a.xaxis.tick_top()
    a.spines["bottom"].set_visible(False)
    for (i, j), v in np.ndenumerate(g.to_numpy()):
        a.text(
            j,
            i,
            f"{v:+.2f}",
            ha="center",
            va="center",
            size=10,
            color="white" if abs(v) > 0.55 * lim else INK,
        )
    return fig


PANELS = {
    "01_horizon": (
        marks,
        "Signed midpoint change following acceptance, before any execution or costs.",
    ),
    "02_direction": (asymmetry, "Decision marks, execution and monthly contributions by side."),
    "03_paired": (paired, "Mean paired incremental daily P&L and initial familywise intervals."),
    "04_capacity": (
        size_curves,
        "The quantity-weighted cost cushion and absolute dollars measure different objectives.",
    ),
    "05_execution": (
        stress,
        "Each row preserves eligibility while one execution assumption changes.",
    ),
    "06_forecast": (
        queue,
        "Comparing ranking and loss reduction under two sets of simultaneous bounds.",
    ),
    "07_equity": (
        equity,
        "Net P&L after the incremental daily impact overlay and drawdowns from daily peaks.",
    ),
    "08_commissions": (
        batching,
        "Fixed-fill fee ablation and realized deployment under two request sizes.",
    ),
    "09_stability": (
        stability,
        "Selected predictor correlations by period. Full results are in feature_screen.csv.",
    ),
}


def render(frames, directory):
    from ai_hft.alpha.publication import write_changed

    manifest = {}
    with mpl.rc_context(STYLE):
        for name, (fn, description) in PANELS.items():
            f = fn(frames)
            buf = BytesIO()
            f.savefig(buf, format="png", dpi=220, metadata={"Software": "NVDA intraday research"})
            path = directory / (name + ".png")
            write_changed(path, buf.getvalue())
            manifest[str(path)] = {
                "caption": description,
                "sha256": file_signature(path),
                "width": round(f.get_figwidth() * 220),
                "height": round(f.get_figheight() * 220),
            }
            f.clear()
    return manifest


def from_public_tables():
    """Rebuild all figures without local market data."""
    from ai_hft.alpha.publication import FIGURES, TABLES

    return render(
        {
            p.stem: pd.read_csv(p, float_precision="round_trip")
            for p in sorted(TABLES.glob("*.csv"))
        },
        FIGURES,
    )
