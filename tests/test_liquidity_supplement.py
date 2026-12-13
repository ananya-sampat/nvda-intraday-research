"""Deterministic fixtures only. Empirical analyses require the licensed data."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ai_hft.liquidity.analysis import audit_fills, blocks, impact_unit
from ai_hft.liquidity.router import (
    Policy,
    clock_grid,
    project,
    remaining_credit,
    removals,
    simulate,
)
from ai_hft.liquidity.tape import NS, venues, window_stats


def fixture(direction=1, *, broken=False, censor=False, mutated=False, stale=False):
    t = np.arange(80, 151, dtype=np.int64) * NS
    mid = np.where(t < 110 * NS, 100.0, 100.0 - direction * 2)
    if mutated:
        mid[t >= 125 * NS] += 4
    book = {
        "t": t,
        "ex": t - NS // 1000,
        "bid": mid - 0.01,
        "ask": mid + 0.01,
        "bid_size": np.full(len(t), 200),
        "ask_size": np.full(len(t), 160),
        "valid": np.ones(len(t), bool),
        "action": np.full(len(t), b"A"),
    }
    book["ask_size"][t >= 112 * NS] = 240  # Additional offer permits the short to finish covering.
    if broken:
        book["valid"][t >= 110 * NS] = False
    if stale:
        book["ex"] = t - 5 * NS
    tape = (t, np.arange(len(t) + 1) * 500)
    policy = Policy(
        "test",
        clock="grid",
        step_ms=1000,
        latency_ms=500,
        target=100000,
        duration=20,
        schedule="pov",
        pov=0.1,
    )
    projection = project(book, tape, policy, 100 * NS, 140 * NS, t, removals(book))
    close = (201 if not censor else 290) * NS
    row, fills = simulate(book, tape, projection, (t, mid), policy, 100 * NS, direction, 100, close)
    return row, fills, book, policy


def test_depletion_persists_at_price_and_never_banks_history():
    key = (1, 101.0)
    # All 25 previously accessible shares consumed. Unchanged observations do nothing.
    memory = {key: (25.0, 100.0)}
    assert remaining_credit(100, 100, memory, key, 0.5) == (0, 25.0)
    assert remaining_credit(100, 140, memory, key, 0.5) == (5, 20.0)
    assert remaining_credit(100, 140, memory, key, 0) == (0, 25.0)
    assert remaining_credit(100, 140, memory, key, 1) == (10, 15.0)
    assert remaining_credit(0, 500, memory, key, 1)[0] == 0
    assert remaining_credit(100, 5000, {}, key, 1)[0] == 25
    with pytest.raises(ValueError):
        remaining_credit(100, 90, memory, key, 1)


def test_revisit_is_not_a_new_level_and_snapshot_aliases_churn():
    _, _, b, _ = fixture()
    b = {k: v[:5].copy() for k, v in b.items()}
    b["ask"][:] = [101, 101, 101, 102, 101]
    b["ask_size"][:] = [100, 50, 100, 1000, 100]
    assert list(removals(b)[1]) == [0, 50, 50, 0, 50]
    assert list(removals(b, np.array([0, 2, 4]))[1]) == [0, 0, 0]


def test_event_clock_throttles_and_never_peeks_ahead():
    changes = np.array([10, 14, 80, 180, 800, 900, 3100]) * 1_000_000
    p = Policy("t", step_ms=50, latency_ms=100)
    schedule = clock_grid(0, 1_000_000_000, p, changes)
    assert list(schedule) == [0, 180_000_000, 800_000_000, 900_000_000]
    np.testing.assert_array_equal(
        schedule[schedule < 800_000_000], clock_grid(0, 800_000_000, p, changes)
    )


@pytest.mark.parametrize("side", [1, -1])
def test_partial_fills_stops_and_cash(side):
    row, l, _, p = fixture(side)
    cols = [
        "arrival",
        "decision",
        "observed",
        "signed_entry_qty",
        "mid",
        "price",
        "inventory",
        "commission",
    ]
    f = pd.DataFrame(l, columns=cols)
    assert 0 < row["shares"] < row["desired"] and row["reason"] == "stop"
    assert row["unresolved"] == 0 and row["sold"] == row["shares"] and row["net"] < 0
    assert (row["borrow"] > 0) == (side < 0)
    audit_fills(f, row, p)
    assert np.isclose(
        impact_unit(f, 10000, 0.01),
        sum(
            (
                g.mid.to_numpy()
                @ (
                    np.cumsum(abs(g.signed_entry_qty.to_numpy())) ** 1.5
                    - (
                        np.cumsum(abs(g.signed_entry_qty.to_numpy()))
                        - abs(g.signed_entry_qty.to_numpy())
                    )
                    ** 1.5
                )
            )
            * 0.01
            / 100
            for _, g in f.groupby(f.signed_entry_qty > 0)
        ),
    )


def test_exit_failure_stays_open_and_cannot_realize_profit():
    row, l, _, _ = fixture(broken=True, censor=True)
    assert row["shares"] > 0 and row["unresolved"] == row["shares"] and row["net"] is None
    assert row["attempts"] >= row["children"] and all(x[3] > 0 for x in l)


def test_missing_or_stale_quotes_cannot_fill():
    row, f, _, _ = fixture(stale=True)
    assert row["net"] == 0 and not f


def test_late_book_mutation_does_not_change_prior_orders():
    _, a, _, _ = fixture()
    _, b, _, _ = fixture(mutated=True)
    assert [r for r in a if r[0] < 125 * NS] == [r for r in b if r[0] < 125 * NS]


def test_worse_touch_at_arrival_rejects_causal_limit():
    _, _, b, p = fixture()
    t = b["t"]
    b["ask"][t >= 102 * NS] += 1
    tape = t, np.arange(len(t) + 1) * 500
    p = replace(p, collar_bps=0, latency_ms=1000)
    proj = project(b, tape, p, 100 * NS, 103 * NS, t, removals(b))
    row, f = simulate(b, tape, proj, (t, (b["ask"] + b["bid"]) / 2), p, 100 * NS, 1, 100, 300 * NS)
    assert not f and row["rejections"] == 1


def test_observed_volume_never_counts_prints_as_book_updates(tmp_path):
    t = np.array([NS, NS + 1, NS + 2, 2 * NS, 3 * NS])
    table = pa.table(
        {
            "available": t,
            "ts_event": t - 1,
            "ts_recv": t,
            "action": ["A", "T", "T", "T", "T"],
            "size": [100, 20, 40, 9, 999],
            "flags": [0, 0, 8, 0, 0],
            "trade_price": [100.0] * 5,
        }
    )
    path = tmp_path / "events.parquet"
    pq.write_table(table, path)
    agg, n = venues("fixture", path, NS, 3 * NS)
    assert n == 5 and agg[1].sum() == 29 and agg[2].sum() == 2900
    bad = table.set_column(2, "ts_recv", pa.array(t + 1))
    pq.write_table(bad, path)
    with pytest.raises(ValueError, match="Clock violation"):
        venues("fixture", path, NS, 3 * NS)


def test_window_edges_and_block_pairs():
    _, _, b, _ = fixture()
    tt = np.array([100, 101, 102]) * NS
    rec = window_stats(
        b, (tt, np.array([100, 20, 200]), np.full(3, 100.0)), 100 * NS, 1, 1, "entry"
    )
    assert rec["shares"] == 20 and rec["book_messages"] == 1
    idx = blocks(17)
    assert idx.shape == (3000, 17)
    np.testing.assert_array_equal((idx[:, 1] - idx[:, 0]) % 17, np.ones(3000))
