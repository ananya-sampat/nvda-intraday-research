"""Frozen final-project replay, validation, accounting and artifact export."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import argparse
import json
import platform

import numpy as np
import pandas as pd
import exchange_calendars as xc

from ai_hft.backtest.continuation_audit import arrival_ioc
from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution
from ai_hft.backtest.metrics import block_interval, summary
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig
from ai_hft.strategy.risk import Risk

EVENT_COLUMNS = ["ts_event", "ts_recv", "action", "quote_valid", "bid", "ask", "bid_size", "ask_size"]
FEATURE_SUFFIXES = ["mid", "bid", "ask", "bid_size", "ask_size", "quote_age_ms", "quote_valid", "quote_available", "quote_ts_event", "volume", "buy_volume", "sell_volume", "volatility_percentile", "ret_1s", "spread_bps"]


def discover(config: dict) -> dict[str, Path]:
    root = Path(config["data"]["processed_root"])
    dates = config["data"]
    calendar = xc.get_calendar("XNAS")
    expected = calendar.sessions_in_range(dates["start"], dates["end"]).strftime("%Y-%m-%d")
    found = {}
    for path in sorted(root.glob("**/features/*.parquet")):
        if path.stem not in expected:
            continue
        if path.stem in found:
            raise ValueError(f"Duplicate prepared session: {path.stem}")
        found[path.stem] = path
    missing = sorted(set(expected) - set(found))
    if missing:
        raise ValueError(f"Missing licensed prepared sessions: {missing[:6]}; no synthetic fallback")
    return found


def read_frame(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path, columns=[f"{s}_{c}" for s in ["nvda", "crwv"] for c in FEATURE_SUFFIXES])


def validate_frame(frame: pd.DataFrame, day: str) -> dict:
    if frame.empty or frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise ValueError(f"Invalid decision grid: {day}")
    if frame.index.tz is None or not frame.index.strftime("%Y-%m-%d").eq(day).all():
        raise ValueError("Decision grid date/timezone mismatch")
    cal = xc.get_calendar("XNAS")
    opened, closed = cal.session_open(day), cal.session_close(day)
    expected = pd.date_range(opened + pd.Timedelta(seconds=1), closed - pd.Timedelta(seconds=1), freq="s")
    if not frame.index.equals(expected):
        raise ValueError(f"Session grid mismatch: {day}")
    audit = {"date": day, "decision_seconds": len(frame)}
    for symbol in ["nvda", "crwv"]:
        valid = frame[f"{symbol}_mid"].notna()
        available = frame[f"{symbol}_quote_available"]
        bad_clock = valid & available.gt(frame.index)
        bad_quote = valid & (
            frame[f"{symbol}_bid"].le(0)
            | frame[f"{symbol}_ask"].lt(frame[f"{symbol}_bid"])
            | frame[f"{symbol}_quote_age_ms"].gt(2000)
            | ~frame[f"{symbol}_quote_valid"].eq(True)
        )
        if bad_clock.any() or bad_quote.any():
            raise ValueError(f"Noncausal/invalid cached quotes: {day} {symbol}")
        audit[symbol + "_valid_quote_fraction"] = float(valid.mean())
        audit[symbol + "_volume"] = float(frame[symbol + "_volume"].sum())
    return audit


def validate_events(events: pd.DataFrame) -> dict:
    if events.ts_event.isna().any() or events.ts_recv.isna().any():
        raise ValueError("Missing event/capture clock")
    valid = events.quote_valid
    quotes = events.loc[valid]
    if ((quotes.bid <= 0) | (quotes.ask < quotes.bid) | (quotes.bid_size < 0) | (quotes.ask_size < 0)).any():
        raise ValueError("Invalid normalized event quote")
    return {"event_records": len(events), "valid_event_quotes": int(valid.sum())}


def scenarios(config: dict) -> dict[str, Execution]:
    ex = Execution(**config["execution"])
    return {
        "ioc_100ms": replace(ex, latency_ms=100),
        "ioc_500ms": ex,
        "ioc_1000ms": replace(ex, latency_ms=1000),
        "double_cost": replace(ex, fee_per_share=2 * ex.fee_per_share, minimum_order_fee=2 * ex.minimum_order_fee, slippage_bps=2 * ex.slippage_bps),
        "baseline_500ms": ex,
    }


def replay_day(task: tuple) -> tuple[list, list, dict, list, list]:
    day, path, config = task
    path = Path(path)
    frame = read_frame(path)
    audit = validate_frame(frame, day)
    events_path = path.parents[1] / "events" / day / "NVDA.parquet"
    events = pd.read_parquet(events_path, columns=EVENT_COLUMNS)
    audit.update(validate_events(events))
    audit["feature_sha256"] = sha256(path.read_bytes()).hexdigest()
    audit["event_file_bytes"] = events_path.stat().st_size
    audit["manifest_sha256"] = sha256((path.parents[1] / "manifest.json").read_bytes()).hexdigest()
    cfg = OpeningRangeConfig(**config["strategy"])
    strategy = OpeningRangeAcceptance(cfg)
    risk = Risk(**config["risk"])
    target = strategy.execution_frame(frame)
    signals, signal_audit = strategy.generate(frame, risk.liquidation_seconds)
    baseline, _ = OpeningRangeAcceptance(replace(cfg, acceptance_minutes=0)).generate(frame, risk.liquidation_seconds)
    quotes = {latency: arrival_ioc(events, frame.index, replace(Execution(**config["execution"]), latency_ms=latency)) for latency in [100, 500, 1000]}
    daily, trades, traces, causal_checks = [], [], [], []
    for label, execution in scenarios(config).items():
        side = baseline if label == "baseline_500ms" else signals
        trace = []
        closed_trades, info = simulate(target, quotes[execution.latency_ms], side, day, cfg.horizon_seconds, execution, risk, signal_exits=False, direction_only=True, trace=trace)
        if info["unresolved_shares"]:
            raise ValueError(f"Unresolved EOD inventory: {day} {label}")
        for trade in closed_trades:
            trade.pop("expected_edge_bps", None)
            trade["fill_gross_pnl"] = trade["side"] * trade["shares"] * (trade["exit_price"] - trade["price"])
            trade["scenario"] = label
            q = quotes[execution.latency_ms]
            for prefix, ts in [("entry", trade["decision_ns"]), ("exit", trade["exit_decision_ns"])]:
                point = pd.Timestamp(ts, unit="ns", tz="UTC")
                row = q.loc[point]
                assert row.quote_observed <= row.arrival
                assert row.arrival - row.ts_event <= pd.Timedelta(milliseconds=execution.max_age_ms)
                causal_checks.append(dict(date=day, scenario=label, leg=prefix, causal=True))
            assert trade["fill_ns"] >= trade["decision_ns"] + execution.latency_ms * 1_000_000
            assert trade["exit_fill_ns"] < frame.index[-1].value + 1_000_000_000
            trades.append(trade)
        daily.append({**info, "scenario": label, "signals": int(side.notna().sum())})
        traces.extend({**r, "date": day, "scenario": label} for r in trace)
    return daily, trades, {**audit, **signal_audit}, traces, causal_checks


def reconcile(trades: pd.DataFrame, daily: pd.DataFrame, config: dict) -> dict:
    reference = pd.read_csv(config["archive"]["trades"])
    comparisons = []
    fields = ["price", "exit_price", "gross_pnl", "net_pnl", "fees", "borrow_cost", "spread_cost", "slippage", "entry_rv"]
    clocks = ["decision_ns", "fill_ns", "exit_decision_ns", "exit_fill_ns", "shares", "side"]
    for case, rows in trades.groupby("scenario"):
        name = config["archive"]["baseline"] if case == "baseline_500ms" else config["archive"]["candidate"]
        scenario = "ioc_500ms" if case == "baseline_500ms" else case
        old = reference.loc[reference.recipe.eq(name) & reference.scenario.eq(scenario)]
        old = old.loc[old.date.isin(daily.date)].sort_values("date").reset_index(drop=True)
        new = rows.sort_values("date").reset_index(drop=True)
        if len(old) != len(new) or not old.date.equals(new.date):
            raise AssertionError(f"Trade membership differs from archive: {case}")
        for field in clocks:
            if not np.array_equal(old[field].to_numpy(), new[field].to_numpy()):
                raise AssertionError(f"Archived exact integer field mismatch {case}/{field}")
        delta = max(float(np.max(np.abs(old[f].to_numpy() - new[f].to_numpy()))) for f in fields)
        if delta > 1e-8:
            raise AssertionError(f"Archived numerical mismatch: {case}: {delta}")
        comparisons.append(dict(scenario=case, trades=len(new), max_numeric_error=delta, exact_clocks=True))
    if not daily.unresolved_shares.eq(0).all():
        raise AssertionError("Unliquidated inventory")
    for case, rows in trades.groupby("scenario"):
        measured = rows.groupby("date").net_pnl.sum()
        ledger = daily.loc[daily.scenario.eq(case)].set_index("date").net_pnl
        assert np.allclose(measured.reindex(ledger.index, fill_value=0), ledger, atol=1e-8)
    residual = trades.gross_pnl - trades.spread_cost - trades.slippage - trades.fees - trades.borrow_cost - trades.net_pnl
    assert residual.abs().max() < 1e-8
    return dict(status="passed", cases=comparisons, max_accounting_residual=float(residual.abs().max()), eod_inventory_zero=True, strategy_retuned=False)


def cash_ledger(trades: pd.DataFrame, capital: float) -> pd.DataFrame:
    records = []
    for (case, day), group in trades.groupby(["scenario", "date"]):
        cash, inventory = capital, 0
        for t in group.sort_values("fill_ns").itertuples():
            entry_fee = t.fee
            cash -= t.side * t.shares * t.price + entry_fee
            inventory += t.side * t.shares
            records.append(dict(scenario=case, date=day, timestamp_ns=t.fill_ns, order="entry", cash=cash, inventory=inventory))
            cash += t.side * t.shares * t.exit_price - (t.fees - entry_fee) - t.borrow_cost
            inventory -= t.side * t.shares
            records.append(dict(scenario=case, date=day, timestamp_ns=t.exit_fill_ns, order="exit", cash=cash, inventory=inventory))
        assert inventory == 0
        assert np.isclose(cash - capital, group.net_pnl.sum(), atol=1e-8)
    return pd.DataFrame(records)


def metrics(daily: pd.DataFrame, trades: pd.DataFrame, capital: float, seed: int) -> pd.DataFrame:
    rows = []
    for case, group in daily.groupby("scenario"):
        partitions = [("all", group), ("development", group.loc[group.date < "2026-08-01"]), ("examined_validation", group.loc[group.date >= "2026-08-01"])] + list(group.groupby(group.date.str[:7]))
        for period, days in partitions:
            selected = trades.loc[trades.scenario.eq(case) & trades.date.isin(days.date)]
            if days.empty:
                continue
            lo, hi = block_interval(days.sort_values("date").net_pnl.to_numpy(), seed)
            m = summary(days.sort_values("date"), selected, capital)
            m["fill_gross_pnl"] = float(selected.fill_gross_pnl.sum())
            m["borrow_cost"] = float(selected.borrow_cost.sum())
            m["ci_daily_low"], m["ci_daily_high"] = lo, hi
            m["exposure_fraction"] = float(selected.holding_seconds.sum() / (len(days) * 23399))
            rows.append(dict(scenario=case, period=period, **m))
    return pd.DataFrame(rows)


def run(config_path: Path, output: Path, workers: int = 2) -> None:
    config = json.loads(config_path.read_text())
    paths = discover(config)
    output.mkdir(parents=True, exist_ok=True)
    private, tables = output / "private", output / "tables"
    private.mkdir(exist_ok=True)
    tables.mkdir(exist_ok=True)
    tasks = [(day, str(path), config) for day, path in paths.items()]
    with ProcessPoolExecutor(max_workers=min(workers, 2)) as pool:
        bundles = list(pool.map(replay_day, tasks, chunksize=1))
    daily = pd.DataFrame([r for bundle in bundles for r in bundle[0]])
    trades = pd.DataFrame([r for bundle in bundles for r in bundle[1]])
    coverage = pd.DataFrame([bundle[2] for bundle in bundles])
    pd.DataFrame([r for bundle in bundles for r in bundle[3]]).to_parquet(private / "orders.parquet", index=False)
    pd.DataFrame([r for bundle in bundles for r in bundle[4]]).to_csv(private / "causal_execution_checks.csv", index=False)
    for name, frame in [("daily", daily), ("trades", trades), ("coverage", coverage), ("cash_inventory", cash_ledger(trades, config["risk"]["capital"]))]:
        frame.to_csv(private / f"{name}.csv", index=False)
    check = reconcile(trades, daily, config)
    (output / "reconciliation.json").write_text(json.dumps(check, indent=2))
    result = metrics(daily, trades, config["risk"]["capital"], config["seed"])
    result.to_csv(tables / "performance.csv", index=False)
    primary = trades.loc[trades.scenario.eq("ioc_500ms")]
    primary.groupby("side").agg(trades=("net_pnl", "size"), net_pnl=("net_pnl", "sum"), win_rate=("net_pnl", lambda x: (x > 0).mean()), mean_holding_seconds=("holding_seconds", "mean"), mean_entry_notional=("price", lambda x: float((x * primary.loc[x.index, "shares"]).mean()))).to_csv(tables / "direction.csv")
    provenance = dict(config=config, config_sha256=sha256(config_path.read_bytes()).hexdigest(), python=platform.python_version(), versions={n: version(n) for n in ["numpy", "pandas", "pyarrow", "scipy", "matplotlib", "pytest", "ruff", "nbclient", "nbformat", "databento", "exchange-calendars"]}, source_sha256={str(p): sha256(p.read_bytes()).hexdigest() for p in sorted(Path("src").rglob("*.py"))}, sessions=list(paths))
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2))
    print(f"Replayed {len(paths)} real sessions; archive reconciliation passed.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/final_strategy.json"))
    parser.add_argument("--output", type=Path, default=Path("results/final"))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    run(args.config, args.output, args.workers)


if __name__ == "__main__":
    main()
