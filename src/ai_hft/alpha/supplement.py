"""Post-screen clock controls and liquidity stresses using the unchanged event simulator."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.alpha import execution, features
from ai_hft.alpha.execution import BASE, COLUMNS, STRESS, scenarios, simulate_window
from ai_hft.alpha.features import (
    COLS,
    PRIVATE,
    SYMBOLS,
    decision_features,
    labels,
    stage_cache,
    store_day,
)
from ai_hft.liquidity import router
from ai_hft.liquidity.analysis import audit_fills, impact_unit
from ai_hft.liquidity.tape import NS, file_signature, inputs, tape_window

FOLLOWUP = Path("configs/alpha/followup.json")
SPEC = json.loads(FOLLOWUP.read_text())
CLOCKS = ("clock_trend", "clock_against")


def clock_features(day, frame):
    """Thirty-minute momentum, oriented at each available anchor before joining labels."""
    rows = []
    # The scheduled tests use queue displacement only. No event OFI or peer gate is needed.
    empty = dict.fromkeys(
        [
            "ofi",
            "ofi_60",
            "refill",
            "inferred_pressure",
            "inferred_coverage",
            "updates_s",
            "event_max_ns",
        ],
        np.nan,
    )
    for symbol in SYMBOLS:
        k = symbol.lower()
        price = frame[k + "_mid"].where(
            frame[k + "_quote_valid"] & frame[k + "_quote_age_ms"].le(2000)
        )
        for minute in SPEC["clock_minutes_since_open"]:
            t = frame.index[0] + pd.Timedelta(seconds=minute * 60 - 1)
            a = price.get(t, np.nan)
            b = price.get(t - pd.Timedelta(minutes=30), np.nan)
            if not np.isfinite(a + b) or min(a, b) <= 0 or a == b:
                continue
            side = int(np.sign(a - b))
            x = decision_features(frame, symbol, t, side, {}, {}, empty)
            if x["trailing_move"] <= 0 or x["risk_qty"] <= 0:
                raise ValueError("Invalid trend orientation or size")
            rows.append(
                {"date": day, "symbol": symbol, "kind": "clock", **x, **labels(price, t, side)}
            )
    return pd.DataFrame(rows)


def clock_choices(grid):
    """First qualifying decision per day and policy; labels cannot affect selection."""
    choices = {}
    for row in grid[grid.symbol.eq("NVDA")].sort_values("decision_ns").itertuples():
        choices.setdefault(CLOCKS[0], row)
        if row.microprice < 0:
            choices.setdefault(CLOCKS[1], row)
    return choices


def haircutted(book):
    # Apply the same fraction to the arrival credit, the decision cap, and observed depletion.
    # Keep fractional displayed evidence; only actual child quantities are rounded down.
    return {**book, **{col: book[col].astype(float) * 0.5 for col in ("bid_size", "ask_size")}}


def reduced_access(ep, bars, when, qty, direction, sizes, end, forecast):
    book, tr = tape_window(ep, when - 10 * NS, end)
    book = haircutted(book)
    volume = tr[0], np.r_[0, np.cumsum(tr[1], dtype=np.int64)]
    changes = book["t"][
        np.r_[
            True,
            np.logical_or.reduce(
                [np.diff(book[c]) != 0 for c in ("bid", "ask", "bid_size", "ask_size", "valid")]
            ),
        ]
    ]
    projection = router.project(book, volume, BASE, when, end, changes, router.removals(book))
    marks = bars.index.as_unit("ns").asi8, bars.nvda_mid.to_numpy()
    results = []
    for size in sizes:
        policy = replace(BASE, target=size)
        row, fills = router.simulate(
            book, volume, projection, marks, policy, when, direction, qty, int(marks[0][-1] + NS)
        )
        if row["unresolved"]:
            return None
        ledger = pd.DataFrame(fills, columns=COLUMNS)
        audit_fills(ledger, row, policy)
        unit = impact_unit(ledger, forecast.venue_volume_forecast, forecast.daily_rv_forecast)
        results.append(
            ("half_depth", size, {**row, "impact_unit": unit, "rth_seconds": len(bars) + 1})
        )
    return results


def signature(job):
    day, path, _, _, sig = job
    ep = inputs(day, path)[0]
    return [
        file_signature(
            __file__,
            FOLLOWUP,
            features.__file__,
            execution.__file__,
            path,
            PRIVATE / "features_v2" / f"{day}.parquet",
            PRIVATE / "execution" / f"{day}.parquet",
        ),
        sig,
        ep.stat().st_size,
        ep.stat().st_mtime_ns,
    ]


def supplement(job):
    """Reuse identical replay contracts, including identical first clock decisions."""
    day, path, _, fc, _ = job
    stamp = signature(job)
    gp, grid_done = stage_cache("clock", day, stamp)
    xp, done = stage_cache("extra_execution", day, stamp)
    if grid_done and done:
        return
    frame = pd.read_parquet(path, columns=[s.lower() + "_" + col for s in SYMBOLS for col in COLS])
    if not grid_done:
        grid = clock_features(day, frame)
        store_day(gp, grid, stamp)
    else:
        grid = pd.read_parquet(gp)
    if done:
        return
    f = pd.read_parquet(PRIVATE / "features_v2" / f"{day}.parquet")
    old = pd.read_parquet(PRIVATE / "execution" / f"{day}.parquet")
    ep = inputs(day, path)[0]
    choices = {}
    for row in f[f.symbol.eq("NVDA")].itertuples():
        for family, direction in execution.opportunities(row):
            choices[family] = (int(row.decision_ns), direction, int(row.risk_qty))
    for family, row in clock_choices(grid).items():
        choices[family] = (int(row.decision_ns), int(row.side), int(row.risk_qty))
    cache = {}
    for row in old.to_dict("records"):
        key = choices[row["family"]], row["contract"], row["size"]
        if key in cache:
            np.testing.assert_allclose(row["net"], cache[key]["net"])
        cache[key] = row
    bars = frame[["nvda_mid"]]
    close = int(frame.index[-1].value + NS)
    added = []
    for family, identity in choices.items():
        signal, side, qty = identity
        requested = list(scenarios()) if family in CLOCKS else []
        cuts = [2000000]
        if family == "orb":
            cuts.append(1000000)
            requested.extend(
                (key, 1000000, replace(BASE, target=1000000, **params), None)
                for key, (_, params) in STRESS.items()
            )
        pairs = [(name, size) for name, size, _, _ in requested] + [("half_depth", s) for s in cuts]
        missing = [x for x in requested if (identity, x[0], x[1]) not in cache]
        missing_cuts = [s for s in cuts if (identity, "half_depth", s) not in cache]
        new = set()
        for fn, contracts in [(simulate_window, missing), (reduced_access, missing_cuts)]:
            if not contracts:
                continue
            end = min(close, signal + 3600 * NS)
            res = fn(ep, bars, signal, qty, side, contracts, end, fc)
            if res is None and end < close:
                res = fn(ep, bars, signal, qty, side, contracts, close, fc)
            if res is None:
                raise ValueError(f"Unliquidated position for {family} on {day}")
            for name, size, summary in res:
                cache[identity, name, size] = summary
                new.add((name, size))
        for name, size in pairs:
            added.append(
                {
                    **cache[identity, name, size],
                    "date": day,
                    "family": family,
                    "contract": name,
                    "size": size,
                    "origin": "replay" if (name, size) in new else "shared",
                }
            )
    store_day(xp, pd.DataFrame(added), stamp)
