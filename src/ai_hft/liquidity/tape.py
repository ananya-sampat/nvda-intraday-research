"""Read licensed local MBP-1 normalizations; cache only derived session statistics."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ai_hft.institutional.data import load_config, paths_for

OUT = Path("results/liquidity")
PRIVATE = OUT / "private"
OLD = Path("results/institutional/private")
CONFIG = Path("configs/liquidity/study.json")
NS = 1_000_000_000
CFG = json.loads(CONFIG.read_text())


def encode_action(col):
    return np.asarray(col.to_numpy(zero_copy_only=False), dtype="S1")


def file_signature(*paths):
    h = sha256()
    for path in paths:
        path = Path(path)
        h.update(path.read_bytes())
    return h.hexdigest()


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(obj, default=lambda x: x.item(), allow_nan=False))
    tmp.replace(path)


def inputs(day, feature):
    return (
        feature.parents[1] / "events" / day / "NVDA.parquet",
        OLD / "baseline_checkpoints" / f"{day}.json",
        OLD / "visibility_checkpoints" / f"{day}.parquet",
    )


def venues(day, path, opened, closed):
    """Observed regular-session prints, including the final fraction of a second."""
    length = (closed - opened) // NS
    totals = np.zeros((3, length))
    count = 0
    last = -1
    cols = ["available", "ts_event", "ts_recv", "action", "size", "flags", "trade_price"]
    for batch in pq.ParquetFile(path).iter_batches(batch_size=262144, columns=cols):
        stamp = batch[0].cast("int64").to_numpy()
        exchange = batch[1].cast("int64").to_numpy()
        recv = batch[2].cast("int64").to_numpy()
        if (
            stamp[0] < last
            or (np.diff(stamp) < 0).any()
            or (stamp < np.maximum(exchange, recv)).any()
        ):
            raise ValueError(f"Clock violation on {day}")
        last = stamp[-1]
        flags = batch[5].to_numpy()
        size = batch[4].to_numpy()
        trade = (
            pc.equal(batch[3], "T").to_numpy(zero_copy_only=False)
            & ((flags & 40) == 0)
            & (size > 0)
            & (stamp >= opened)
            & (stamp < closed)
            & (exchange >= opened)
            & (exchange < closed)
        )
        ix = (stamp[trade] - opened) // NS
        qty = size[trade]
        price = batch[6].to_numpy()[trade]
        assert np.all(np.isfinite(price) & (price > 0))
        totals += np.stack(
            [np.bincount(ix, weights=w, minlength=length) for w in (None, qty, qty * price)]
        )
        count += len(stamp)
    return totals, count


def tape_window(path, lo, hi):
    """Both clocks bounded by availability. Trade messages never refresh book age."""
    cols = [
        "available",
        "ts_event",
        "action",
        "quote_valid",
        "bid",
        "ask",
        "bid_size",
        "ask_size",
        "size",
        "flags",
        "trade_price",
    ]
    table = pq.read_table(
        path,
        columns=cols,
        filters=[
            ("available", ">=", pd.Timestamp(lo, unit="ns", tz="UTC")),
            ("available", "<=", pd.Timestamp(hi, unit="ns", tz="UTC")),
        ],
    )
    a = {c: table[c].combine_chunks() for c in cols}
    stamp = a["available"].cast("int64").to_numpy()
    ex = a["ts_event"].cast("int64").to_numpy()
    actions = encode_action(a["action"])
    valid = a["quote_valid"].to_numpy(zero_copy_only=False)
    quotes = np.isin(actions, [b"A", b"C", b"M", b"R"]) | ~valid
    trade = (actions == b"T") & (a["size"].to_numpy() > 0) & ((a["flags"].to_numpy() & 40) == 0)
    book = {c: a[c].to_numpy()[quotes] for c in ["bid", "ask", "bid_size", "ask_size"]}
    book.update(t=stamp[quotes], ex=ex[quotes], valid=valid[quotes], action=actions[quotes])
    return book, (stamp[trade], a["size"].to_numpy()[trade], a["trade_price"].to_numpy()[trade])


def window_stats(book, trades, anchor, seconds, side, phase):
    end = anchor + round(seconds * NS)
    t = book["t"]
    lo, hi = t.searchsorted([anchor, end], side="right")
    if lo == 0 or hi <= lo:
        return None
    tt = trades[0]
    a, b = tt.searchsorted([anchor, end], side="right")
    qty = trades[1][a:b].astype(float)
    sl = slice(lo - 1, hi)
    bids, asks = book["bid"][sl], book["ask"][sl]
    mid = (bids + asks) / 2
    dt = np.diff(np.r_[anchor, t[lo:hi], end]).astype(float) / NS
    good = book["valid"][sl] & np.isfinite(mid)
    if not good[0] or not np.any(dt[good] > 0):
        return None
    w = dt[good] / dt[good].sum()
    record = {
        "phase": phase,
        "seconds": seconds,
        "side": side,
        "ref_mid": mid[0],
        "shares": qty.sum(),
        "dollars": float(qty @ trades[2][a:b]),
        "prints": len(qty),
        "book_messages": hi - lo,
        "valid_time_fraction": dt[good].sum() / seconds,
        "spread_bps": float(w @ ((asks - bids)[good] / mid[good] * 10000)),
        "signed_move_bps": side * (mid[-1] / mid[0] - 1) * 1e4 if good[-1] else None,
        "rv_bps": np.sqrt(np.sum(np.diff(np.log(mid[good])) ** 2)) * 1e4,
    }
    for label in ["bid", "ask"]:
        px = book[label][sl]
        depth = book[label + "_size"][sl].astype(float)
        same = (px[1:] == px[:-1]) & good[1:] & good[:-1]
        delta = np.diff(depth)
        inc = same & (delta > 0)
        changed = good[1:] & ((px[1:] != px[:-1]) | (delta != 0))
        times = t[lo:hi][changed]
        # Runs of unchanged best price AND size; boundary runs are censored.
        lifetime = np.diff(times) / 1e6
        ix = np.searchsorted(tt, t[lo:hi][inc], side="right") - 1
        after_print = np.zeros(len(ix), bool)
        mask = ix >= 0
        after_print[mask] = t[lo:hi][inc][mask] - tt[ix[mask]] <= 1_000_000
        record.update(
            {
                label + "_depth": float(w @ depth[good]),
                label + "_adds": int(inc.sum()),
                label + "_added_shares": float(delta[inc].sum()),
                label + "_add_action": int((book["action"][lo:hi][inc] == b"A").sum()),
                label + "_drops": int((same & (delta < 0)).sum()),
                label + "_updates": int(changed.sum()),
                label + "_adds_after_print_ms": int(after_print.sum()),
                label + "_median_run_ms": float(np.median(lifetime)) if len(lifetime) else None,
            }
        )
    return record


def observe(task):
    day, feature = task
    ep, baseline, orders = inputs(day, feature)
    dest = PRIVATE / "observations" / f"{day}.json"
    sig = [
        file_signature(__file__, CONFIG, baseline),
        ep.stat().st_size,
        ep.stat().st_mtime_ns,
        orders.stat().st_mtime_ns,
    ]
    if dest.exists() and json.loads(dest.read_text())["signature"] == sig:
        return
    info = json.loads(baseline.read_text())
    env = pq.ParquetFile(feature).schema_arrow.pandas_metadata["index_columns"][0]
    times = pq.read_table(feature, columns=[env])[env].cast("int64").to_numpy()
    opened, closed = int(times[0] - NS), int(times[-1] + NS)
    totals, n = venues(day, ep, opened, closed)
    assert n == info["audit"]["event_records"]
    halfhours = [
        {"minute": i // 60, "prints": x[0], "shares": x[1], "dollars": x[2]}
        for i in range(0, totals.shape[1], 900)
        for x in [totals[:, i : i + 900].sum(axis=1)]
    ]
    rows = []
    intent = info["signal"]["status"] == "entry_intent"
    if intent:
        signal = int(pd.Timestamp(info["signal"]["decision_ts"]).value)
        side = int(info["signal"]["side"])
        orders_df = pd.read_parquet(orders).query(
            "scale==1000 and method=='front300_childfees_decisionbound'"
        )
        entry = orders_df.query("leg=='entry'")
        exit_ = orders_df.query("leg=='exit'")
        ex = int(exit_.decision_ns.min())
        windows = [
            (a, h, s, p)
            for a, s, p in [(signal, side, "entry"), (ex, -side, "exit")]
            for h in CFG["horizons_seconds"]
        ]
        windows += [
            (signal - 300 * NS, 300, side, "pre_confirmation"),
            (
                int(entry.decision_ns.min()),
                (int(entry.fill_ns.max()) - int(entry.decision_ns.min())) / NS,
                side,
                "archived_entry_span",
            ),
            (ex, (int(exit_.fill_ns.max()) - ex) / NS, -side, "archived_exit_span"),
        ]
        lo = min(a for a, h, s, p in windows) - 5 * NS
        hi = max(a + round(h * NS) for a, h, s, p in windows)
        assert hi < closed
        book, trades = tape_window(ep, lo, hi)
        for a, h, s, p in windows:
            row = window_stats(book, trades, a, h, s, p)
            if row is None:
                raise ValueError(f"Insufficient book coverage on {day} {p} {h}")
            rows.append(row)
    deriv = {
        "signature": sig,
        "date": day,
        "signal": intent,
        "events": n,
        "profile": halfhours,
        "windows": rows,
    }
    save_json(dest, deriv)


def tasks():
    pairs = sorted(paths_for(load_config()).items())
    if len(pairs) != 163:
        raise ValueError("Expected 163 matching sessions")
    return pairs
