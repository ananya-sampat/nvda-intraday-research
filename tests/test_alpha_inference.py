"""Direction, joint inference, separate decision benchmarks and shadow protocol."""

import numpy as np
import pandas as pd
import pytest
from scipy.stats import spearmanr

from ai_hft.alpha.inference import centered_bounds, counts, ratio_boot
from ai_hft.alpha.mechanisms import ols_hac, rank_boot
from ai_hft.alpha.sample import align_benchmarks, materialize
from ai_hft.alpha.shadow import final_score, frozen, predict
from ai_hft.alpha.timing import queue_windows


def test_block_spearman_recomputes_tied_ranks_with_multiplicity():
    # Two observations on day A are selected together, repeated days retain both.
    x = np.array([1.0, 1.0, 0.0, 2.0, 1.0, 0.5])
    y = np.array([2.0, 5.0, 1.0, 1.0, 2.0, 7.0])
    w = np.array([[1, 1, 1, 1, 1, 1], [2, 2, 1, 0, 0, 1], [0, 0, 3, 1, 2, 0]])
    empirical = rank_boot(x, y, w)
    expected = [spearmanr(np.repeat(x, v), np.repeat(y, v)).statistic for v in w]
    np.testing.assert_allclose(empirical, expected)


def test_ratio_uses_dollars_not_mean_of_trade_ratios():
    x = np.array([5, 5, 0])
    q = np.array([100, 900, 0])
    a = ratio_boot(np.array([[1, 1, 1], [0, 0, 1], [1, 0, 0]]), x, q)
    assert a[0] == pytest.approx(0.01) and a[2] == pytest.approx(0.05)
    assert np.isnan(a[1])
    assert (counts(17, 3).sum(1) == 17).all()


def test_shared_resamples_do_not_double_penalize_identical_rules():
    z = np.linspace(-1, 3, 1000)
    a = centered_bounds([1.0], z[:, None])
    b = centered_bounds([1.0, 1.0], np.column_stack([z, z]))
    assert b.simul_low.tolist() == pytest.approx([a.simul_low.iloc[0]] * 2)
    assert b.max_t_p.tolist() == pytest.approx([a.max_t_p.iloc[0]] * 2)


def test_hac_uses_calendar_gaps_and_rejects_collinearity():
    x = np.column_stack([np.ones(4), [0, 0, 1, 1]])
    y = np.array([1, 3, 5, 7])
    day = [0, 1, 4, 5]
    b, se, _ = ols_hac(x, y, list(range(6)), day, lag=1)
    np.testing.assert_allclose(b, [2, 4])
    # Paired residuals (-1,+1) in each group, Bartlett lag one weight 1/2.
    np.testing.assert_allclose(se, [np.sqrt(0.5), 1.0])
    with pytest.raises(ValueError):
        ols_hac(np.ones((4, 2)), y, day, day)


def test_queue_window_exactly_excludes_confirmation_and_future():
    z = pd.DataFrame({"bid_size": np.full(750, 3.0), "ask_size": 1.0, "spread_bps": 2.0})
    z.loc[:299, "bid_size"] = 1
    z.loc[540:, "bid_size"] = 0
    data = queue_windows(z, 599, -1, np.ones(len(z)))
    assert data["pre_n"] == 240 and data["pre_confirmation"] == -0.5
    assert data["confirmation"] == 1 and data["earlier_five"] == 0
    assert data["previous_day"] == -1 and data["total"] == pytest.approx(-0.2)
    z.loc[600:, "spread_bps"] = 8
    assert queue_windows(z, 599, -1, np.ones(len(z))) == data


@pytest.mark.parametrize("side", [-1, 1])
def test_shortfall_bridge_is_additive_at_both_endpoints(side):
    index = pd.date_range("2026-05-01 10:30:00", periods=2100, freq="s", tz="America/New_York")
    frame = pd.DataFrame(
        {"nvda_mid": 100 + np.arange(2100) * 0.001, "nvda_spread_bps": 1.0}, index=index
    )
    entry, exit_value = 1000 + side, 1010 - side
    x = pd.DataFrame(
        [
            {
                "signal_ns": index[0].value,
                "trigger_ns": index[1000].value,
                "shares": 10,
                "desired": 20,
                "desired_dollars": 2000,
                "side": side,
                "entry": entry,
                "exit": exit_value,
                "gross": 10 * side,
                "net": side * (exit_value - entry) - 1.25,
                "fees": 1.0,
                "borrow": 0.25,
                "weighted_entry_delay": 4.1,
                "entry_seconds": 50.0,
                "reason": "stop",
            }
        ]
    )
    h = align_benchmarks(x, frame).iloc[0]
    assert h.mid_30_post_vwap_time == pytest.approx(101.805)
    assert h.mid_30_post_entry == pytest.approx(101.85)
    assert h.decision_gross == 10 * side and h.net_shortfall == pytest.approx(3.25)
    assert h.entry_shortfall == 1 and h.exit_shortfall == 1
    assert h.stop_penalty == pytest.approx(exit_value / 10000)
    assert h.unfilled_mark == 10 * side


def test_missing_contract_does_not_become_idle_day():
    orders = pd.DataFrame([{"strategy": "orb", "family": "orb", "date": "d", "fraction": 1.0}])
    trades = pd.DataFrame([{"family": "orb", "date": "d", "size": 100000, "contract": "base"}])
    with pytest.raises(ValueError, match="Missing execution"):
        materialize(orders, trades)
    with pytest.raises(ValueError, match="more than one"):
        materialize(pd.concat([orders, orders]), trades, 100000)


def test_prospective_protocol_is_locked_and_rejects_incomplete_or_past_sessions(queue_test_only):
    # Artificial labels test the scoring function only. No prospective observations are read.
    c = frozen()
    dates = (
        pd.bdate_range("2030-01-01", periods=c["prospective_sessions"])
        .strftime("%Y-%m-%d")
        .tolist()
    )
    x = pd.DataFrame(
        {"date": dates, "feature": np.linspace(-0.1, 0.1, len(dates)), "status": "paired"}
    )
    x["forecast"] = predict(x.feature)
    x["actual"] = x.forecast
    assert final_score(x, dates)["status"] == "supports further study"
    x["actual"] = 2 * c["alpha_bp"] - x.forecast
    assert final_score(x, dates)["status"] == "failed"
    with pytest.raises(ValueError):
        final_score(x, dates[:-2])
    with pytest.raises(ValueError):
        final_score(x, ["2026-04-01", *dates[1:]])
    with pytest.raises(AssertionError):
        final_score(x.assign(forecast=0.0), dates)
    x.loc[0, "status"] = "data_gap"
    with pytest.raises(ValueError):
        final_score(x, dates)
    x.loc[:119, "status"] = "no_intent"
    x.loc[:119, ["feature", "forecast", "actual"]] = np.nan
    assert final_score(x, dates)["status"] == "inconclusive"
