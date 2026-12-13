"""Replay NVDA parent orders once per distinct opportunity, size and execution contract."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.alpha.features import CFG, CONFIG, PRIVATE, stage_cache, store_day
from ai_hft.liquidity import router
from ai_hft.liquidity.analysis import audit_fills, impact_unit
from ai_hft.liquidity.tape import NS, file_signature, inputs, tape_window, tasks

ARCHIVE = Path("results/liquidity/private/daily_analysis.parquet")
FORECAST = Path("results/institutional/private/lagged_forecasts.csv")
COLUMNS = [
    "arrival",
    "decision",
    "observed",
    "signed_entry_qty",
    "mid",
    "price",
    "inventory",
    "commission",
]
BASE = router.Policy("event_front")
ARCHIVE_NAMES = {
    100000: "target_100k",
    500000: "target_500k",
    1000000: "target_1000k",
    2000000: "event_front",
}
STRESS = {
    "latency1000": ("event_1000ms", {"latency_ms": 1000}),
    "persistent": ("event_persistent", {"replenish": 0.0}),
    "exit_paced": ("exit_pov10", {"exit_pov": 0.10}),
}


def opportunities(row):
    if row.kind in {"orb", "failure"}:
        return [(row.kind, int(row.side))]
    result = []
    trend = np.sign(row.trailing_move)
    if trend and trend * row.peer_move > 0 and trend * row.ofi > 0:
        result.append(("pm_sync", int(trend)))
    flow = np.sign(row.ofi)
    if flow and flow * row.move5 <= 0 and flow * row.refill < 0:
        result.append(("pm_absorb", int(-flow)))
    return result


def scenarios():
    for size in CFG["sizes"]:
        yield "base", size, replace(BASE, target=size), ARCHIVE_NAMES.get(size)
    for name, (archive, params) in STRESS.items():
        yield name, 2000000, replace(BASE, **params), archive


def jobs_for_replay():
    archive = pd.read_parquet(ARCHIVE)
    forecast = pd.read_csv(FORECAST).set_index("date")
    signature = file_signature(
        __file__,
        router.__file__,
        CONFIG,
        ARCHIVE,
        FORECAST,
        "src/ai_hft/liquidity/analysis.py",
        "src/ai_hft/liquidity/tape.py",
        "src/ai_hft/institutional/execution.py",
    )
    rows = []
    for day, path in tasks():
        fp = PRIVATE / "features_v2" / f"{day}.parquet"
        if not fp.exists():
            raise FileNotFoundError(f"Run the signed features stage first: {fp}")
        rows.append(
            (
                day,
                path,
                archive[archive.date.eq(day)].set_index("name"),
                forecast.loc[day],
                signature,
            )
        )
    return rows


def simulate_window(ep, frame, signal, risk, direction, contract, end, forecasts):
    book, tr = tape_window(ep, signal - 10 * NS, end)
    volume = tr[0], np.r_[0, np.cumsum(tr[1], dtype=np.int64)]
    changes = book["t"][
        np.r_[
            True,
            np.logical_or.reduce(
                [np.diff(book[c]) != 0 for c in ("bid", "ask", "bid_size", "ask_size", "valid")]
            ),
        ]
    ]
    retired = router.removals(book)
    bars = (frame.index.as_unit("ns").asi8, frame.nvda_mid.to_numpy())
    close = int(bars[0][-1] + NS)
    projections = {}
    results = []
    for name, size, p, _ in contract:
        key = (p.latency_ms, p.step_ms)
        if key not in projections:
            projections[key] = router.project(book, volume, p, signal, end, changes, retired)
        row, fill = router.simulate(
            book, volume, projections[key], bars, p, signal, direction, risk, close
        )
        if row["unresolved"]:
            return None
        f = pd.DataFrame(fill, columns=COLUMNS)
        audit_fills(f, row, p)
        unit = impact_unit(f, forecasts.venue_volume_forecast, forecasts.daily_rv_forecast)
        results.append((name, size, {**row, "impact_unit": unit, "rth_seconds": len(frame) + 1}))
    return results


def replay(job):
    day, path, arch, fc, signature = job
    fp = PRIVATE / "features_v2" / f"{day}.parquet"
    ep, _, _ = inputs(day, path)
    sig = [signature, file_signature(fp, path), ep.stat().st_size, ep.stat().st_mtime_ns]
    out, done = stage_cache("execution", day, sig)
    if done:
        return
    f = pd.read_parquet(fp)
    bars = pd.read_parquet(path, columns=["nvda_mid"])
    rows = []
    base = arch.loc["event_front"]
    orb = f.query("symbol=='NVDA' and kind=='orb'")
    if len(orb) != int(base.signal):
        raise ValueError(f"Frozen signal membership mismatch on {day}")
    if len(orb):
        assert int(orb.iloc[0].decision_ns) == int(base.signal_ns) and base.side == orb.iloc[0].side
    for row in f.query("symbol=='NVDA'").itertuples():
        for family, direction in opportunities(row):
            fresh = []
            for name, size, policy, source in scenarios():
                if family == "orb" and source:
                    prior = arch.loc[source].to_dict()
                    rows.append(
                        {
                            **prior,
                            "family": family,
                            "size": size,
                            "contract": name,
                            "origin": "archive",
                        }
                    )
                else:
                    fresh.append((name, size, policy, source))
            close = int(bars.index[-1].value + NS)
            signal = int(row.decision_ns)
            end = min(close, signal + 3600 * NS)
            res = simulate_window(ep, bars, signal, row.risk_qty, direction, fresh, end, fc)
            if res is None and end < close:
                res = simulate_window(ep, bars, signal, row.risk_qty, direction, fresh, close, fc)
            if res is None:
                raise ValueError(f"Unliquidated execution on {day} for {family}")
            for name, size, summary in res:
                rows.append(
                    {
                        **summary,
                        "date": day,
                        "family": family,
                        "size": size,
                        "contract": name,
                        "origin": "replay",
                    }
                )
    store_day(out, pd.DataFrame(rows), sig)
