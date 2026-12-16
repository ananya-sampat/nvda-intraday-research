"""Final analysis is a separate, calendar-gated process. No interim ranking API."""

from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from ai_hft.prospective_timing_metrics import evaluate_outcomes

from .common import CONTROL, DELAY, LSMC, NAMES, immutable, native
from .common import PRIMARY as ASSET
from .protocol import LIVE, load_enrollment, verified_prior


def diagnostics(table):
    """Prespecified secondary summaries on complete common sessions only."""
    extra = {}
    control = table.loc[table.strategy.eq(CONTROL)].set_index("session").y05_net_pnl_usd
    for name, group in table.groupby("strategy"):
        traded = group.loc[group.shares.gt(0)]
        gains = traded.y05_net_pnl_usd.clip(lower=0)
        info = {
            "trade_frequency": len(traded) / len(group),
            "largest_five_share_of_winning_pnl": gains.nlargest(5).sum() / gains.sum()
            if gains.sum()
            else None,
            "directions": {
                label: {
                    "trades": int(traded.side.eq(s).sum()),
                    "y05_usd": float(traded.loc[traded.side.eq(s), "y05_net_pnl_usd"].sum()),
                }
                for label, s in (("long", 1), ("short", -1))
            },
        }
        if name in (LSMC, DELAY):
            info["incremental_vs_immediate_fixed_usd"] = float(
                (group.set_index("session").y05_net_pnl_usd - control).sum()
            )
        if name == LSMC:
            paired = group.reindex(columns=["step0_forecast", "step0_label"]).dropna()
            err = paired.step0_forecast - paired.step0_label
            info["step_zero"] = {
                "sessions": len(paired),
                "bias_bps": err.mean(),
                "rmse_bps": np.sqrt((err**2).mean()),
                "zero_forecast_rmse_bps": np.sqrt((paired.step0_label**2).mean()),
            }
        extra[name] = info
    return extra


def calendar_analysis(dates, rows):
    if dates != sorted(set(dates)) or len(dates) != 252:
        raise ValueError("Use the complete ordered 252-session registered calendar")
    groups = {day: {} for day in dates}
    for row in rows:
        day, k = row["session"], row["strategy"]
        if row.get("instrument") != ASSET.key:
            raise ValueError("Non-primary equity in NVDA comparison")
        if k not in NAMES or day not in groups or k in groups[day]:
            raise ValueError("Unknown or duplicate outcome")
        groups[day][k] = row
    valid = []
    for group in groups.values():
        if set(group) != set(NAMES):
            continue
        if any(
            r["status"] != "completed"
            or r["unresolved_shares"] != 0
            or r["y05_net_pnl_usd"] is None
            or not np.isfinite(r["y05_net_pnl_usd"])
            for r in group.values()
        ):
            continue
        valid.extend(group.values())
    if not valid:
        return {
            "decision": "inconclusive",
            "paired_sessions": 0,
            "reason": "No complete five-way observations",
        }
    # Common valid mask avoids the historical scorer using unapproved values
    # in any contrast or counting a single-sided missing day as a zero.
    metrics, gates, intervals = evaluate_outcomes([{"session": d} for d in dates], valid)
    table = pd.DataFrame(valid)
    for i, r in metrics.iterrows():
        part = table.loc[table.strategy.eq(r.strategy)]
        if part.k25_net_pnl_usd.isna().any():
            metrics.at[i, "k25_net_pnl_usd"] = np.nan
        traded = part[part.shares > 0]
        metrics.at[i, "mean_entry_delay_seconds"] = traded.weighted_entry_delay_seconds.mean()
        metrics.at[i, "mean_holding_seconds"] = traded.holding_seconds.mean()
        if int(r.completed_trades) == 0:
            metrics.at[i, "win_rate_traded_sessions"] = np.nan
            metrics.at[i, "cost_tolerance_bps"] = np.nan
        if part.desired_shares.sum() == 0:
            metrics.at[i, "execution_completion"] = np.nan
    return native(
        {
            "paired_sessions": len(valid) // len(NAMES),
            "metrics": metrics.to_dict("records"),
            "gates": gates.to_dict("records"),
            "inference": intervals,
            "secondary": diagnostics(table),
        }
    )


def analyze():
    """Verify the entire calendar before producing the only inferential output."""
    body, witness = load_enrollment(online=False)
    if time.time_ns() <= body["calendar"][-1]["end"]:
        raise PermissionError("Interim inference is disabled")
    body, witness = load_enrollment(online=True)
    days = [d["day"] for d in body["calendar"]]
    _, observations, missing = verified_prior(body, witness, "9999-12-31", verify_capture=True)
    result = calendar_analysis(days, observations)
    result["missing"] = missing
    immutable(
        LIVE / "final-analysis.json",
        (json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n").encode(),
    )
    return result
