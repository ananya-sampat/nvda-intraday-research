"""Bounded-window cross-checks of the two signing methods and depth composition."""

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ai_hft.alpha.features import PRIVATE, ratio, stage_cache, store_day
from ai_hft.liquidity.tape import NS, encode_action, file_signature, inputs


def compare_signs(t, event, bid, ask, valid, prints, size, price, native):
    """A trade tied with a quote cannot use that quote for classification."""
    if not len(t) or np.any(event > t) or np.any(np.diff(t) < 0):
        raise ValueError("Invalid clock or absent book")
    k = t.searchsorted(prints, side="left") - 1
    ix = k.clip(0)
    good = (k >= 0) & valid[ix] & (prints - event[ix] <= 2 * NS)
    diff = price - (bid[ix] + ask[ix]) / 2
    qt = np.where(good & (np.abs(diff) > 1e-8), np.sign(diff), 0)
    both = (qt != 0) & (native != 0)
    return {
        "prints": len(price),
        "total_qty": size.sum(),
        "native_qty": size[native != 0].sum(),
        "inferred_qty": size[qt != 0].sum(),
        "both_qty": size[both].sum(),
        "agree_qty": size[both & (qt == native)].sum(),
        "same_timestamp_qty": size[np.isin(prints, t)].sum(),
        "native_signed": native @ size,
        "inferred_signed": qt @ size,
    }


def read_window(path, when):
    cols = [
        "available",
        "ts_event",
        "ts_recv",
        "action",
        "side",
        "quote_valid",
        "bid",
        "ask",
        "size",
        "flags",
        "trade_price",
    ]
    table = pq.read_table(
        path,
        columns=cols,
        filters=[
            ("available", ">=", pd.Timestamp(when - 305 * NS, unit="ns", tz="UTC")),
            ("available", "<=", pd.Timestamp(when, unit="ns", tz="UTC")),
        ],
        use_threads=False,
    )
    v = {c: table[c].combine_chunks() for c in cols}
    t, ex, recv = [v[k].cast("int64").to_numpy() for k in cols[:3]]
    if t[-1] > when or np.any(np.diff(t) < 0) or (t < np.maximum(ex, recv)).any():
        raise ValueError("Availability or event ordering violation")
    action = encode_action(v["action"])
    side = encode_action(v["side"])
    valid = v["quote_valid"].to_numpy(zero_copy_only=False)
    quote = np.isin(action, [b"A", b"C", b"M", b"R"]) | ~valid
    qty = v["size"].to_numpy().astype(float)
    print_mask = (
        (action == b"T") & (t > when - 300 * NS) & (qty > 0) & ((v["flags"].to_numpy() & 40) == 0)
    )
    native = np.select([side == b"B", side == b"A"], [1, -1], default=0)[print_mask]
    result = compare_signs(
        t[quote],
        ex[quote],
        v["bid"].to_numpy()[quote],
        v["ask"].to_numpy()[quote],
        valid[quote],
        t[print_mask],
        qty[print_mask],
        v["trade_price"].to_numpy()[print_mask],
        native,
    )
    return {**result, "events_checked": len(t), "max_available": int(t[-1])}


def stamp_for(job):
    day, path = job
    ep = inputs(day, path)[0]
    return [
        file_signature(
            __file__,
            path,
            PRIVATE / "features_v2" / f"{day}.parquet",
            "src/ai_hft/liquidity/tape.py",
        ),
        *[[p.stat().st_size, p.stat().st_mtime_ns] for p in [ep, ep.with_name("CRWV.parquet")]],
    ]


def audit(job):
    day, path = job
    sig = stamp_for(job)
    cache, complete = stage_cache("signing", day, sig)
    if complete:
        return
    ep = inputs(day, path)[0]
    rows = pd.read_parquet(PRIVATE / "features_v2" / f"{day}.parquet")
    bars = pd.read_parquet(
        path,
        columns=[
            s + "_" + c
            for s in ["nvda", "crwv"]
            for c in [
                "bid_size",
                "ask_size",
                "spread_bps",
                "mid",
                "volume",
                "buy_volume",
                "sell_volume",
            ]
        ],
    )
    if len(bars) != 23399 or np.any(np.diff(bars.index.as_unit("ns").asi8) != NS):
        raise ValueError("Unaligned second grid")
    results = []
    for row in rows.itertuples():
        res = read_window(ep.with_name(row.symbol + ".parquet"), int(row.decision_ns))
        k = bars.index.as_unit("ns").asi8.searchsorted(row.decision_ns)
        if k < 299 or int(bars.index[k].value) != row.decision_ns:
            raise ValueError("Decision not on the prepared grid")
        z = bars.iloc[k - 299 : k + 1].filter(like=row.symbol.lower() + "_")
        z.columns = z.columns.str.removeprefix(row.symbol.lower() + "_")
        side = row.side
        imb = side * (z.bid_size - z.ask_size) / (z.bid_size + z.ask_size)
        mp = z.spread_bps * imb / 2
        # This independent recalculation also verifies the signed-arithmetic migration.
        buy, sell = float(z.buy_volume.sum()), float(z.sell_volume.sum())
        np.testing.assert_allclose(
            [
                res["total_qty"],
                res["native_qty"],
                res["native_signed"],
                side * ratio(res["native_signed"], res["native_qty"]),
                side * ratio(res["inferred_signed"], res["inferred_qty"]),
                ratio(res["native_qty"], res["total_qty"]),
                ratio(res["inferred_qty"], res["total_qty"]),
                mp.mean(),
                mp.iloc[-1],
            ],
            [
                row.volume5,
                buy + sell,
                buy - sell,
                row.native_pressure,
                row.pressure,
                row.direct_coverage,
                row.inferred_coverage,
                row.microprice,
                row.microprice_now,
            ],
            equal_nan=True,
            atol=1e-10,
        )
        results.append(
            {
                "date": day,
                "symbol": row.symbol,
                "kind": row.kind,
                **res,
                "bid_depth": z.bid_size.mean(),
                "ask_depth": z.ask_size.mean(),
                "queue_mean": imb.mean(),
                "queue_sign_persistence": (imb < 0).where(imb.notna()).mean(),
                "queue_early": mp.iloc[:240].mean(),
                "queue_last_min": mp.iloc[240:].mean(),
                "marketable_depth": z.ask_size.mean() if side > 0 else z.bid_size.mean(),
                "valid_samples": imb.count(),
                "print_rate": res["prints"] / 300,
                "signed_volume": side * res["inferred_signed"],
                "rv5": 1e4 * np.sqrt(np.log(z.mid).diff().pow(2).sum(min_count=1)),
            }
        )
    store_day(Path(cache), pd.DataFrame(results), sig)
