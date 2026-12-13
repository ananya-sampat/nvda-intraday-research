"""Use exactly the same selected dates with alternative *already-replayed* parent orders."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.alpha.evaluation import conditional_cash, metrics, paired_inference, pnl_days
from ai_hft.alpha.execution import ARCHIVE

PLAN = json.loads(Path("configs/alpha/router_controls.json").read_text())


def compare(study):
    days = study.periods()["late"]
    intents = study.fills[study.fills.date.isin(days)]
    names = {v for pair in PLAN["pairs"] for v in pair}
    archive = pd.read_parquet(ARCHIVE)
    eligible = archive.name.isin(names) & archive.date.isin(days) & archive.signal.eq(1)
    ledgers = conditional_cash(archive[eligible])
    groups = {n: g.sort_values("date") for n, g in ledgers.groupby("name")}
    primary = groups["event_front"]
    for g in groups.values():
        if g.date.duplicated().any() or g.date.tolist() != primary.date.tolist():
            raise ValueError("Different archive membership")
        for key in ["signal_ns", "side"]:
            np.testing.assert_array_equal(g[key], primary[key])
    cash = {}
    changes = {}
    full = []
    for n, z in intents.groupby("strategy"):
        if not z.family.eq("orb").all() or not z.fraction.eq(1.0).all():
            continue
        for name, g in sorted(groups.items()):
            chosen = g[g.date.isin(z.date)]
            if name == "event_front":
                np.testing.assert_allclose(chosen.net, z.sort_values("date").net, atol=0.0001)
            if not chosen.date.tolist() == sorted(z.date):
                raise ValueError("Unknown opportunity")
            item = metrics(chosen, days, days)
            item.pop("stop_extra_spread")
            item["fee_bp"] = 1e4 * item["fees"] / item["total_entry"]
            full.append({"strategy": n, "policy": name, **item})
            cash[n, name] = pnl_days(chosen, days, "y05")
        for start, end in PLAN["pairs"]:
            changes[n, start, end] = cash[n, end] - cash[n, start]
    delta = pd.DataFrame({f"{i}": v for i, v in enumerate(changes.values())}, index=days)
    bounds = paired_inference(delta.assign(zero=0.0), "zero").drop(columns="strategy")
    labels = pd.DataFrame(changes.keys(), columns=["strategy", "base", "alternative"])
    return pd.DataFrame(full), pd.concat([labels, bounds], axis=1)
