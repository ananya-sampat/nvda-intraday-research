"""Render the aggregate uncertainty audit with no access to session records."""

from io import BytesIO
from pathlib import Path

import matplotlib as mpl
import numpy as np
import pandas as pd

from ai_hft.alpha.charts import BLUE, GRAY, GREEN, INK, LATE, PALE, STYLE, page
from ai_hft.alpha.publication import serialize, write_changed
from ai_hft.liquidity.tape import file_signature

BASE = Path("results/alpha")
OUT = BASE / "review"


def comparison():
    original = (
        pd.read_csv(BASE / "tables/forecast_family.csv")
        .query("outcome=='net_target' and test=='pre_confirmation'")
        .iloc[0]
    )
    new = (
        pd.read_csv(OUT / "joint_errors.csv")
        .query("outcome=='net_target' and block==5")
        .set_index("test")
    )
    omissions = pd.read_csv(OUT / "month_influence.csv").set_index("omitted")
    candidate = new.loc["queue_early"]
    selection = new.loc["screen_then_fit"]
    np.testing.assert_allclose(
        [candidate.estimate, omissions.loc["none", "retrained_gain"]], original.estimate
    )
    fig, (a, b) = page(
        "What if the feature had to be chosen in advance?",
        f"NVDA  /  {LATE}    •    55 decisions    •    Reduction in squared error versus the prior mean",
        "Positive values favor the forecast. Left intervals use five-session blocks. At right, each omitted month is excluded from fitting and scoring.",
        gridspec_kw={"width_ratios": [1, 1.03]},
        height=6.45,
    )
    fig.subplots_adjust(left=0.166, right=0.964, top=0.733, bottom=0.20, wspace=0.35)
    a.set_title("Effect of a wider comparison", loc="left")
    a.grid(axis="x")
    a.axvline(0, color=GRAY, lw=1.1)
    pos = [3.25, 2.38, 1.51, 0.20]
    for i, (q, lo, hi) in enumerate(
        [
            (original, "low", "high"),
            (original, "simul_low", "simul_high"),
            (candidate, "simul_low", "simul_high"),
            (selection, "simul_low", "simul_high"),
        ]
    ):
        col = BLUE if i < 3 else GREEN
        value = q.estimate * 100
        a.plot([q[lo] * 100, q[hi] * 100], [pos[i]] * 2, color=col, lw=2.3, solid_capstyle="round")
        a.plot(value, pos[i], "o", color=col, ms=7)
        a.text(
            value, pos[i] + 0.21, f"{value:+.2f}%", color=col, weight="bold", ha="center", size=9.4
        )
    a.axhline(0.875, c=PALE, lw=1.05)
    a.set_yticks(
        pos,
        [
            "Queue only\nPointwise",
            "Queue only\n16 comparisons",
            "Queue only\n82 comparisons",
            "Monthly choice\n82 comparisons",
        ],
    )
    a.set_xticks([-10, -5, 0, 5, 10, 15, 20])
    a.set(xlim=(-10, 20), ylim=(-0.30, 3.93), xlabel="Forecast improvement (%)")
    b.set_title("Refit the queue forecast", loc="left")
    b.set_ylim(0, 12.5)
    b.set_xlim(-0.62, 7.62)
    b.set_yticks([0, 3, 6, 9, 12])
    b.grid(axis="y")
    values = 100 * omissions.drop(index="none").retrained_gain
    pos = np.arange(len(values))
    b.bar(pos, values, color=BLUE, width=0.66, alpha=0.91)
    for j, v in enumerate(values):
        b.text(j, v + 0.17, f"{v:.1f}", ha="center", va="bottom", color=INK, size=9)
    b.axhline(candidate.estimate * 100, color=GREEN, lw=1.8, ls="--")
    b.plot([0.44, 0.56], [0.894, 0.894], color=GREEN, lw=1.8, ls="--", transform=b.transAxes)
    b.text(
        0.58,
        0.875,
        f"All months  {candidate.estimate:+.2%}",
        transform=b.transAxes,
        va="bottom",
        color=GREEN,
        weight="bold",
        size=9.2,
        bbox={"fc": "white", "ec": "none", "pad": 1},
    )
    b.set_xticks(pos, pd.to_datetime(values.index + "-01").strftime("%b"))
    b.set_xlabel("Month omitted from the 2026 sample")
    b.set_ylabel("Forecast improvement (%)")
    return fig


def main():
    with mpl.rc_context(STYLE):
        figure = comparison()
        buf = BytesIO()
        figure.savefig(buf, format="png", dpi=220, metadata={"Software": "NVDA intraday research"})
        file = OUT / "selection.png"
        write_changed(file, buf.getvalue())
        manifest = {
            "caption": "Sensitivity to the size of the comparison family and to leaving out a month.",
            "width": round(figure.get_figwidth() * 220),
            "height": round(figure.get_figheight() * 220),
            "sha256": file_signature(file),
            "source_sha256": file_signature(__file__),
        }
        write_changed(OUT / "figure.json", serialize({str(file): manifest}))
        figure.clear()
    print(f"Rendered {file}")


if __name__ == "__main__":
    main()
