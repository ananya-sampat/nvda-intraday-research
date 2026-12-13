"""Observe intrasecond depth changes directly, independent of simulated orders."""

from __future__ import annotations

import json
from pathlib import Path

import databento as db
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ai_hft.liquidity.analysis import export
from ai_hft.liquidity.tape import NS, PRIVATE, file_signature, inputs, save_json, tape_window, tasks


def count_changes(book, index, side):
    label = "ask" if side == 1 else "bid"
    p = book[label][index]
    q = book[label + "_size"][index].astype(float)
    valid = book["valid"][index]
    same = (p[1:] == p[:-1]) & valid[1:] & valid[:-1]
    dq = np.diff(q)
    up = same & (dq > 0)
    return {
        "increases": int(up.sum()),
        "added_shares": int(dq[up].sum()),
        "decreases": int((same & (dq < 0)).sum()),
    }


def measure(day, feature):
    ep, base, _ = inputs(day, feature)
    info = json.loads(base.read_text())["signal"]
    if info["status"] != "entry_intent":
        return []
    dst = PRIVATE / "resolution" / f"{day}.json"
    sig = [file_signature(__file__, base), ep.stat().st_size, ep.stat().st_mtime_ns]
    if dst.exists():
        cache = json.loads(dst.read_text())
        if cache["signature"] == sig:
            return cache["rows"]
        raise ValueError(
            f"Changed resolution inputs for {day}; archive the derived checkpoint first"
        )
    t = int(pd.Timestamp(info["decision_ts"]).value)
    book, _ = tape_window(ep, t - 5 * NS, t + 300 * NS)
    b = book["t"]
    start, end = b.searchsorted([t, t + 300 * NS], side="right")
    rows = []
    for ms in [1000, 500, 250, 100, 10, 0]:
        ix = (
            b.searchsorted(np.arange(t, t + 300 * NS + 1, ms * 1_000_000), "right") - 1
            if ms
            else np.arange(start - 1, end)
        )
        record = count_changes(book, ix, info["side"])
        rows.append({"date": day, "interval_ms": ms, **record})
    old = json.loads((PRIVATE / "observations" / f"{day}.json").read_text())
    entry = next(r for r in old["windows"] if r["phase"] == "entry" and r["seconds"] == 300)
    stem = "ask" if info["side"] == 1 else "bid"
    assert rows[-1]["added_shares"] == entry[stem + "_added_shares"]
    save_json(dst, {"signature": sig, "rows": rows})
    return rows


def resolution_table():
    d = pd.DataFrame([r for day, p in tasks() for r in measure(day, p)])
    denominator = d[d.interval_ms == 0].set_index("date").added_shares
    d["fraction_of_event_adds"] = d.added_shares / d.date.map(denominator)
    return export(
        "sampling_resolution",
        d.groupby("interval_ms")
        .agg(
            signals=("date", "size"),
            median_increases=("increases", "median"),
            median_added_shares=("added_shares", "median"),
            median_fraction=("fraction_of_event_adds", "median"),
        )
        .reset_index(),
    )


def raw_spots():
    """Check exact matching source record in five raw DBNs using seq, capture and venue clocks."""
    found = []
    for day, feature in tasks():
        if day not in {"2026-04-02", "2026-06-01", "2026-08-03", "2026-10-01", "2026-11-05"}:
            continue
        ep, _, _ = inputs(day, feature)
        row = next(pq.ParquetFile(ep).iter_batches(batch_size=1)).to_pylist()[0]
        matches = sorted(
            Path("data/raw").rglob("xnas-itch-" + day.replace("-", "") + ".mbp-1.dbn.zst")
        )
        if len(matches) != 1:
            raise ValueError(f"Expected one XNAS MBP-1 source for {day}, found {len(matches)}")
        raw = matches[0]
        ds = db.DBNStore.from_file(raw)
        for msg in ds:
            if (msg.instrument_id, msg.sequence, msg.ts_recv) != (
                row["instrument_id"],
                row["sequence"],
                pd.Timestamp(row["ts_recv"]).value,
            ):
                continue
            assert msg.ts_event == pd.Timestamp(row["ts_event"]).value
            assert (
                msg.levels[0].bid_sz == row["bid_size"] and msg.levels[0].ask_sz == row["ask_size"]
            )
            np.testing.assert_allclose(
                [msg.levels[0].bid_px / 1e9, msg.levels[0].ask_px / 1e9],
                [row["bid"], row["ask"]],
                rtol=0,
                atol=1e-8,
            )
            found.append(day)
            break
        else:
            raise ValueError(f"No matching raw record on {day}")
    assert len(found) == 5
    return found
