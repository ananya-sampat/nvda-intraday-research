"""Freeze and integrity checks shared by entry points."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.liquidity import replay, router, tape
from ai_hft.liquidity.tape import CFG, CONFIG, OLD, PRIVATE, file_signature, inputs


def protect_existing(dates):
    """Refuse to replace completed checkpoints when a dependency changes."""
    for day, feature in dates:
        event, base, orders = inputs(day, feature)
        stamp = [event.stat().st_size, event.stat().st_mtime_ns]
        candidates = {
            "observations": [
                file_signature(tape.__file__, CONFIG, base),
                *stamp,
                orders.stat().st_mtime_ns,
            ],
            "replay": [
                file_signature(
                    replay.__file__,
                    router.__file__,
                    CONFIG,
                    base,
                    OLD / "ioc_checkpoints" / f"{day}.json",
                    feature,
                ),
                *stamp,
            ],
        }
        for stage, sig in candidates.items():
            p = PRIVATE / stage / f"{day}.json"
            if p.exists() and json.loads(p.read_text())["signature"] != sig:
                raise ValueError(f"Preserve {p} before rebuilding with different inputs or source")


def milestone():
    prior = Path("results/institutional")
    head = CFG["milestone"]
    for folder in [
        "src/ai_hft/institutional",
        "configs/institutional",
        "results/institutional",
        "reports/institutional",
        "notebooks/institutional",
    ]:
        subprocess.run(
            ["git", "diff", "--exit-code", head, "--", folder], check=True, capture_output=True
        )
    d = (
        pd.read_csv(prior / "tables/capacity_no_additional_impact.csv")
        .query("period=='all'")
        .set_index(["method", "scale"])
    )
    imp = (
        pd.read_csv(prior / "tables/impact_sensitivity.csv")
        .query(
            "period=='all' and scale==1000 and method=='front300_childfees_decisionbound' and impact_y==.5 and impact_model=='square_root'"
        )
        .iloc[0]
    )
    vals = {
        "original_mean": d.loc[("frozen_ioc", 1), "mean_entry_notional"],
        "original_net": d.loc[("frozen_ioc", 1), "net_pnl"],
        "ioc_1000_mean": d.loc[("frozen_ioc", 1000), "mean_entry_notional"],
        "ioc_1000_net": d.loc[("frozen_ioc", 1000), "net_pnl"],
        "decision_bound_mean": d.loc[
            ("front300_childfees_decisionbound", 1000), "mean_entry_notional"
        ],
        "decision_bound_net": d.loc[("front300_childfees_decisionbound", 1000), "net_pnl"],
        "arrival_bound_mean": d.loc[("front300_parentfees", 1000), "mean_entry_notional"],
        "sqrt_net": imp.net_pnl,
    }
    np.testing.assert_allclose(
        list(vals.values()),
        [1921.60, 256.30, 3151.11, 80.71, 544297.80, 64785.02, 1558081, 45407.11],
        rtol=0,
        atol=0.51,
    )
    assert imp.sessions == 158 and d.loc[("frozen_ioc", 1), "trades"] == 93
    return vals
