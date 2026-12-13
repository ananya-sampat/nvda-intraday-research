"""Deterministic mechanics tests; no synthetic data enter empirical results."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_hft.institutional.execution import (
    VisibleLiquidity,
    commission_increment,
    execute_parent,
    release_fraction,
)
from ai_hft.institutional.impact import incremental_impact, lagged_forecasts


def test_unchanged_book_cannot_be_reused():
    book = VisibleLiquidity()
    assert book.available(1, 100, 100, 1) == 25
    book.consume(1, 100, 25)
    assert book.available(1, 100, 100, 1) == 0
    assert book.available(1, 100, 100, 2) == 0
    assert book.available(1, 100, 120, 3) == 5


def test_price_revisit_retains_depletion_and_decrease_does_not_refill():
    book = VisibleLiquidity()
    book.available(1, 100, 100, 1)
    book.consume(1, 100, 25)
    assert book.available(1, 101, 100, 2) == 25
    assert book.available(1, 100, 100, 3) == 0
    assert book.available(1, 100, 80, 4) == 0
    assert book.available(1, 100, 100, 5) == 5


def test_zero_liquidity_and_illegal_consumption():
    book = VisibleLiquidity()
    assert book.available(1, 100, 0, 1) == 0
    assert book.available(1, np.nan, 10, 2) == 0
    with pytest.raises(ValueError):
        book.consume(1, 100, 1)
    with pytest.raises(ValueError):
        book.available(1, 100, 0, 0)


def test_parent_minimum_not_charged_per_child():
    assert sum(
        commission_increment(1, i, 0.008, 0.35, "child") for i in range(10)
    ) == pytest.approx(3.5)
    assert sum(
        commission_increment(1, i, 0.008, 0.35, "parent") for i in range(10)
    ) == pytest.approx(0.35)
    assert sum(
        commission_increment(10, 10 * i, 0.008, 0.35, "parent") for i in range(10)
    ) == pytest.approx(0.8)


@pytest.mark.parametrize("model", ["linear", "square_root"])
def test_impact_fragmentation_does_not_remove_parent_cost(model):
    combined = incremental_impact(0, 100, 200, 0.02, 100000, 0.5, model)
    fragmented = sum(incremental_impact(i, 1, 200, 0.02, 100000, 0.5, model) for i in range(100))
    assert combined == pytest.approx(fragmented)
    assert incremental_impact(0, 100, 200, 0.02, 100000, 0, model) == 0


def test_impact_invalid_inputs():
    with pytest.raises(ValueError):
        incremental_impact(0, 10, 100, 0.02, 0, 0.5, "linear")


def test_lagged_history_never_uses_current_or_future_volume():
    daily = pd.DataFrame(
        {
            "date": pd.date_range("2026-04-01", periods=10).strftime("%Y-%m-%d"),
            "venue_volume": np.arange(10) + 100.0,
            "daily_rv": np.ones(10) * 0.02,
        }
    )
    before = lagged_forecasts(daily)
    daily.loc[5:, "venue_volume"] = 1e9
    after = lagged_forecasts(daily)
    pd.testing.assert_frame_equal(before.iloc[:6], after.iloc[:6])
    assert before.venue_volume_forecast.iloc[:5].isna().all()


def fixture():
    index = pd.date_range("2026-04-01 13:30:01", periods=240, freq="s", tz="UTC")
    frame = pd.DataFrame(
        {
            "nvda_mid": 100.0,
            "nvda_bid": 99.99,
            "nvda_ask": 100.01,
            "nvda_spread_bps": 2.0,
            "nvda_volume": 1000.0,
        },
        index=index,
    )
    quotes = pd.DataFrame(
        {
            "bid": 99.99,
            "ask": 100.01,
            "bid_size": 20.0,
            "ask_size": 20.0,
            "arrival": index + pd.Timedelta(milliseconds=500),
            "quote_observed": index,
        },
        index=index,
    )
    signal = pd.Series(np.nan, index=index)
    signal.iloc[0] = 1
    sigma = pd.Series(0.001, index=index)
    original = json.loads(Path("configs/final_strategy.json").read_text())
    original["strategy"]["horizon_seconds"] = 30
    original["risk"]["liquidation_seconds"] = 10
    policy = {
        "name": "unit_test",
        "schedule": "pov",
        "entry_seconds": 60,
        "fee_mode": "parent",
        "participation": 0.1,
    }
    return frame, quotes, signal, sigma, original, policy


def test_partial_entry_and_exact_cash_cost_accounting():
    args = fixture()
    row, fills = execute_parent(*args, 1.0, "2026-04-01")
    assert row["executed_shares"] == 5
    assert row["unfilled_target_shares"] > 0
    assert row["unresolved_shares"] == 0
    assert row["completed_trades"] == 1
    assert row["net_pnl"] == pytest.approx(
        row["gross_pnl"] - row["fees"] - row["slippage"] - row["spread_cost"] - row["borrow_cost"]
    )
    assert all(f["fill_ns"] - f["decision_ns"] == 500000000 for f in fills)
    assert fills[-1]["inventory"] == 0
    assert row["implementation_shortfall"] == pytest.approx(
        row["opportunity_cost"]
        + row["delay_path_shortfall"]
        + row["fees"]
        + row["slippage"]
        + row["spread_cost"]
        + row["borrow_cost"]
    )


def test_unresolved_exit_not_silently_marked_as_realized_profit():
    args = list(fixture())
    args[1]["bid_size"] = 0
    row, _ = execute_parent(*args, 1.0, "2026-04-01")
    assert row["unresolved_shares"] > 0
    assert np.isnan(row["net_pnl"]) and row["completed_trades"] == 0


def test_no_entry_after_exit_trigger_even_if_target_unfilled():
    args = list(fixture())
    args[0].iloc[10:, args[0].columns.get_loc("nvda_mid")] = 98
    row, fills = execute_parent(*args, 1.0, "2026-04-01")
    exit_first = next(f["decision_ns"] for f in fills if f["leg"] == "exit")
    assert not any(f["leg"] == "entry" and f["decision_ns"] >= exit_first for f in fills)
    assert row["exit_reason"] == "stop"


def test_future_perturbation_cannot_change_prior_fills():
    args = list(fixture())
    _, before = execute_parent(*args, 1.0, "2026-04-01")
    split = args[0].index[20]
    args[0].loc[split:, "nvda_mid"] = 110
    args[1].loc[split:, "ask"] = 111
    _, after = execute_parent(*args, 1.0, "2026-04-01")
    assert [f for f in before if f["decision_ns"] < split.value] == [
        f for f in after if f["decision_ns"] < split.value
    ]


def test_schedule_monotonic_and_frontloaded():
    assert release_fraction(10, 180, "frontloaded") > release_fraction(10, 180, "twap")
    assert release_fraction(180, 180, "frontloaded") == 1
    assert np.diff([release_fraction(i, 180, "twap") for i in range(200)]).min() >= 0


def test_decision_bound_does_not_expand_size_from_future_book():
    from ai_hft.institutional.visibility import decision_bounded_quotes

    frame = pd.DataFrame({"nvda_bid_size": [10.0, np.nan], "nvda_ask_size": [20.0, 40.0]})
    arrival = pd.DataFrame({"bid_size": [1000.0, 1000.0], "ask_size": [3000.0, 3000.0]})
    result = decision_bounded_quotes(frame, arrival)
    assert result.bid_size.iloc[0] == result.ask_size.iloc[0] == 10.0
    assert np.isnan(result.bid_size.iloc[1])
    assert arrival.bid_size.iloc[0] == 1000.0, "Input quote data must remain unchanged"


def test_short_borrow_and_short_cash_reconcile():
    args = list(fixture())
    args[2].iloc[0] = -1
    row, fills = execute_parent(*args, 1.0, "2026-04-01")
    assert row["borrow_cost"] > 0
    assert fills[-1]["inventory"] == 0
    assert row["net_pnl"] == pytest.approx(
        row["gross_pnl"] - row["spread_cost"] - row["slippage"] - row["fees"] - row["borrow_cost"]
    )


def test_extreme_gap_is_not_falsely_capped_at_nominal_risk():
    args = list(fixture())
    frame, quotes = args[:2]
    frame.loc[frame.index[10] :, ["nvda_mid", "nvda_bid", "nvda_ask"]] = [50.0, 49.99, 50.01]
    quotes.loc[quotes.index[10] :, ["bid", "ask"]] = [49.99, 50.01]
    row, _ = execute_parent(*args, 1.0, "2026-04-01")
    assert row["net_pnl"] < -25
    assert row["unresolved_shares"] == 0 and row["exit_reason"] == "stop"


def test_mandatory_session_liquidation_before_close():
    args = list(fixture())
    args[4]["strategy"]["horizon_seconds"] = 10000
    row, fills = execute_parent(*args, 1.0, "2026-04-01")
    assert row["exit_reason"] == "session" and row["unresolved_shares"] == 0
    assert fills[-1]["fill_ns"] < args[0].index[-1].value + 1000000000


def test_walkforward_never_uses_future_outcomes():
    from ai_hft.institutional.allocation import walkforward

    index = pd.bdate_range("2026-01-01", periods=100).strftime("%Y-%m-%d")
    rng = np.random.default_rng(5)
    panel = pd.DataFrame(
        rng.normal(1000, 100, size=(100, 3)), index=index, columns=[100, 500, 1000]
    )
    before, _ = walkforward(panel)
    split = index[80]
    panel.loc[split:] = 1e9
    after, _ = walkforward(panel)
    pd.testing.assert_frame_equal(
        before[before.date < split].reset_index(drop=True),
        after[after.date < split].reset_index(drop=True),
    )


def test_original_strategy_sources_and_configuration_remain_frozen():
    from hashlib import sha256

    record = json.loads(Path("configs/institutional/original_freeze.json").read_text())
    for name, expected in record["preserved_tracked_file_sha256"].items():
        if name.startswith("src/") or name == "configs/final_strategy.json":
            assert sha256(Path(name).read_bytes()).hexdigest() == expected, name
