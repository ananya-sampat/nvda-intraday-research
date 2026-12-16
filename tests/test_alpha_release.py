"""Public aggregate regression checks; no credentials or licensed inputs required."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_hft.alpha.evaluation import ADAPTIVE, INITIAL, MODELS
from ai_hft.alpha.mechanisms import PREDICTORS
from ai_hft.liquidity.analysis import impact_unit

ROOT = Path("results/alpha")


def table(name):
    return pd.read_csv(ROOT / "tables" / f"{name}.csv")


def test_publication_has_no_sessions_and_immutable_benchmarks(archived_omissions):
    data = json.loads((ROOT / "validation.json").read_text())
    for path, digest in data["artifacts"].items():
        file = Path(path)
        assert "private" not in file.parts
        if path in archived_omissions:
            assert not Path(path).exists()
            assert archived_omissions[path] == digest
            continue
        assert hashlib.sha256(file.read_bytes()).hexdigest() == digest
        if file.suffix == ".csv":
            g = pd.read_csv(file)
            assert not {"signal_ns", "decision_ns", "date", "mid", "trade_price"}.intersection(g)
            assert not np.isinf(g.select_dtypes("number").to_numpy()).any()
    ref = table("benchmarks").set_index("policy")
    assert (ref.sessions == 163).all()
    assert ref.at["small_ioc", "trades"] == 93
    assert ref.at["small_ioc", "net"] == pytest.approx(256.3027, abs=0.0001)
    assert ref.at["event_front", "trades"] == 120
    assert ref.at["event_front", "net"] == pytest.approx(178070.24362, abs=0.0001)
    assert ref.at["event_front", "y05"] == pytest.approx(92371.2894, abs=0.001)
    assert ref.at["event_front", "k25"] == pytest.approx(-13992.84823, abs=0.001)
    assert ref.at["event_10min", "mean_entry"] == pytest.approx(1904467.827, abs=0.001)


def test_equity_paths_include_idle_sessions_and_reconcile_to_csv():
    path = table("equity_blocks")
    perf = table("performance").query("period=='late'").set_index("strategy")
    for (strategy, scenario), g in path.groupby(["strategy", "scenario"]):
        assert g.sessions.sum() == g.through_session.max() == 79
        assert g.cumulative.iloc[-1] == pytest.approx(perf.at[strategy, scenario], abs=0.0001)
        assert (g.drawdown <= 1e-8).all()
        if scenario == "net":
            assert -g.worst_daily_drawdown_to_date.iloc[-1] == pytest.approx(
                perf.at[strategy, "drawdown_usd"], abs=0.0001
            )


def test_registry_complete_and_no_post_screen_promotions():
    records = [
        json.loads(line) for line in (ROOT / "experiment_registry.jsonl").read_text().splitlines()
    ]
    assert len(records) == len({r["id"] for r in records})
    assert all(r["historical_only"] for r in records)
    p = table("promotion").set_index("strategy")
    assert not p.loc[ADAPTIVE, "eligible"].any()
    assert not p.promoted.any()
    assert len(table("paired").query("family=='initial'")) == len(INITIAL) - 1
    assert len(table("feature_screen").query("period=='full'")) == 2 * len(PREDICTORS)
    assert len(table("forecast_family")) == 16
    assert len(table("archive_contrasts")) == 56


def test_chronological_score_support_no_zero_fill_outside_support():
    metrics = table("performance")
    assert not metrics.query("period in ['dev','full']").strategy.isin(MODELS).any()
    assert metrics.query("strategy=='cost_mean'").trades.eq(0).all()
    costs = table("execution_sensitivity")
    unsupported = costs[costs.k_missing > 0]
    assert len(unsupported) == 2 and set(unsupported.period) == {"full", "late"}
    assert unsupported.strategy.eq("clock_trend").all() and unsupported.request.eq(100000).all()
    assert unsupported.k25.isna().all()
    assert np.isfinite(unsupported.net).all()
    assert np.isfinite(costs.loc[costs.k_missing == 0, "k25"]).all()
    dates = pd.read_csv("results/evidence/training_counts.csv")
    assert dates.train_n.tolist() == [62, 77, 93, 108]
    assert (dates.train_end < dates.embargo_day).all()
    assert (dates.embargo_day.str[:7] < dates.month).all()


def test_shortfall_and_fragmentation_accounting():
    b = table("shortfall").query("not thin")
    np.testing.assert_allclose(b.fixed_gross + b.exit_path - b.timing_cost, b.gross, atol=1e-4)
    np.testing.assert_allclose(
        b.decision_gross - b.entry_shortfall - b.exit_shortfall - b.fees - b.borrow,
        b.net,
        atol=1e-4,
    )
    g = table("archive_policies")
    np.testing.assert_allclose(g.minimum_premium, g.fees - 0.016 * g.shares, atol=0.0001)
    np.testing.assert_allclose(g.no_minimum_y05, g.y05 + g.minimum_premium, atol=0.0001)
    assert g.minimum_premium.ge(-0.0001).all()
    assert (g.trades == g.groupby("strategy").trades.transform("first")).all()


def test_impact_integral_is_one_parent_per_leg_at_constant_price():
    ledger = pd.DataFrame({"signed_entry_qty": [60, 40, -30, -70], "mid": [100.0] * 4})
    expected = 2 * 100 * 100 * 0.02 * np.sqrt(100 / 1_000_000)
    assert impact_unit(ledger, 1_000_000, 0.02) == pytest.approx(expected)
    assert np.isnan(impact_unit(ledger, np.nan, np.nan))
