"""Reproduce and audit the frozen continuation validation without changing its rules."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.continuation_audit import arrival_ioc, decompose
from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.research import VALID, data_provenance, partitions, summarize
from ai_hft.strategy.continuation import features, session_eligible, signal
from ai_hft.strategy.risk import Risk

BOOK = [
    "ts_event",
    "ts_recv",
    "available",
    "action",
    "quote_valid",
    "bid",
    "ask",
    "bid_size",
    "ask_size",
]


def verify_inputs(events, frame, symbol, opened, close):
    """Independently rebuild the available BBO and the exact CRWV trade buckets."""
    t = events
    for timestamp in ("ts_event", "ts_recv"):
        assert (t["available"].ge(t[timestamp]) | t[timestamp].isna()).all()
    t = t.loc[
        t["available"].ge(opened)
        & t["available"].lt(close)
        & t["ts_event"].ge(opened)
        & t["ts_event"].lt(close)
    ]
    columns = ["available", "ts_event", "bid", "ask", "bid_size", "ask_size", "quote_valid"]
    book = t.loc[t["action"].isin(["A", "C", "M", "R"]) | ~t["quote_valid"], columns]
    aligned = pd.merge_asof(
        pd.DataFrame({"decision": frame.index}), book, left_on="decision", right_on="available"
    ).set_index("decision")
    age = aligned.index.to_series() - aligned["ts_event"]
    good = aligned["quote_valid"].eq(True) & age.le(pd.Timedelta(seconds=2))
    mid = ((aligned["bid"] + aligned["ask"]) / 2).where(good)
    for name, result in (
        ("mid", mid),
        ("bid_size", aligned["bid_size"].where(good)),
        ("ask_size", aligned["ask_size"].where(good)),
        ("quote_available", aligned["available"]),
    ):
        pd.testing.assert_series_equal(
            result, frame[f"{symbol}_{name}"], check_names=False, check_dtype=False
        )
    if symbol == "crwv":
        trade = t.loc[
            t["action"].eq("T") & t["size"].gt(0) & (t["flags"].astype("int64") & (8 | 32)).eq(0)
        ]
        bucket = trade["available"].dt.ceil("s").clip(lower=frame.index[0])
        for name, size in (
            ("volume", trade["size"]),
            ("buy_volume", trade["size"].where(trade["side"].eq("B"), 0)),
            ("sell_volume", trade["size"].where(trade["side"].eq("A"), 0)),
        ):
            actual = size.groupby(bucket).sum().reindex(frame.index, fill_value=0)
            np.testing.assert_array_equal(actual.to_numpy(), frame[f"crwv_{name}"].to_numpy())
    return int(good.sum())


def verify_fills(trades, quotes, execution, close, *, ioc=False):
    """Check both sides against actual grid events, age, latency and displayed participation."""
    for trip in trades:
        for prefix, side in (("", trip["side"]), ("exit_", -trip["side"])):
            decision = pd.Timestamp(trip[prefix + "decision_ns"], tz="UTC")
            q = quotes.loc[decision]
            filled = trip[prefix + "fill_ns"]
            assert q["arrival"].value <= filled < close.value
            assert filled == q["observed"].value
            book_time = q["quote_observed"] if ioc else q["observed"]
            assert book_time <= q["arrival"] if ioc else book_time >= q["arrival"]
            assert (q["observed"] - q["ts_event"]).total_seconds() <= execution.max_age_ms / 1000
            name = "ask" if side > 0 else "bid"
            assert trip["shares"] <= q[name + "_size"] * execution.depth_fraction
            expected = q[name] * (1 + side * execution.slippage_bps / 10_000)
            assert np.isclose(trip[prefix + "price"], expected, atol=1e-10, rtol=0)


def reproduce(out):
    original = Path("results/backtests/continuation")
    freeze = json.loads((original / "freeze.json").read_text())
    archived = json.loads((original / "validation" / "run.json").read_text())
    paths = partitions(Path("data/processed/research"), *VALID)
    assert data_provenance(paths) == archived["validation"]
    key = freeze["candidate"]
    rule, horizon = key.rsplit("_", 1)
    horizon = int(horizon)
    risk = Risk(**freeze["risk"])
    settings = {name: Execution(**params) for name, params in freeze["scenarios"].items()}
    settings.update(
        ioc_100=settings["latency_100"],
        ioc_500=settings["latency_500"],
        ioc_double=settings["double_cost"],
    )
    daily, trades, attempts, inputs = [], [], [], []
    for day, path in paths.items():
        frame = pd.read_parquet(path)
        event_dir = path.parents[1] / "events" / day
        crwv = pd.read_parquet(event_dir / "CRWV.parquet", columns=[*BOOK, "size", "side", "flags"])
        nvda = pd.read_parquet(event_dir / "NVDA.parquet", columns=BOOK)
        opened = frame.index[0] - pd.Timedelta(seconds=1)
        close = frame.index[-1] + pd.Timedelta(seconds=1)
        c = verify_inputs(crwv, frame, "crwv", opened, close)
        n = verify_inputs(nvda, frame, "nvda", opened, close)
        del nvda
        diag = features(frame)
        full = session_eligible(
            signal(diag, rule), frame.index[-1], horizon, risk.liquidation_seconds
        )
        confirmed = session_eligible(
            signal(diag, rule, nvda=True), frame.index[-1], horizon, risk.liquidation_seconds
        )
        count = 0
        for time in full.dropna().index:
            prefix = features(frame.loc[:time])
            pd.testing.assert_series_equal(prefix.loc[time], diag.loc[time], check_exact=False)
            assert signal(prefix, rule).loc[time] == full.loc[time]
            if pd.notna(confirmed.loc[time]):
                assert signal(prefix, rule, nvda=True).loc[time] == confirmed.loc[time]
            count += 1
        inputs.append(
            {
                "date": day,
                "crwv_valid_seconds": c,
                "nvda_valid_seconds": n,
                "prefix_checks": count,
                "confirmed_signals": int(confirmed.notna().sum()),
            }
        )
        frame["crwv_rv_60s"] = diag["sizing_volatility"].reindex(frame.index, method="ffill")
        grids = {}
        for scenario, execution in settings.items():
            cache = (scenario.startswith("ioc_"), execution.latency_ms)
            if cache not in grids:
                grids[cache] = (
                    arrival_ioc(crwv, frame.index, execution)
                    if cache[0]
                    else quote_grid(crwv, frame.index, close, execution)
                )
            q = grids[cache]
            for recipe, direction in ((key, full), (key + "_nvda", confirmed)):
                projected = (direction * diag["impulse"].abs() * 2500).reindex(frame.index)
                trace = []
                fills, info = simulate(
                    frame,
                    q,
                    projected,
                    day,
                    horizon,
                    execution,
                    risk,
                    signal_exits=False,
                    candidate=direction.notna().reindex(frame.index, fill_value=False),
                    trace=trace,
                )
                verify_fills(fills, q, execution, close, ioc=cache[0])
                tags = {"recipe": recipe, "scenario": scenario}
                daily.append({**tags, **info})
                trades.extend({**tags, **x} for x in fills)
                attempts.extend({**tags, "date": day, **x} for x in trace)
        print(f"audited={day} local={count} with_nvda={confirmed.notna().sum()}", flush=True)
    actual = pd.DataFrame(trades)
    sessions = pd.DataFrame(daily)
    traces = pd.DataFrame(attempts)
    traces["fill_ns"] = pd.array([row.get("fill_ns") for row in attempts], dtype="Int64")
    archived_trades = pd.read_csv(original / "validation" / "trades.csv")
    baseline_names = list(freeze["scenarios"])
    main = actual.loc[actual["scenario"].isin(baseline_names)]
    comparable = archived_trades.loc[archived_trades["recipe"].isin([key, key + "_nvda"])]
    match = main.merge(
        comparable, on=["recipe", "scenario", "date", "decision_ns", "side"], validate="one_to_one"
    )
    assert len(match) == len(main) == len(comparable)
    for field in ("fill_ns", "exit_decision_ns", "exit_fill_ns", "shares", "exit_reason"):
        np.testing.assert_array_equal(match[field + "_x"], match[field + "_y"])
    np.testing.assert_allclose(match["net_pnl_x"], match["net_pnl_y"], atol=1e-9, rtol=0)
    original_days = pd.read_csv(original / "validation" / "daily.csv")
    paired = sessions.merge(original_days, on=["recipe", "scenario", "date"], validate="one_to_one")
    for col in ("entries", "rejected_orders", "unresolved_shares", "net_pnl"):
        np.testing.assert_allclose(paired[f"{col}_x"], paired[f"{col}_y"], atol=1e-9, rtol=0)

    target = actual.loc[actual["recipe"].eq(key + "_nvda")]
    matched = decompose(
        target.query('scenario == "latency_100"'), target.query('scenario == "latency_500"')
    )
    fields = ["entry_price_effect", "exit_price_effect", "size_fee_effect", "unmatched_effect"]
    np.testing.assert_allclose(
        matched[fields].fillna(0).sum(axis=1), matched["net_delta"], atol=1e-9, rtol=0
    )
    blocked = traces.loc[traces["recipe"].eq(key + "_nvda") & traces["order"].eq("entry")]
    for scenario, col in (("latency_100", "fast"), ("latency_500", "slow")):
        notes = blocked.loc[
            blocked["scenario"].eq(scenario), ["date", "decision_ns", "disposition"]
        ]
        matched = matched.merge(
            notes.rename(columns={"disposition": f"status_{col}"}),
            on=["date", "decision_ns"],
            how="left",
            validate="one_to_one",
        )
    for name, table in (
        ("inputs", pd.DataFrame(inputs)),
        ("trade-matches", matched),
        ("trades", actual),
        ("daily", sessions),
        ("order-traces", traces),
        ("metrics", summarize(sessions, actual, risk.capital)),
    ):
        table.to_csv(out / f"{name}.csv", index=False)
    (out / "run.json").write_text(
        json.dumps(
            {
                "original": str(original),
                "original_inputs_verified": True,
                "candidate": key + "_nvda",
                "validation_sessions": list(paths),
                "scenarios": list(settings),
                "verified_fill_pairs": len(main),
            },
            indent=2,
        )
        + "\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/backtests/continuation-audit"))
    destination = parser.parse_args().output
    destination.mkdir(parents=True, exist_ok=False)
    reproduce(destination)


if __name__ == "__main__":
    main()
