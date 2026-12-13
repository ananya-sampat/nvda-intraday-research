"""Reconstruct the 163 known sessions from quote-only prefixes and stop at confirmation."""

import argparse
from collections import Counter, deque
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft import alpha_forward as forward
from ai_hft.alpha.features import OUT, PRIVATE
from ai_hft.alpha.publication import serialize, write_changed
from ai_hft.liquidity.tape import file_signature, tasks


def inspect(day, path, expected):
    saved = pd.read_parquet(
        PRIVATE / "features_v2" / f"{day}.parquet",
        columns=["symbol", "kind", "decision_ns", "side"],
    ).query("symbol=='NVDA' and kind!='afternoon'")
    if expected == "no_breakout" and len(saved) == 0:
        end = pd.Timestamp(day + " 11:30", tz=forward.TZ).tz_convert("UTC")
    elif expected in {"entry_intent", "acceptance_failed"} and len(saved) == 1:
        end = pd.Timestamp(int(saved.decision_ns.iloc[0]), unit="ns", tz="UTC")
    else:
        raise ValueError("Unrecognized historical decision")
    # The historical cutoff is supplied to the reader only. It never sets the sign or feature.
    frame = pd.read_parquet(path, columns=forward.COLUMNS, filters=[("decision_ts", "<=", end)])
    if frame.index[-1] != end:
        raise ValueError("Missing decision endpoint")
    if forward.resolve(frame.iloc[:-60]) is not None:
        raise ValueError("Decision was available earlier than archived")
    result = forward.resolve(frame)
    if (
        result is None
        or result.date != day
        or result.available_ns != end.value
        or result.status != expected
    ):
        raise ValueError(f"Clock or decision mismatch on {day}")
    if result.status != "entry_intent":
        return len(frame), None
    if (
        result.side != saved.side.iloc[0]
        or result.window_end_inclusive_ns != end.value - 60 * forward.NS
    ):
        raise ValueError("Sign or window mismatch")
    check = pd.read_parquet(
        PRIVATE / "signing" / f"{day}.parquet", columns=["symbol", "kind", "queue_early"]
    ).query("symbol=='NVDA' and kind=='orb'")
    diff = abs(result.feature - float(check.queue_early.item()))
    if not np.isfinite(diff) or diff > 1e-9:
        raise ValueError("Queue displacement mismatch")
    return len(frame), float(diff)


def lagged_inputs(jobs):
    """Check each saved daily impact forecast before loading that day's prices or volume."""
    reference = pd.read_csv("results/institutional/private/lagged_forecasts.csv").set_index("date")
    if reference.index.has_duplicates or list(reference.index) != [d for d, _ in jobs]:
        raise ValueError("Wrong forecast calendar")
    history = deque(maxlen=20)
    cols = ["venue_volume_forecast", "daily_rv_forecast"]
    supported = 0
    for day, path in jobs:
        row = reference.loc[day]
        if row.history_sessions != len(history):
            raise ValueError("Forecast has the wrong age")
        if len(history) >= 5:
            np.testing.assert_allclose(
                row[cols].to_numpy(dtype=float), np.mean(history, axis=0), rtol=1e-12, atol=1e-14
            )
            supported += 1
        elif row[cols].notna().any():
            raise ValueError("Premature daily impact estimate")
        f = pd.read_parquet(path, columns=["nvda_bid", "nvda_ask", "nvda_volume"])
        mid = (f.nvda_bid.to_numpy() + f.nvda_ask.to_numpy()) / 2.0
        delta = np.diff(np.log(mid))
        rv = np.sqrt(np.nansum(delta**2))
        qty = f.nvda_volume.sum()
        if not np.isfinite(rv) or min(rv, qty) <= 0 or f.nvda_volume.isna().any():
            raise ValueError("Unsupported daily volume or volatility")
        history.append((qty, rv))
    return supported


def run(pilot=False):
    archived = (
        pd.read_csv(
            "results/institutional/private/baseline_daily.csv", usecols=["date", "signal_status"]
        )
        .set_index("date")
        .signal_status
    )
    jobs = tasks()
    if [k for k, _ in jobs] != archived.index.tolist():
        raise ValueError("Historical calendars disagree")
    if pilot:
        jobs = jobs[:2]
    count = Counter()
    errors = []
    endpoints = 0
    for day, path in jobs:
        status = archived.loc[day]
        n, discrepancy = inspect(day, path, status)
        endpoints += n
        count[status] += 1
        if discrepancy is not None:
            errors.append(discrepancy)
    if not pilot and count != {"entry_intent": 120, "acceptance_failed": 38, "no_breakout": 5}:
        raise ValueError("Unexpected status coverage")
    config = Path("configs/alpha/frozen_shadow.json")
    files = [
        config,
        Path("src/ai_hft/alpha_forward.py"),
        Path("scripts/audit_alpha_prefixes.py"),
        Path("src/ai_hft/strategy/opening_range.py"),
        Path("src/ai_hft/alpha/shadow.py"),
        Path("src/ai_hft/liquidity/router.py"),
        OUT / "validation.json",
    ]
    report = {
        "scope": "Historical inputs only, no prospective enrollment, orders or scores",
        "resolved": len(jobs),
        "unresolved_one_minute_earlier": len(jobs),
        "status": dict(count),
        "prefix_endpoints": endpoints,
        "matched_features": len(errors),
        "matched_lagged_daily_forecasts": None if pilot else lagged_inputs(jobs),
        "max_abs_difference_bp": max(errors, default=None),
        "valid_queue_endpoints": 240 * len(errors),
        "source_sha256": {str(f): file_signature(f) for f in files},
    }
    print(serialize(report).decode())
    if not pilot:
        write_changed(OUT / "review/prefix_audit.json", serialize(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    run(parser.parse_args().pilot)
