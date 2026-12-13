"""Run matched experiments per date and retain licensed fill traces locally."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ai_hft.final_project import read_frame
from ai_hft.institutional.data import load_config
from ai_hft.institutional.execution import execute_parent
from ai_hft.liquidity import router
from ai_hft.liquidity.tape import (
    CFG,
    CONFIG,
    NS,
    OLD,
    PRIVATE,
    file_signature,
    inputs,
    save_json,
    tape_window,
)
from ai_hft.strategy.opening_range import OpeningRangeAcceptance


def bridge(day, feature):
    """Change only the decision-depth bound in the archived 1-second simulator."""
    frame = read_frame(feature)
    strategy = OpeningRangeAcceptance()
    sig, _ = strategy.generate(frame)
    sigma = strategy.minute_features(frame).sizing_volatility.reindex(frame.index, method="ffill")
    q = pd.read_parquet(OLD / "arrival500" / f"{day}.parquet").copy()
    for side in ("bid_size", "ask_size"):
        q[side] = np.minimum(q[side], frame["nvda_" + side])
    p = {
        "name": "legacy_directional",
        "schedule": "frontloaded",
        "entry_seconds": 300,
        "fee_mode": "child",
    }
    row, _ = execute_parent(frame, q, sig, sigma, load_config()["original"], p, 1000, day)
    return {
        k: row[k]
        for k in [
            "entry_notional",
            "net_pnl",
            "executed_shares",
            "unresolved_shares",
            "fees",
            "completed_trades",
        ]
    }


def run_window(ep, signal, direction, risk, frame, close, until):
    b, tr = tape_window(ep, signal - 10 * NS, until)
    tt, qty, _ = tr
    volume = tt, np.r_[0, np.cumsum(qty, dtype=np.int64)]
    losses = router.removals(b)
    changed = np.r_[
        True,
        np.logical_or.reduce(
            [np.diff(b[c]) != 0 for c in ["bid", "ask", "bid_size", "ask_size", "valid"]]
        ),
    ]
    changes = b["t"][changed]
    projections = {}
    rows = []
    fills = []
    bars = (frame.index.as_unit("ns").asi8, frame.nvda_mid.to_numpy())
    for p in router.policies():
        key = (p.clock, p.step_ms, p.latency_ms, p.freshness_ms, p.sampled)
        if key not in projections:
            projections[key] = router.project(b, volume, p, signal, until, changes, losses)
        row, child = router.simulate(
            b, volume, projections[key], bars, p, signal, direction, risk, close
        )
        for h in CFG["horizons_seconds"]:
            row[f"filled_{h}s"] = sum(r[3] for r in child if r[3] > 0 and r[0] <= signal + h * NS)
        row["name"] = p.name
        rows.append(row)
        fills.extend((p.name, *r) for r in child)
    return rows, fills


def replay_day(task):
    day, feature = task
    ep, base, _ = inputs(day, feature)
    risk_file = OLD / "ioc_checkpoints" / f"{day}.json"
    dst = PRIVATE / "replay" / f"{day}.json"
    fills_path = dst.with_suffix(".parquet")
    sig = [
        file_signature(__file__, router.__file__, CONFIG, base, risk_file, feature),
        ep.stat().st_size,
        ep.stat().st_mtime_ns,
    ]
    if dst.exists() and fills_path.exists() and json.loads(dst.read_text())["signature"] == sig:
        return
    meta = json.loads(base.read_text())["signal"]
    rows = []
    fills = []
    legacy = {}
    if meta["status"] == "entry_intent":
        signal = int(pd.Timestamp(meta["decision_ts"]).value)
        direction = int(meta["side"])
        risk = next(
            x["desired_shares"]
            for x in json.loads(risk_file.read_text())["daily"]
            if x["scale"] == 1000
        )
        frame = pd.read_parquet(feature, columns=["nvda_mid"])
        close = int(frame.index[-1].value + NS)
        until = min(close, signal + 3600 * NS)
        rows, fills = run_window(ep, signal, direction, risk, frame, close, until)
        if any(r["unresolved"] for r in rows) and until < close:
            rows, fills = run_window(ep, signal, direction, risk, frame, close, close)
        legacy = bridge(day, feature)
    dst.parent.mkdir(parents=True, exist_ok=True)
    f = pd.DataFrame(
        fills,
        columns=[
            "policy",
            "arrival",
            "decision",
            "observed",
            "signed_entry_qty",
            "mid",
            "price",
            "inventory",
            "commission",
        ],
    )
    f.to_parquet(fills_path.with_suffix(".pending"), index=False)
    fills_path.with_suffix(".pending").replace(fills_path)
    save_json(dst, {"date": day, "signature": sig, "rows": rows, "legacy": legacy})
