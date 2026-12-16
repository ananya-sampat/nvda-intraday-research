from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from ai_hft.prospective_timing import (
    _full_session_calendar,
    _read_chain,
    append_chained,
    causal_entry_state,
    first_causal_orb,
    fit_causal_monthly_model,
)
from ai_hft.prospective_timing_metrics import evaluate_outcomes, max_t_moving_block_ci


def test_calendar_is_252_full_sessions_after_enrollment_date():
    from datetime import UTC, datetime

    enrolled = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)
    rows = _full_session_calendar(enrolled)
    assert len(rows) == 252
    assert rows[0]["session"] == "2026-12-15"
    assert rows[-1]["session"] > rows[0]["session"]
    assert all(row["close_utc"] > row["open_utc"] for row in rows)


def test_chained_records_are_immutable_and_unique(tmp_path):
    path = tmp_path / "decisions.jsonl"
    first = append_chained(
        path,
        {"session": "2026-12-15", "strategy": "orb", "action": "enter"},
        ("session", "strategy"),
    )
    assert first["previous_sha256"] == "0" * 64
    assert _read_chain(path)[0]["record_sha256"] == first["record_sha256"]
    with pytest.raises(ValueError, match="Duplicate"):
        append_chained(
            path,
            {"session": "2026-12-15", "strategy": "orb", "action": "skip"},
            ("session", "strategy"),
        )
    path.write_text(path.read_text().replace('"action":"enter"', '"action":"skip"'))
    with pytest.raises(ValueError, match="Hash chain invalid"):
        _read_chain(path)


def test_nonfinite_values_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        append_chained(
            tmp_path / "outcomes.jsonl",
            {"session": "2026-12-15", "strategy": "orb", "pnl": float("nan")},
            ("session", "strategy"),
        )


def test_protocol_spec_has_only_frozen_candidates():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = json.loads((root / "configs/prospective-timing/corrected_spec.json").read_text())
    assert spec["strategies"] == [
        "frozen_orb_5m_original_clock",
        "delay_5m_fixed_signal_deadline",
        "lsmc_entry_only_fixed_signal_deadline",
    ]
    assert spec["capital"]["reserve_usd"] == 2_500_000
    assert spec["capital"]["entry_request_ceiling_usd"] == 2_000_000
    assert spec["capital"]["risk_budget_usd"] == 25_000
    assert "learned exit" not in spec["strategies"]


def test_entry_state_ignores_observations_after_decision():
    index = pd.date_range("2026-12-15 14:30:00", periods=2000, freq="s", tz="UTC")
    mid = 100 + np.arange(len(index)) * 0.001
    frame = pd.DataFrame(
        {
            "nvda_mid": mid,
            "nvda_quote_valid": True,
            "nvda_quote_age_ms": 0.0,
            "nvda_spread_bps": 1.0,
            "nvda_imbalance": 0.1,
        },
        index=index,
    )
    signal = index[1200].value
    stamp_ix = 1200 + 5 * 60
    state = causal_entry_state(frame, signal, 1, 101.0, 5)
    changed = frame.copy()
    changed.loc[changed.index > index[stamp_ix], "nvda_mid"] *= 1.5
    changed_state = causal_entry_state(changed, signal, 1, 101.0, 5)
    np.testing.assert_allclose(state, changed_state, equal_nan=True)


def test_orb_signal_uses_only_prefix_through_acceptance():
    opened = pd.Timestamp("2026-12-15 14:30:00", tz="UTC")
    closed = pd.Timestamp("2026-12-15 21:00:00", tz="UTC")
    index = pd.date_range(opened + pd.Timedelta(seconds=1), closed, freq="s", inclusive="left")
    mid = np.full(len(index), 100.0)
    anchors = {
        pd.Timestamp("2026-12-15 14:35:00", tz="UTC"): 99.0,
        pd.Timestamp("2026-12-15 14:40:00", tz="UTC"): 101.0,
        pd.Timestamp("2026-12-15 14:46:00", tz="UTC"): 101.2,
        pd.Timestamp("2026-12-15 14:47:00", tz="UTC"): 101.4,
    }
    for stamp, value in anchors.items():
        mid[index.get_loc(stamp)] = value
    frame = pd.DataFrame(
        {
            "nvda_mid": mid,
            "nvda_quote_valid": True,
            "nvda_quote_age_ms": 0.0,
            "nvda_spread_bps": 1.0,
            "nvda_imbalance": 0.0,
        },
        index=index,
    )
    baseline = first_causal_orb(frame, closed)
    assert baseline is not None
    decision_time = list(anchors)[-1]
    assert pd.Timestamp(baseline["signal_ns"], unit="ns", tz="UTC") == decision_time
    altered = frame.copy()
    altered.loc[altered.index > decision_time, "nvda_mid"] = 1.0
    after_change = first_causal_orb(altered, closed)
    assert after_change is not None
    assert after_change["signal_ns"] == baseline["signal_ns"]
    assert after_change["direction"] == baseline["direction"]


def test_monthly_fit_excludes_last_prior_session_as_embargo(tmp_path):
    dates = pd.bdate_range("2026-04-01", periods=62)
    history = tmp_path / "paths"
    history.mkdir()
    x = np.arange(11 * 6, dtype=float).reshape(11, 6)
    for i, day in enumerate(dates):
        path = {
            "date": day.strftime("%Y-%m-%d"),
            "has_signal": True,
            "states": (x + i).tolist(),
            "gross_values_bps": (np.arange(11, dtype=float) + i / 10).tolist(),
            "cost_bps": 1.0,
        }
        (history / f"{path['date']}.json").write_text(json.dumps({"path": path}, allow_nan=False))
    (history / "2026-06-30.json").write_text(
        json.dumps({"path": {"date": "2026-06-30", "has_signal": False}})
    )
    _, metadata = fit_causal_monthly_model("2026-07-01", history, tmp_path / "models")
    assert metadata["training_sessions"] == 62
    assert metadata["embargo_session"] == "2026-06-30"
    assert metadata["training_end"] == dates[-1].strftime("%Y-%m-%d")


def test_paired_max_t_bootstrap_preserves_contiguous_blocks():
    t = np.arange(252)
    values = np.column_stack([1 + np.sin(t * 0.3), 0.5 + np.cos(t * 0.2)])
    result = max_t_moving_block_ci(values, draws=200, seed=7)
    assert result["paired_sessions"] == 252
    assert result["block_length_sessions"] == 5
    assert all(x > 0 for x in result["simultaneous_lower_usd"])


def test_success_gates_use_252_sessions_and_paired_cash_including_zero_days():
    dates = pd.bdate_range("2026-12-15", periods=252)
    calendar = [{"session": day.strftime("%Y-%m-%d")} for day in dates]
    rows = []
    for i, date in enumerate(dates):
        day = date.strftime("%Y-%m-%d")
        orb = 0.1 * np.sin(i * 0.2)
        for strategy, delta in [
            ("frozen_orb_5m_original_clock", 0.0),
            ("delay_5m_fixed_signal_deadline", 1.0 + 0.3 * np.sin(i * 0.4)),
            ("lsmc_entry_only_fixed_signal_deadline", 0.8 + 0.2 * np.cos(i * 0.3)),
            ("immediate_entry_fixed_signal_deadline_control", 0.0),
            ("cash", 0.0),
        ]:
            pnl = orb + delta if strategy != "cash" else 0.0
            rows.append(
                {
                    "session": day,
                    "strategy": strategy,
                    "status": "completed",
                    "gross_pnl_usd": pnl + 0.1,
                    "base_net_pnl_usd": pnl + 0.05,
                    "y05_net_pnl_usd": pnl,
                    "k25_net_pnl_usd": pnl - 0.1,
                    "shares": 10 if strategy != "cash" else 0,
                    "sold": 10 if strategy != "cash" else 0,
                    "desired_shares": 10 if strategy != "cash" else 0,
                    "unresolved_shares": 0,
                    "weighted_entry_delay_seconds": 100.0,
                    "holding_seconds": 600.0,
                    "entry_notional_usd": 1000.0 if strategy != "cash" else 0.0,
                    "exit_notional_usd": 1000.0 if strategy != "cash" else 0.0,
                    "cost_tolerance_bps": 0.0,
                }
            )
    metrics, stability, inference = evaluate_outcomes(calendar, rows)
    assert len(metrics) == 5
    assert inference["paired_sessions"] == 252
    assert set(stability.decision) == {"pass"}
