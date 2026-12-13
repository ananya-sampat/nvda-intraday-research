"""Small deterministic fixtures exercise timing and arithmetic; never loaded in research."""

import json

import numpy as np
import pandas as pd
import pytest

from ai_hft.alpha.evaluation import (
    EST,
    MODELS,
    block_indices,
    chronological_predictions,
    conditional_cash,
    empirical_es,
    paired_inference,
    pnl_days,
    rulebook,
)
from ai_hft.alpha.features import (
    NS,
    book_statistics,
    decision_features,
    labels,
    stage_cache,
    store_day,
)
from ai_hft.alpha.micro_audit import compare_signs
from ai_hft.alpha.supplement import clock_choices, haircutted


def test_flow_additions_and_future_messages():
    t = np.arange(3) * NS
    book = {
        "t": t,
        "ex": t,
        "bid": np.array([10.0, 10.0, 10.0]),
        "ask": np.full(3, 11.0),
        "bid_size": np.array([15, 10, 10], dtype=np.uint32),
        "ask_size": np.array([10, 10, 15], dtype=np.uint32),
        "valid": np.ones(3, dtype=bool),
    }
    trades = (np.array([NS]), np.array([200]), np.array([10.0]))
    data = book_statistics(book, trades, t[-1])
    assert data["ofi"] == -1
    assert data["refill"] == -1
    assert data["inferred_pressure"] == -1
    with pytest.raises(ValueError, match="availability"):
        book_statistics(book, trades, t[1])
    with pytest.raises(ValueError, match="availability"):
        book_statistics({**book, "t": t[::-1]}, trades, t[-1])
    with pytest.raises(ValueError, match="availability"):
        book_statistics(book, (np.array([4 * NS]), *trades[1:]), t[-1])


def test_tied_quote_is_excluded_and_stale_quote_not_used():
    book = np.array([0, NS])
    res = compare_signs(
        book,
        book,
        np.array([9.0, 19.0]),
        np.array([11.0, 21.0]),
        np.ones(2, dtype=bool),
        np.array([NS, NS + 1, 4 * NS]),
        np.array([10.0, 20.0, 40.0]),
        np.full(3, 15.0),
        np.array([1, -1, -1]),
    )
    assert res["inferred_signed"] == -10
    assert res["both_qty"] == res["agree_qty"] == 30
    assert res["same_timestamp_qty"] == 10
    with pytest.raises(ValueError):
        compare_signs(book, book + 1, None, None, None, None, None, None, None)


def test_causal_features_ignore_later_prices_and_unsigned_seller_volume():
    idx = pd.date_range("2026-05-01 09:30:01", periods=2100, freq="s", tz="America/New_York")
    f = pd.DataFrame(
        {
            "nvda_mid": 100.0 + np.linspace(0, 1, len(idx)),
            "crwv_mid": 90.0,
            "nvda_volume": 10,
            "nvda_buy_volume": np.uint32(2),
            "nvda_sell_volume": np.uint32(8),
            "nvda_ask_size": 20.0,
            "nvda_bid_size": 10.0,
            "nvda_spread_bps": 2.0,
        },
        index=idx,
    )
    t = idx[1799]
    micro = dict.fromkeys(
        [
            "ofi",
            "ofi_60",
            "refill",
            "inferred_pressure",
            "inferred_coverage",
            "updates_s",
            "event_max_ns",
        ],
        1,
    )

    def calculate():
        return decision_features(f, "NVDA", t, 1, {}, {}, micro)

    before = calculate()
    assert before["native_pressure"] == pytest.approx(-0.6)
    assert before["microprice"] == pytest.approx(-1 / 3)
    f.loc[f.index > t, :] = 999
    np.testing.assert_allclose(list(before.values()), list(calculate().values()), equal_nan=True)
    # Forward labels use the exact endpoint, never a later nearby observation.
    x = f.nvda_mid.copy()
    x.at[t + pd.Timedelta(seconds=5)] = np.nan
    assert np.isnan(labels(x, t, -1)["ret_5"])


def test_earliest_clock_choice_and_haircut():
    grid = pd.DataFrame(
        {
            "symbol": ["NVDA"] * 3,
            "decision_ns": [2, 1, 3],
            "microprice": [-1, 0, -4],
            "ret_1800": [-100, 5, 1000],
        }
    )
    decisions = clock_choices(grid)
    assert decisions["clock_against"].decision_ns == 2
    assert decisions["clock_trend"].decision_ns == 1
    book = {"bid_size": np.array([5, 8]), "ask_size": np.array([8, 6]), "t": np.array([0, 1])}
    cut = haircutted(book)
    assert cut["bid_size"].tolist() == [2.5, 4]
    assert cut["ask_size"].tolist() == [4, 3]
    assert cut["t"] is book["t"] and book["bid_size"][0] == 5


def test_monthly_embargo_and_no_preprocessing_leak():
    dates = pd.bdate_range("2026-06-01", "2026-09-30").strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(120626)
    frame = pd.DataFrame(
        rng.normal(size=(len(dates), len(EST["features"]))), columns=EST["features"]
    )
    frame["date"] = dates
    frame["net_target"] = frame.ofi * 20 + frame.width
    frame["ret_1800"] = frame.net_target + 5
    frame.loc[2, "gap"] = np.nan
    audit = []
    base = chronological_predictions(frame, dates, audit)
    first = base.date.iloc[0]
    cutoff = dates[dates.index(first) - 1]
    assert base.last_train.iloc[0] < cutoff < first
    frame.loc[frame.date >= cutoff, ["net_target", "ret_1800"]] = 9e6
    frame.loc[(frame.date == cutoff) | (frame.date > first), EST["features"]] = 1e6
    second = []
    check = chronological_predictions(frame, dates, second)
    np.testing.assert_allclose(base[MODELS].iloc[0], check[MODELS].iloc[0])
    pd.testing.assert_frame_equal(
        pd.DataFrame(audit).query('month=="2026-08"'),
        pd.DataFrame(second).query('month=="2026-08"'),
    )
    frame.loc[frame.date == first, "ofi"] = 50
    result = chronological_predictions(frame, dates)
    assert result.no_flow.iloc[0] == check.no_flow.iloc[0]
    assert result.ridge_net.iloc[0] != check.ridge_net.iloc[0]


def test_early_and_late_opportunities_do_not_overlap():
    rows = pd.DataFrame(
        {
            "symbol": ["NVDA"] * 2,
            "date": ["2026-09-01"] * 2,
            "kind": ["orb", "afternoon"],
            "decision_ns": [1, 2],
            "side": [1, 1],
            "ofi": [1, 1],
            "refill": [1, 1],
            "rv30": [10, 5],
            "microprice": [-0.1, 0.1],
            "pressure": [0.0, 1.0],
            "peer_move": [1.0, 1.0],
            "trailing_move": [2, 2],
            "move5": [1, 1],
        }
    )
    a = rulebook(rows, pd.DataFrame())
    assert a.loc[a.strategy.eq("exclusive"), "family"].tolist() == ["orb"]
    rows.loc[0, "ofi"] = -1
    b = rulebook(rows, pd.DataFrame())
    assert b.loc[b.strategy.eq("exclusive"), "family"].tolist() == ["pm_sync"]


def cash_frame():
    return pd.DataFrame(
        [
            {
                "date": "d",
                "side": 1,
                "net": 6.0,
                "gross": 10.0,
                "fees": 1.0,
                "spread": 1.0,
                "slippage": 2.0,
                "borrow": 0.0,
                "entry": 100.0,
                "exit": 107.0,
                "shares": 10,
                "sold": 10,
                "desired": 20,
                "entry_volume": 1000,
                "exit_volume": 4000,
                "unresolved": 0,
                "impact_unit": 4.0,
            }
        ]
    )


def test_explicit_impact_no_double_charging_or_zero_denominator():
    sample = cash_frame()
    row = conditional_cash(sample).iloc[0]
    assert row.y05 == 4 and row.y1 == 2 and row.double_fee_slip == 3
    assert row.k25 == pytest.approx(6 - 25 * (100 * 0.1 + 107 * 0.05) / 10000)
    sample.loc[0, "exit_volume"] = 0
    unsupported = conditional_cash(sample).iloc[0]
    assert unsupported.no_k_support and np.isnan(unsupported.k25) and unsupported.net == 6
    sample.loc[0, "sold"] = 0
    with pytest.raises(ValueError):
        conditional_cash(sample)
    with pytest.raises(AssertionError):
        conditional_cash(cash_frame().assign(exit=110))


def test_daily_blocks_idle_days_and_tail_mass():
    assert empirical_es([-10] + [0] * 29) == pytest.approx(-10 / 1.5)
    panel = pnl_days(cash_frame(), ["a", "d"], "net")
    assert panel.tolist() == [0, 6]
    with pytest.raises(ValueError, match="Missing"):
        pnl_days(cash_frame().assign(net=np.nan), ["a", "d"], "net")
    indices = block_indices(13)
    assert ((np.diff(indices[:, :5], axis=1) % 13) == 1).all()
    x = np.arange(30.0)
    delta = paired_inference(pd.DataFrame({"orb": x, "same": x, "cash": 0}))
    assert delta.set_index("strategy").at["same", "incremental_mean"] == 0
    assert delta.set_index("strategy").at["cash", "incremental_mean"] == -14.5


def test_cache_digest_and_config_guard(tmp_path, monkeypatch):
    monkeypatch.setattr("ai_hft.alpha.features.PRIVATE", tmp_path)
    p, done = stage_cache("pilot", "a", [1])
    assert not done
    store_day(p, cash_frame(), [1])
    assert stage_cache("pilot", "a", [1])[1]
    with pytest.raises(ValueError):
        stage_cache("pilot", "a", [2])
    assert json.loads(p.with_suffix(".json").read_text())["signature"] == [1]
    p.write_bytes(b"truncated")
    with pytest.raises(ValueError):
        stage_cache("pilot", "a", [1])
