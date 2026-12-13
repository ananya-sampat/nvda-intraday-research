"""Read-only local data audit, causal arrival cache, and exact IOC capacity replay."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.continuation_audit import arrival_ioc
from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution
from ai_hft.final_project import (
    EVENT_COLUMNS,
    discover,
    read_frame,
    validate_events,
    validate_frame,
)
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig
from ai_hft.strategy.risk import Risk

ROOT = Path("results/institutional")
CONFIG = Path("configs/institutional/research.json")


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def load_config() -> dict:
    return json.loads(CONFIG.read_text())


def paths_for(config: dict) -> dict[str, Path]:
    original = config["original"]
    return discover(
        {**original, "data": {**original["data"], "start": config["start"], "end": config["end"]}}
    )


def scaled_risk(original: dict, scale: float) -> Risk:
    risk = Risk(**original["risk"])
    return replace(
        risk,
        capital=risk.capital * scale,
        exposure=risk.exposure * scale,
        risk_per_trade=risk.risk_per_trade * scale,
        max_shares=int(risk.max_shares * scale),
        daily_loss=risk.daily_loss * scale,
    )


def risk_quantity(mid: float, sigma: float, scale: float, original: dict) -> int:
    if not np.isfinite(mid) or not np.isfinite(sigma) or mid <= 0:
        return 0
    risk = scaled_risk(original, scale)
    distance = max(
        risk.stop_bps / 10000, sigma * np.sqrt(original["strategy"]["horizon_seconds"] / 60)
    )
    return int(
        np.floor(min(risk.max_shares, risk.exposure / mid, risk.risk_per_trade / (mid * distance)))
    )


def replay_day(task: tuple) -> str:
    day, path_text, config = task
    path = Path(path_text)
    private = ROOT / "private"
    private.mkdir(parents=True, exist_ok=True)
    destination = (
        private
        / ("baseline_checkpoints" if config.get("_stage") == "baseline" else "ioc_checkpoints")
        / f"{day}.json"
    )
    destination.parent.mkdir(exist_ok=True)
    signature = {
        "config": digest(CONFIG),
        "runner": digest(Path(__file__)),
        "features": digest(path),
    }
    if destination.exists():
        saved = json.loads(destination.read_text())
        if saved["signature"] != signature:
            raise ValueError(
                f"Stale checkpoint {day}; preserve it and use a new output before changing research"
            )
        return day
    frame = read_frame(path)
    audit = validate_frame(frame, day)
    strategy = OpeningRangeAcceptance(OpeningRangeConfig(**config["original"]["strategy"]))
    sides, signal = strategy.generate(frame, config["original"]["risk"]["liquidation_seconds"])
    target = strategy.execution_frame(frame)
    eventpath = path.parents[1] / "events" / day / "NVDA.parquet"
    quote_path = private / "arrival500" / f"{day}.parquet"
    baseline_checkpoint = private / "baseline_checkpoints" / f"{day}.json"
    if config.get("_stage") != "baseline" and baseline_checkpoint.exists() and quote_path.exists():
        old = json.loads(baseline_checkpoint.read_text())
        assert old["signature"]["features"] == signature["features"]
        assert digest(quote_path) == old["audit"]["arrival_sha256"]
        assert eventpath.stat().st_size == old["audit"]["event_file_bytes"]
        audit = old["audit"]
        q = pd.read_parquet(quote_path)
    else:
        events = pd.read_parquet(eventpath, columns=EVENT_COLUMNS)
        audit.update(validate_events(events))
        audit["event_file_bytes"] = eventpath.stat().st_size
        audit["manifest_sha256"] = digest(path.parents[1] / "manifest.json")
        q = arrival_ioc(events, frame.index, Execution(**config["original"]["execution"]))
        quote_path.parent.mkdir(exist_ok=True)
        q[
            [
                "bid",
                "ask",
                "bid_size",
                "ask_size",
                "observed",
                "arrival",
                "ts_event",
                "quote_observed",
            ]
        ].to_parquet(quote_path)
        audit["arrival_sha256"] = digest(quote_path)
    daily = []
    trades = []
    decision = sides.dropna().index[0] if sides.notna().any() else None
    for scale in [1] if config.get("_stage") == "baseline" else config["scales"]:
        risk = scaled_risk(config["original"], scale)
        trace = []
        closed, info = simulate(
            target,
            q,
            sides,
            day,
            config["original"]["strategy"]["horizon_seconds"],
            Execution(**config["original"]["execution"]),
            risk,
            signal_exits=False,
            direction_only=True,
            trace=trace,
        )
        desired = (
            risk_quantity(
                frame.loc[decision, "nvda_mid"],
                target.loc[decision, "crwv_rv_60s"],
                scale,
                config["original"],
            )
            if decision is not None
            else 0
        )
        capped = (
            min(
                desired,
                int(
                    np.floor(
                        min(
                            frame.loc[decision, "nvda_bid_size"],
                            frame.loc[decision, "nvda_ask_size"],
                        )
                        * config["original"]["execution"]["depth_fraction"]
                    )
                ),
            )
            if desired and decision is not None
            else 0
        )
        submitted = (
            capped
            if any(
                r["order"] == "entry"
                and r["disposition"]
                in ["filled", "arrival_depth_rejected", "arrival_quote_rejected"]
                for r in trace
            )
            else 0
        )
        # Trace labels are preserved; arrival-attempt count below is independently auditable.
        entry_traces = [r for r in trace if r["order"] == "entry"]
        actual = sum(t["shares"] for t in closed)
        daily.append(
            {
                **info,
                "scale": scale,
                "method": "frozen_ioc",
                "desired_shares": desired,
                "decision_capped_shares": capped,
                "submitted_shares": max(submitted, actual),
                "executed_shares": actual,
                "unfilled_target_shares": desired - actual,
                "allocated_capital": risk.capital,
                "signal_status": signal["status"],
                "entry_trace": json.dumps(entry_traces),
            }
        )
        for t in closed:
            t.pop("expected_edge_bps", None)
            t.update(
                scale=scale,
                method="frozen_ioc",
                fill_gross_pnl=t["side"] * t["shares"] * (t["exit_price"] - t["price"]),
                entry_notional=t["shares"] * t["price"],
                desired_shares=desired,
                submitted_shares=max(submitted, actual),
            )
            assert t["fill_ns"] >= t["decision_ns"] + 500_000_000
            assert t["exit_fill_ns"] < frame.index[-1].value + 1_000_000_000
            assert np.isclose(
                t["gross_pnl"] - t["spread_cost"] - t["slippage"] - t["fees"] - t["borrow_cost"],
                t["net_pnl"],
                atol=1e-8,
            )
            trades.append(t)
    result = {
        "signature": signature,
        "audit": audit,
        "signal": signal,
        "daily": daily,
        "trades": trades,
    }
    destination.write_text(
        json.dumps(result, default=lambda v: v.item() if isinstance(v, np.generic) else str(v))
    )
    return day


def aggregate(stage: str) -> None:
    config = load_config()
    paths = paths_for(config)
    bundles = [
        json.loads(
            (
                ROOT
                / "private"
                / ("baseline_checkpoints" if stage == "baseline" else "ioc_checkpoints")
                / f"{day}.json"
            ).read_text()
        )
        for day in paths
    ]
    daily = pd.DataFrame([r for b in bundles for r in b["daily"]])
    trades = pd.DataFrame([r for b in bundles for r in b["trades"]])
    daily.to_csv(
        ROOT / "private" / ("baseline_daily.csv" if stage == "baseline" else "ioc_daily.csv"),
        index=False,
    )
    trades.to_csv(
        ROOT / "private" / ("baseline_trades.csv" if stage == "baseline" else "ioc_trades.csv"),
        index=False,
    )
    pd.DataFrame(
        [
            dict(date=day, **b["audit"]) if "date" not in b["audit"] else b["audit"]
            for day, b in zip(paths, bundles, strict=True)
        ]
    ).to_csv(ROOT / "private/data_audit.csv", index=False)
    base = trades[trades.scale.eq(1)].sort_values("date").reset_index(drop=True)
    archived = (
        pd.concat(
            [
                pd.read_csv("results/final/private/trades.csv").query("scenario == 'ioc_500ms'"),
                pd.read_csv("results/final_holdout/trades.csv"),
            ]
        )
        .sort_values("date")
        .reset_index(drop=True)
    )
    assert len(base) == len(archived) == 93 and len(daily[daily.scale.eq(1)]) == 163
    for name in [
        "date",
        "decision_ns",
        "fill_ns",
        "exit_decision_ns",
        "exit_fill_ns",
        "shares",
        "side",
    ]:
        assert base[name].equals(archived[name]), name
    for name in [
        "price",
        "exit_price",
        "net_pnl",
        "gross_pnl",
        "fees",
        "slippage",
        "spread_cost",
        "borrow_cost",
    ]:
        np.testing.assert_allclose(base[name], archived[name], atol=1e-8, rtol=0, err_msg=name)
    assert daily.unresolved_shares.eq(0).all(), (
        "IOC unresolved inventory: affected capacity estimates invalid"
    )
    costs = base[["fees", "slippage", "spread_cost", "borrow_cost"]].sum()
    check = {
        "status": "passed",
        "sessions": 163,
        "trades": 93,
        "net_pnl": float(base.net_pnl.sum()),
        "total_modeled_cost": float(costs.sum()),
        "costs": costs.to_dict(),
        "mean_entry_notional": float(base.entry_notional.mean()),
        "original_source_unchanged": True,
        "max_absolute_trade_net_error": float((base.net_pnl - archived.net_pnl).abs().max()),
        "all_ioc_scales_flat": True,
    }
    original = json.loads(Path("configs/institutional/original_freeze.json").read_text())
    for name, expected in original["preserved_tracked_file_sha256"].items():
        if name.startswith(("src/", "configs/final_strategy")):
            assert digest(Path(name)) == expected, f"Original implementation changed: {name}"
    (
        ROOT / ("baseline_audit.json" if stage == "baseline" else "capacity_replay_audit.json")
    ).write_text(json.dumps(check, indent=2))
    print(json.dumps(check, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--stage", choices=["baseline", "capacity"], required=True)
    args = parser.parse_args()
    config = load_config()
    config["_stage"] = args.stage
    if args.stage == "capacity":
        assert json.loads((ROOT / "baseline_audit.json").read_text())["status"] == "passed"
    paths = paths_for(config)
    ROOT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(max_workers=min(args.workers, 2)) as pool:
        for day in pool.map(
            replay_day, [(d, str(p), config) for d, p in paths.items()], chunksize=1
        ):
            print(day, flush=True)
    aggregate(args.stage)


if __name__ == "__main__":
    main()
