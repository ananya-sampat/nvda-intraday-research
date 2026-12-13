"""Causal feature extraction and separately computed, fixed-endpoint research labels."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.institutional.data import load_config, risk_quantity
from ai_hft.liquidity.tape import NS, file_signature, inputs, tape_window, tasks
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig

CONFIG = Path("configs/alpha/design.json")
CFG = json.loads(CONFIG.read_text())
OUT = Path("results/alpha")
PRIVATE = OUT / "private"
SYMBOLS = ["NVDA", "CRWV"]
COLS = [
    "mid",
    "quote_valid",
    "quote_age_ms",
    "bid_size",
    "ask_size",
    "spread_bps",
    "ofi",
    "volume",
    "buy_volume",
    "sell_volume",
    "unknown_volume",
]


def ratio(a, b):
    return a / b if np.isfinite(b) and b > 0 else np.nan


def stage_cache(name, day, signature):
    p = PRIVATE / name / f"{day}.parquet"
    stamp = p.with_suffix(".json")
    if stamp.exists():
        old = json.loads(stamp.read_text())
        if old["signature"] != signature or not p.exists() or file_signature(p) != old["artifact"]:
            raise ValueError(
                f"Checkpoint mismatch at {p}; preserve the existing results before using a new run directory"
            )
        return p, True
    return p, False


def store_day(path, frame, signature):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".pending")
    frame.to_parquet(temp, index=False)
    temp.replace(path)
    temp.write_text(json.dumps({"signature": signature, "artifact": file_signature(path)}))
    temp.replace(path.with_suffix(".json"))


def contexts():
    """One pass, chronological. Same-clock volume forecast never includes today's activity."""
    history = {s: deque(maxlen=20) for s in SYMBOLS}
    previous = {}
    jobs = []
    rolling_hash = hashlib.sha256()
    for day, path in tasks():
        context = {}
        for s in SYMBOLS:
            past = history[s]
            context[s] = {
                **previous.get(s, {}),
                "volume_curve": np.mean(past, axis=0) if len(past) >= 5 else None,
            }
        jobs.append((day, path, context, rolling_hash.hexdigest()))
        f = pd.read_parquet(
            path, columns=[s.lower() + "_" + v for s in SYMBOLS for v in ["mid", "volume"]]
        )
        for s in SYMBOLS:
            mid = f[s.lower() + "_mid"]
            minute = mid[mid.index.second == 0]
            previous[s] = {
                "last_close": mid.iloc[-1],
                "previous_return": 1e4 * np.log(mid.iloc[-1] / mid.iloc[0]),
                "previous_rv": 1e4 * np.sqrt(np.log(minute).diff().pow(2).sum(min_count=1)),
            }
            volume = f[s.lower() + "_volume"].rolling(300, min_periods=300).sum()
            history[s].append(volume[volume.index.second == 0].fillna(0).to_numpy())
        rolling_hash.update(file_signature(path).encode())
    return jobs


def book_statistics(book, trades, decision):
    """Exact top-of-book updates and quote-test signing on strictly earlier valid quotes."""
    t = book["t"]
    if not len(t):
        return {
            key: np.nan
            for key in (
                "ofi",
                "ofi_60",
                "refill",
                "inferred_pressure",
                "inferred_coverage",
                "updates_s",
                "event_max_ns",
            )
        }
    if (np.diff(t) < 0).any() or t[-1] > decision or np.any(trades[0] > decision):
        raise ValueError("Invalid availability clock")
    last = decision - 300 * NS
    p, q = book["bid"], book["ask"]
    b = book["bid_size"].astype(float)
    a = book["ask_size"].astype(float)
    good = book["valid"][:-1] & book["valid"][1:] & (np.diff(t) <= 2 * NS)
    flow = (
        np.where(p[1:] >= p[:-1], b[1:], 0)
        - np.where(p[1:] <= p[:-1], b[:-1], 0)
        - np.where(q[1:] <= q[:-1], a[1:], 0)
        + np.where(q[1:] >= q[:-1], a[:-1], 0)
    )
    use = good & (t[1:] > last)

    def ofi(mask):
        x = flow[mask]
        return ratio(x.sum(), np.abs(x).sum())

    additions = []
    for price, size in [(p, b), (q, a)]:
        additions.append(np.maximum(0, np.diff(size))[use & (np.diff(price) == 0)].sum())
    tt, qty, price = trades
    ix = t.searchsorted(tt, side="left") - 1
    safe = ix.clip(0)
    valid = (ix >= 0) & book["valid"][safe] & (tt - book["ex"][safe] <= 2 * NS) & (tt > last)
    mid = (p[safe] + q[safe]) / 2
    sign = np.where(price > mid + 1e-8, 1, np.where(price < mid - 1e-8, -1, 0))
    signed = np.sum(sign[valid] * qty[valid])
    classified = qty[valid & (sign != 0)].sum()
    total = qty[tt > last].sum()
    return {
        "ofi": ofi(use),
        "ofi_60": ofi(use & (t[1:] > decision - 60 * NS)),
        "refill": ratio(additions[0] - additions[1], sum(additions)),
        "inferred_pressure": ratio(signed, classified),
        "inferred_coverage": ratio(classified, total),
        "updates_s": float(use.sum() / 300),
        "event_max_ns": int(t[-1]),
    }


def decision_features(frame, symbol, when, side, meta, context, micro):
    """Everything in this function can be evaluated from a frame truncated at when."""
    f = frame.loc[:when].filter(like=symbol.lower() + "_").copy()
    f.columns = f.columns.str.removeprefix(symbol.lower() + "_")
    m = f.mid.iloc[-1]
    since_open = (when - frame.index[0]).total_seconds() + 1
    tail = f.iloc[-300:]
    minute = f.loc[f.index.second == 0, "mid"]
    returns = np.log(minute).diff().iloc[-30:]
    sigma = np.sqrt(returns.pow(2).mean()) if returns.count() >= 10 else np.nan
    z = (
        meta.get("opening_high", np.nan)
        if meta.get("side", side) > 0
        else meta.get("opening_low", np.nan)
    )
    peer = "crwv" if symbol == "NVDA" else "nvda"
    peer_mid = frame.loc[:when, peer + "_mid"]

    def past(x, n):
        if len(x) <= n:
            return np.nan
        return 1e4 * np.log(x.iloc[-1] / x.iloc[-1 - n])

    lag30 = past(f.mid, min(1800, len(f) - 1))
    peer30 = past(peer_mid, min(1800, len(f) - 1))
    vol = tail.volume.sum()
    last_close = context.get("last_close", np.nan)
    depth = tail.bid_size + tail.ask_size
    mp = tail.spread_bps * 0.5 * (tail.bid_size - tail.ask_size) / depth
    curve = context.get("volume_curve")
    relative = ratio(vol, curve[int(since_open / 60) - 1]) if curve is not None else np.nan
    strength = side * 1e4 * np.log(m / z) if np.isfinite(z) else np.nan
    return {
        "side": side,
        "decision_ns": int(when.value),
        "mid": m,
        "elapsed_min": since_open / 60,
        "width": meta.get("range_bps", np.nan),
        "strength": strength,
        "velocity": side * past(f.mid, 60),
        "break_magnitude": side * 1e4 * np.log(f.mid.iloc[-61] / z) if np.isfinite(z) else np.nan,
        "gap": side * 1e4 * np.log(f.mid.iloc[0] / last_close),
        "prior_ret": side * context.get("previous_return", np.nan),
        "prior_rv": context.get("previous_rv", np.nan),
        "rv30": sigma * np.sqrt(30) * 1e4,
        "trailing_move": side * lag30,
        "peer_move": side * peer30,
        "move5": side * past(f.mid, 300),
        "relative_volume": relative,
        "volume5": vol,
        "depth": float(depth.mean() / 2),
        "spread": tail.spread_bps.mean(),
        "microprice": side * mp.mean(),
        "microprice_now": side * mp.iloc[-1],
        "ofi": side * micro["ofi"],
        "ofi_60": side * micro["ofi_60"],
        "refill": side * micro["refill"],
        "pressure": side * micro["inferred_pressure"],
        "inferred_coverage": micro["inferred_coverage"],
        "native_pressure": side
        * ratio(
            float(tail.buy_volume.sum()) - float(tail.sell_volume.sum()),
            tail.buy_volume.sum() + tail.sell_volume.sum(),
        ),
        "direct_coverage": ratio(tail.buy_volume.sum() + tail.sell_volume.sum(), vol),
        "updates_s": micro["updates_s"],
        "event_max_ns": micro["event_max_ns"],
        "risk_qty": risk_quantity(m, sigma, 1000, load_config()["original"]),
    }


def labels(price, t, side):
    m = price.loc[t]
    path = side * (price.loc[t : t + pd.Timedelta(seconds=1800)] / m - 1) * 1e4
    return {
        **{
            f"ret_{h}": side * (price.get(t + pd.Timedelta(seconds=h), np.nan) / m - 1) * 1e4
            for h in CFG["horizons"]
        },
        "mae": path.min(),
        "mfe": path.max(),
        "coverage30": path.notna().mean(),
        "positive_fraction": path.gt(0).where(path.notna()).mean(),
    }


def eligible(meta, t, f, s):
    if meta["status"] not in {"entry_intent", "acceptance_failed"}:
        return False
    row = f.loc[t]
    k = s.lower()
    return bool(
        row[k + "_quote_valid"]
        and row[k + "_quote_age_ms"] <= 2000
        and np.isfinite(row[k + "_mid"])
    )


def signature_for(job, source=__file__):
    day, path, _, history_hash = job
    ep, _, _ = inputs(day, path)
    files = [ep, ep.with_name("CRWV.parquet")]
    signature = [
        file_signature(
            source,
            CONFIG,
            path,
            "src/ai_hft/liquidity/tape.py",
            "src/ai_hft/strategy/opening_range.py",
            "src/ai_hft/institutional/data.py",
            "configs/institutional/research.json",
        ),
        history_hash,
        [(p.stat().st_size, p.stat().st_mtime_ns) for p in files],
    ]
    return json.loads(json.dumps(signature))


def extract(job):
    day, path, ctx, _ = job
    ep, _, _ = inputs(day, path)
    files = [ep, ep.with_name("CRWV.parquet")]
    signature = signature_for(job)
    out, done = stage_cache("features_v2", day, signature)
    if done:
        return
    f = pd.read_parquet(path, columns=[s.lower() + "_" + c for s in SYMBOLS for c in COLS])
    rows = []
    for s, e in zip(SYMBOLS, files, strict=True):
        k = s.lower()
        strategy = OpeningRangeAcceptance(OpeningRangeConfig(symbol=s))
        _, meta = strategy.generate(f)
        opportunities = []
        if "decision_ts" in meta:
            t = pd.Timestamp(meta["decision_ts"])
            if eligible(meta, t, f, s):
                kind = "orb" if meta["status"] == "entry_intent" else "failure"
                if (
                    kind == "orb"
                    or meta["opening_low"] <= f.loc[t, k + "_mid"] <= meta["opening_high"]
                ):
                    opportunities.append(
                        (kind, t, int(meta["side"]) * (1 if kind == "orb" else -1), meta)
                    )
        t = f.index[0] + pd.Timedelta(seconds=CFG["afternoon_minute"] * 60 - 1)
        if t in f.index and eligible({"status": "entry_intent"}, t, f, s):
            opportunities.append(("afternoon", t, 1, {}))
        for kind, t, direction, info in opportunities:
            book, prints = tape_window(e, int(t.value - 305 * NS), int(t.value))
            micro = book_statistics(book, prints, int(t.value))
            v = decision_features(f, s, t, direction, info, ctx[s], micro)
            rows.append(
                {
                    "date": day,
                    "symbol": s,
                    "kind": kind,
                    **v,
                    **labels(
                        f[k + "_mid"].where(
                            f[k + "_quote_valid"] & f[k + "_quote_age_ms"].le(2000)
                        ),
                        t,
                        direction,
                    ),
                }
            )
    store_day(out, pd.DataFrame(rows), signature)
