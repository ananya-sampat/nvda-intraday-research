"""Post-replay reconciliation. This module has no route into the decision loop."""

from __future__ import annotations

import json
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

from ai_hft.optimal_stopping import fit_stopping_models, stopping_decision

from .common import (
    CASH,
    CONTROL,
    DELAY,
    HIST,
    LSMC,
    ORB,
    OUT,
    PRIMARY,
    PRIVATE,
    RESERVE,
    digest,
    dump,
    event_file,
    file_hash,
    immutable,
    native,
    policy_id,
)
from .journal import readonly
from .models import examined_history, forecast, training_arrays, training_sample
from .recovery import recover
from .replay import completed, core_hash, directory, replay_model, scored_days

ARCHIVED = {
    ORB: "orb_5min_matched_hold",
    DELAY: "delay_5m_fixed_deadline",
    LSMC: "lsmc_entry_fixed_deadline",
    CONTROL: "orb_5min_fixed_deadline",
}
ECONOMICS = {
    "desired_shares": "desired",
    "shares": "shares",
    "sold": "sold",
    "fills": "children",
    "orders": "attempts",
    "rejections": "rejections",
    "gross_pnl_usd": "gross",
    "base_net_pnl_usd": "net",
    "y05_net_pnl_usd": "y05",
    "k25_net_pnl_usd": "k25",
    "commissions": "fees",
    "borrow": "borrow",
    "slippage": "slippage",
    "spread": "spread",
    "entry_notional_usd": "entry",
    "exit_notional_usd": "exit",
    "entry_volume": "entry_volume",
    "exit_volume": "exit_volume",
    "weighted_entry_delay_seconds": "weighted_entry_delay",
    "holding_seconds": "holding_seconds",
}


@lru_cache(maxsize=1)
def references():
    filters = [("strategy", "in", list(ARCHIVED.values()))]
    sessions = pd.read_parquet(HIST / "session_replays.parquet", filters=filters)
    fills = pd.read_parquet(HIST / "child_fills.parquet", filters=filters)
    decisions = pd.read_csv(HIST.parent / "entry_decisions.csv").drop_duplicates()
    if sessions.duplicated(["date", "strategy"]).any() or decisions.date.duplicated().any():
        raise ValueError("Conflicting archive references")
    return (
        sessions.set_index(["date", "strategy"]),
        dict(tuple(fills.groupby(["date", "strategy"]))),
        decisions.set_index("date").lsmc_entry_step.to_dict(),
    )


def check_day(path, record, day):
    if record["terminal"] != "close" or record["start"]["session"] != day:
        raise ValueError("Incomplete or misdated session")
    if recover(path, record)["requires_reconciliation"]:
        raise ValueError("External accounting failed")
    db = readonly(path)
    try:
        trace = [
            (k, json.loads(v))
            for k, v in db.execute(
                "SELECT kind,payload FROM events WHERE kind IN ('decision','filled','partially_filled','coverage','risk_exit','rejected','canceled') ORDER BY seq"
            )
        ]
    finally:
        db.close()
    coverage = next(x for k, x in trace if k == "coverage")
    decisions = [x for k, x in trace if k == "decision"]
    counts = Counter(k for k, _ in trace)
    counts.update(
        {
            "sessions": 1,
            "market_events": coverage["messages"],
            "bars": coverage["bars"],
            "duplicates": coverage["duplicates"],
            "lsmc_steps": sum(d["lsmc"] is not None for d in decisions),
        }
    )
    errors = []
    if any(
        x["input_through_ns"] > x["decision_ns"] or x["quote_processed_ns"] > x["input_through_ns"]
        for x in decisions
    ):
        errors.append("decision uses future event")
    for kind, f in trace:
        if kind in ("filled", "partially_filled") and (
            not f["quote_exchange_ns"] <= f["quote_processed_ns"] <= f["fill_ns"]
            or not f["quote_capture_ns"] <= f["quote_received_ns"] <= f["quote_processed_ns"]
            or f["fill_ns"]
            < f["submitted_ns"] + record["start"]["execution"]["latency_ms"] * 1_000_000
        ):
            errors.append("fill clock violation")
    if record["start"]["model"] != replay_model(day[:7]).version or record["start"][
        "forecast"
    ] != forecast(examined_history(), day):
        errors.append("model or forecast mismatch")
    if any(
        x["unresolved_shares"] or abs(x["end_cash"] - RESERVE - x["base_net_pnl_usd"]) > 1e-6
        for x in record["outcomes"].values()
    ):
        errors.append("cash or inventory")
    return counts, errors, trace, decisions


@lru_cache(maxsize=6)
def reference_fit(month):
    data = training_sample(examined_history(), month)
    x, y = training_arrays(data)
    return fit_stopping_models(x, y, alpha=10.0)


def compare(path, record, day):
    counts, errors, trace, decisions = check_day(path, record, day)
    sessions, archive, steps = references()
    archive_day = examined_history()[day]
    old = archive_day["path"]
    regenerated = record["training"]
    if (
        archive_day["daily"]["venue_volume"] != regenerated["daily"]["venue_volume"]
        or abs(archive_day["daily"]["daily_rv"] - regenerated["daily"]["daily_rv"]) > 1e-12
    ):
        errors.append("daily volume/volatility training roll")
    if regenerated["path"]["has_signal"] != old["has_signal"]:
        errors.append("regenerated path presence")
    if old["has_signal"]:
        for field in ("states", "gross_values_bps", "decision_ns", "cost_bps"):
            if not np.allclose(
                np.asarray(old[field], float),
                np.asarray(regenerated["path"][field], float),
                rtol=0,
                atol=1e-9,
                equal_nan=True,
            ):
                errors.append("post-close path " + field)
        counts["regenerated_opportunities"] += 1
    if any(
        record["outcomes"][CASH][k] != 0
        for k in ("shares", "orders", "base_net_pnl_usd", "gross_pnl_usd")
    ):
        errors.append("cash baseline")
    observed = [d["signal"] for d in decisions if d["event"] == "confirmed"]
    if len(observed) != int(old["has_signal"]):
        errors.append("signal presence")
    if observed:
        counts["signals"] += 1
        if any(observed[0][k] != old.get(k) for k in ("signal_ns", "direction", "risk_qty")):
            errors.append("signal time, side or size")
        choice = next(
            (x["lsmc"]["step"] for x in decisions if x["actions"].get(LSMC) == "enter"), None
        )
        prior = steps.get(day)
        if choice != (int(prior) if pd.notna(prior) else None):
            errors.append("entry decision")
        all_steps = [d["lsmc"]["step"] for d in decisions if d["lsmc"] is not None]
        if all_steps != list(range(11 if choice is None else choice + 1)):
            errors.append("non-sequential LSMC")
        for d in decisions:
            if d["lsmc"] is None:
                continue
            step = d["lsmc"]["step"]
            ref = stopping_decision(
                reference_fit(day[:7]), np.array(old["states"][step], float), step
            )
            if ref["action"] != d["lsmc"]["action"] or any(
                not np.isclose(
                    ref[k],
                    float(d["lsmc"][k]) if d["lsmc"][k] is not None else np.nan,
                    rtol=1e-10,
                    atol=1e-9,
                    equal_nan=True,
                )
                for k in ("entry_value_bps", "continuation_value_bps")
            ):
                errors.append("LSMC value or action")
            if "states" not in old or not np.allclose(
                np.asarray(d["lsmc"]["state"], float),
                np.asarray(old["states"][step], float),
                rtol=1e-10,
                atol=1e-9,
                equal_nan=True,
            ):
                errors.append("decision state")
    for name, key in ARCHIVED.items():
        row = record["outcomes"][name]
        prior = sessions.loc[(day, key)] if (day, key) in sessions.index else None
        for field, column in ECONOMICS.items():
            target = prior[column] if prior is not None and pd.notna(prior[column]) else 0.0
            if row[field] is None or abs(row[field] - target) > 1e-5:
                errors.append(name + "/" + field)
        if row["shares"] and (
            prior is None
            or prior.reason != row["exit_reason"]
            or int(prior.trigger_ns) != row["trigger"]
        ):
            errors.append(name + "/exit")
        actual = [
            f
            for kind, f in trace
            if kind in ("filled", "partially_filled") and f["portfolio"] == name
        ]
        expected = archive.get((day, key))
        if len(actual) != (len(expected) if expected is not None else 0):
            errors.append(name + "/child count")
        elif actual:
            for field, col in [
                ("fill_ns", "arrival"),
                ("submitted_ns", "decision"),
                ("quote_processed_ns", "observed"),
                ("price", "price"),
                ("mid", "mid"),
                ("fee", "commission"),
                ("inventory", "inventory"),
                ("signed", "signed_entry_qty"),
            ]:
                vals = np.array([f[field] for f in actual])
                if field == "inventory":
                    vals = np.abs(vals)
                if field == "signed":
                    vals *= row["side"]
                target = expected[col].to_numpy()
                same = (
                    np.array_equal(vals, target)
                    if target.dtype.kind in "iu"
                    else np.allclose(vals, target, rtol=0, atol=1e-9)
                )
                if not same:
                    errors.append(name + "/child " + field)
            counts["compared_fills"] += len(actual)
    return counts, errors


def summarize(results):
    frame = pd.DataFrame(results)
    rows = []
    for (mode, name), d in frame.groupby(["execution", "strategy"], sort=False):
        d = d.sort_values("session")
        net = d["base_net_pnl_usd"].to_numpy()
        y = d["y05_net_pnl_usd"].to_numpy()
        curve = np.r_[0.0, net.cumsum()]
        rows.append(
            {
                "execution": mode,
                "strategy": name,
                "sessions": len(d),
                "trades": int((d.shares > 0).sum()),
                "children": int(d.fills.sum()),
                "orders": int(d.orders.sum()),
                "gross_usd": d.gross_pnl_usd.sum(),
                "net_usd": net.sum(),
                "y05_usd": y.sum(),
                "k25_usd": d.k25_net_pnl_usd.sum(min_count=len(d)),
                "unavailable_k25": d.k25_net_pnl_usd.isna().sum(),
                "fees": d.commissions.sum(),
                "spread": d.spread.sum(),
                "slippage": d.slippage.sum(),
                "borrow": d.borrow.sum(),
                "completion": d.shares.sum() / d.desired_shares.sum()
                if d.desired_shares.sum()
                else None,
                "sharpe_base": np.mean(net) * np.sqrt(252) / net.std(ddof=1)
                if np.std(net)
                else None,
                "sharpe_y05": np.mean(y) * np.sqrt(252) / y.std(ddof=1) if np.std(y) else None,
                "drawdown_base_usd": float((curve - np.maximum.accumulate(curve)).min()),
                "unresolved": int(d.unresolved_shares.sum()),
            }
        )
    return pd.DataFrame(rows)


def reconcile(*, write=False):
    version = core_hash()
    report = {
        "engine_sha256": version,
        "sample": "Previously examined August 3 through December 11, 2026",
        "data": "NVDA XNAS.ITCH normalized MBP-1, no historical status or local wall clock",
        "modes": {},
        "independent_evidence": False,
    }
    inputs = {}
    models = {}
    rows = []
    failures = {}
    for mode in ("primary", "stress"):
        counters = Counter()
        for day in scored_days():
            path, record = completed(directory(mode, day, version))
            if not record:
                if write:
                    raise ValueError(f"Missing completed {mode}/{day}")
                continue
            meta = record["start"]
            if (
                meta["source"]["engine"] != version
                or meta["instrument"] != PRIMARY.key
                or meta["policy"] != policy_id()
                or meta["mode"] != "replay"
                or meta["stream"] != f"replay/{version}/{mode}/{day}"
            ):
                raise ValueError("Engine or instrument drift")
            if write:
                if day not in inputs:
                    inputs[day] = file_hash(event_file(day))
                if meta["source"]["input"] != inputs[day]:
                    raise ValueError("Input changed")
                model = meta["model"], meta["training_sha256"]
                if models.setdefault(day[:7], model) != model:
                    raise ValueError("Ambiguous monthly model")
            counts, errors = (
                compare(path, record, day)
                if mode == "primary"
                else check_day(path, record, day)[:2]
            )
            counters += counts
            if errors:
                failures[mode + "/" + day] = errors
            rows.extend({"execution": mode, **v} for v in record["outcomes"].values())
        report["modes"][mode] = dict(counters)
    if failures:
        audit = PRIVATE / "replay" / version / "differences.json"
        immutable(audit, dump(failures))
        raise ValueError(
            f"{len(failures)} sessions differed. See private differences under the replay hash."
        )
    stats = summarize(rows)
    if write:
        if len(scored_days()) != 93 or len(stats) != 10 or not (stats.sessions == 93).all():
            raise ValueError("Expected 93 completed sessions for all comparisons")
        old = pd.read_csv(ROOT_HISTORICAL)
        for r in old.itertuples():
            key = next(n for n, k in ARCHIVED.items() if k == r.source_historical_strategy)
            observed = stats.loc[(stats.execution == "primary") & (stats.strategy == key)].iloc[0]
            if (
                abs(observed.sharpe_base - r.daily_sharpe) > 1e-6
                or abs(observed.drawdown_base_usd - r.max_drawdown_usd) > 0.005
            ):
                raise ValueError("Drawdown or Sharpe mismatch")
            if not np.allclose(
                [
                    observed.net_usd,
                    observed.y05_usd,
                    observed.k25_usd,
                    observed.gross_usd,
                    observed.trades,
                ],
                [
                    r.base_net_pnl_usd,
                    r.y05_net_pnl_usd,
                    r.k25_net_pnl_usd,
                    r.gross_pnl_usd,
                    r.completed_trades,
                ],
                atol=0.005,
                rtol=0,
            ):
                raise ValueError("Public benchmark mismatch")
        from .sdk_rehearsal import DAYS, check_one

        report.update(
            input_root_sha256=digest(inputs),
            monthly_root_sha256=digest(models),
            policy_sha256=policy_id(),
            instrument=PRIMARY.key,
            months=len(models),
        )
        totals = Counter()
        for day in DAYS:
            totals += check_one(day, create=False)
        report["independent_raw_decode"] = {
            "sessions": len(DAYS),
            "market_events": totals["market_events"],
            "compared_fills": totals["compared_fills"],
            "status": "Offline SDK decoder, no live status or remote service",
        }
        report.update(
            primary_differences=0,
            checked="All scored sessions, regenerated labels, LSMC states, fitted values and actions, order counts, fills, sides, timestamps, prices, fees, FIFO borrowing, risk exits, base and impact P&L, drawdowns and Sharpe",
        )
        immutable(
            OUT / "rehearsal_summary.csv", stats.to_csv(index=False, float_format="%.8f").encode()
        )
        immutable(
            OUT / "reconciliation.json",
            (json.dumps(native(report), indent=2, sort_keys=True) + "\n").encode(),
        )
    return stats, report


ROOT_HISTORICAL = OUT.parent / "prospective-timing/historical_reproduction.csv"
