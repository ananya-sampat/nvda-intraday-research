"""Audit CRWV MBO and compare matched passive and marketable reversal portfolios."""

import argparse
import json
import logging
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.backtest.passive.databento import batches
from ai_hft.backtest.passive.queue import NS_MS, UnreliableBook
from ai_hft.backtest.passive.session import Window, scan
from ai_hft.backtest.passive.trade import Passive, simulate_opportunity
from ai_hft.data.databento_loader import open_store
from ai_hft.research import DEV, VALID, partitions, provenance, summarize
from ai_hft.strategy.followup import BucketForecast, fit_buckets, setup
from ai_hft.strategy.risk import Risk
from ai_hft.strategy.signals import estimated_cost

HORIZON = 900
LOG = logging.getLogger(__name__)


def session(day, mbp, mbo, forecast, settings, risk, out):
    file = out / f"{day}.json"
    if file.exists():
        return json.loads(file.read_text())
    frame = pd.read_parquet(mbp)
    direction, bucket = setup(frame, "liquidity_reversal")
    candidates = {}
    windows = {}
    edge = forecast.predict(direction, bucket) if forecast else None
    if forecast:
        for name, execution in settings.items():
            cost = estimated_cost(frame, execution.fee_per_share, execution.slippage_bps)
            margin = risk.edge_margin_bps * (1 + frame["crwv_volatility_percentile"].fillna(0))
            times = frame.index[edge.abs().gt(cost + margin)]
            candidates[name] = times
            for decision in times:
                key = (decision.value, execution.latency_ms)
                arrival = decision.value + execution.latency_ms * NS_MS
                windows[key] = Window(arrival, arrival + (3000 + execution.latency_ms) * NS_MS)
    store = open_store(mbo)
    dated_ids = {
        row["symbol"]
        for row in store.mappings.get("CRWV", [])
        if row["start_date"] <= pd.Timestamp(day).date() < row["end_date"]
    }
    if dated_ids != {"20613"}:
        raise UnreliableBook(f"Unexpected dated CRWV instrument mapping: {dated_ids}")
    audit = scan(
        batches(mbo), frame, list(windows.values()), audit_stride=1 if day == DEV[0] else 30
    )
    audit["date"] = day
    audit["crwv_id"] = 20613
    audit["mbo_file"] = str(mbo)
    audit["mbo_bytes"] = mbo.stat().st_size
    daily, trades, attempts = [], [], []
    if forecast:
        column_names = [
            "ts_event",
            "ts_recv",
            "action",
            "quote_valid",
            "bid",
            "ask",
            "bid_size",
            "ask_size",
        ]
        events = pd.read_parquet(
            mbp.parents[1] / "events" / day / "CRWV.parquet", columns=column_names
        )
        close = frame.index[-1] + pd.Timedelta(seconds=1)
        grids = {e.latency_ms: quote_grid(events, frame.index, close, e) for e in settings.values()}
        for name, execution in settings.items():
            quotes = grids[execution.latency_ms]
            fills, baseline = simulate(
                frame,
                quotes,
                edge,
                day,
                HORIZON,
                execution,
                risk,
                candidate=direction.notna(),
                signal_exits=False,
            )
            tags = {"recipe": "marketable", "scenario": name}
            daily.append({**tags, **baseline})
            trades.extend({**tags, **row} for row in fills)
            tags = {"recipe": "passive", "scenario": name}
            cash = 0.0
            pending_until = 0
            unresolved = 0
            completed = 0
            uncertain = 0
            for decision in candidates[name]:
                if decision.value < pending_until:
                    continue
                window = windows[decision.value, execution.latency_ms]
                passive = Passive(
                    cancel_latency_ms=execution.latency_ms, fee_per_share=execution.fee_per_share
                )
                side = int(direction.loc[decision])
                if (
                    audit.get("gap_flags", 0)
                    or audit.get("regular_resets", 0)
                    or audit.get("sequence_regressions", 0)
                ):
                    result = {"status": "feed_integrity_unknown"}
                else:
                    try:
                        result = simulate_opportunity(
                            frame,
                            quotes,
                            window.batches,
                            decision,
                            side,
                            verified_start=True,
                            initial_book=window.book,
                            execution=execution,
                            risk=risk,
                            passive=passive,
                            realized_today=cash,
                        )
                    except UnreliableBook as error:
                        result = {"status": "feed_integrity_unknown", "reason": str(error)}
                status = result["status"]
                attempts.append(
                    {**tags, "date": day, "decision_ns": decision.value, "side": side, **result}
                )
                if status in {"ambiguous_cross", "feed_integrity_unknown", "unresolved"}:
                    unresolved = max(1, result.get("filled", 0))
                    uncertain += 1
                    # The strict portfolio cannot be replayed after unknown inventory.
                    break
                pending_until = result.get("entry_done_ns", decision.value) + 1
                if status != "completed":
                    continue
                qty = result["filled"]
                pnl = result["net_pnl"]
                cash += pnl
                completed += 1
                pending_until = result["exit_fill_ns"] + 1
                first = result["entry_fills"][0]
                price = first["price"]
                markouts = result["markout_bps"]
                trades.append(
                    {
                        **tags,
                        "date": day,
                        "side": side,
                        "shares": qty,
                        "decision_ns": decision.value,
                        "fill_ns": first["time_ns"],
                        "exit_fill_ns": result["exit_fill_ns"],
                        "price": price,
                        "exit_price": result["exit_price"],
                        "net_pnl": pnl,
                        "gross_pnl": pnl + result["fees"],
                        "fees": result["fees"],
                        "spread_cost": np.nan,
                        "slippage": np.nan,
                        "turnover": qty * (price + result["exit_price"]),
                        "holding_seconds": (result["exit_fill_ns"] - first["time_ns"]) / 1e9,
                        "exit_reason": result["exit_reason"],
                        "entry_status": result["entry_status"],
                        **{f"markout_{key}s_bps": value for key, value in markouts.items()},
                    }
                )
            daily.append(
                {
                    **tags,
                    "date": day,
                    "rejected_orders": sum(
                        a["status"] == "post_only_rejected"
                        for a in attempts
                        if a["scenario"] == name
                    ),
                    "completed_trades": completed,
                    "unresolved_shares": unresolved,
                    "unknown_inventory_events": uncertain,
                    "known_net_before_unknown": cash,
                    "net_pnl": None if uncertain else cash,
                }
            )
    result = {"audit": audit, "daily": daily, "trades": trades, "attempts": attempts}
    scratch = file.with_suffix(".tmp")
    scratch.write_text(json.dumps(result, default=lambda value: value.item()))
    scratch.replace(file)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/backtests/passive-mbo"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--plain-clear-only",
        action="store_true",
        help="Stage sessions initialized by a plain premarket clear.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path("data/processed/research")
    paths = {**partitions(root, *DEV), **partitions(root, *VALID)}
    raw = {}
    for path in Path("data/raw").glob("*/*.mbo.dbn.zst"):
        digits = path.name[10:18]
        date = f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
        if date in raw:
            raise ValueError(f"Duplicate MBO date {date}")
        raw[date] = path
    missing = sorted(set(paths) - set(raw))
    if missing:
        raise ValueError(f"Missing MBO sessions: {missing}")
    original = Path("results/backtests/followup")
    archive = json.loads((original / "run.json").read_text())
    risk = Risk(**archive["risk"])
    settings = {key: Execution(**values) for key, values in archive["execution"].items()}
    old = pd.read_csv(original / "models.csv").query(
        'mechanism == "liquidity_reversal" and horizon == 900'
    )
    forecasts = {
        month: BucketForecast(
            {(row.side, row.bucket): row.expected_bps for row in values.itertuples()}
        )
        for month, values in old.groupby("fold")
    }
    training = []
    for day, path in paths.items():
        month = day[:7]
        if month in {"2026-06", "2026-07"} and month not in forecasts:
            forecasts[month] = fit_buckets(training)
        if day <= DEV[1]:
            f = pd.read_parquet(
                path,
                columns=[
                    "crwv_mid",
                    "crwv_return_shock_5s",
                    "crwv_imbalance",
                    "crwv_ofi",
                ],
            )
            training.append(
                (
                    *setup(f, "liquidity_reversal"),
                    10_000 * np.log(f["crwv_mid"].shift(-HORIZON) / f["crwv_mid"]),
                )
            )
    out = args.output
    parts = out / "sessions"
    parts.mkdir(parents=True, exist_ok=True)
    if args.plain_clear_only:
        files = {}
        for day, path in paths.items():
            if (parts / f"{day}.json").exists():
                continue
            store = open_store(raw[day])
            head = next(iter(store.to_df(count=1, map_symbols=False)))
            row = head.iloc[0]
            if row["action"] == "R" and not int(row["flags"]) & 32:
                files[day] = path
        paths = files
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            day: pool.submit(
                session, day, mp, raw[day], forecasts.get(day[:7]), settings, risk, parts
            )
            for day, mp in paths.items()
        }
        records = []
        failures = {}
        for day, future in futures.items():
            try:
                records.append(future.result())
                LOG.info("session=%s audited", day)
            except (ValueError, OSError, RuntimeError) as error:
                failures[day] = str(error)
                LOG.error("session=%s excluded: %s", day, error)
    if args.plain_clear_only:
        if failures:
            raise SystemExit(f"Some plain-clear sessions failed: {failures}")
        return
    audit = pd.DataFrame([row["audit"] for row in records]).fillna(0)
    daily, trades, attempts = (
        pd.DataFrame([item for row in records for item in row[k]])
        for k in ("daily", "trades", "attempts")
    )
    matched = daily.query('recipe == "marketable"').merge(
        pd.read_csv(original / "daily.csv").query('recipe == "liquidity_reversal_900"'),
        on=["date", "scenario"],
        validate="one_to_one",
    )
    for column in ("net_pnl", "completed_trades", "rejected_orders", "unresolved_shares"):
        np.testing.assert_allclose(matched[f"{column}_x"], matched[f"{column}_y"], atol=1e-9)
    paired = daily.merge(
        daily.query('recipe == "passive" and unresolved_shares == 0')[["date", "scenario"]],
        on=["date", "scenario"],
        validate="many_to_one",
    )
    trades["execution_pnl_before_fees"] = trades["net_pnl"] + trades["fees"]
    components = ["gross_pnl", "spread_cost", "slippage"]
    trades.loc[trades["recipe"].eq("passive"), components] = np.nan
    strict = summarize(daily, trades, risk.capital)
    clean = summarize(paired, trades, risk.capital)
    for metrics in (strict, clean):
        metrics.loc[metrics["recipe"].eq("passive"), components] = np.nan
    output = [
        ("audit", audit),
        ("daily", daily),
        ("trades", trades),
        ("attempts", attempts),
        ("strict-metrics", strict),
        ("matched-clean-metrics", clean),
    ]
    for name, table in output:
        table.to_csv(out / f"{name}.csv", index=False)
    (out / "run.json").write_text(
        json.dumps(
            {
                "provenance": provenance(),
                "coverage": {"requested": len(paths), "audited": len(records)},
                "failures": failures,
                "risk": asdict(risk),
                "execution": {k: asdict(e) for k, e in settings.items()},
                "fit_by_fold": {
                    month: [
                        [int(s), int(b), float(value)]
                        for (s, b), value in forecast.expected_bps.items()
                    ]
                    for month, forecast in forecasts.items()
                },
                "horizon": HORIZON,
                "rest_ms": 3000,
                "matched_baseline_validation_rows": len(matched),
                "status_feed": "not delivered; book integrity and continuous-session windows only",
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
