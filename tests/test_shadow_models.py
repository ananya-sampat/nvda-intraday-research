"""Calendar, causality and strict post-close encoding regressions. Fixtures only."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from ai_hft.optimal_stopping import fit_stopping_models, stopping_decision
from ai_hft.shadow.common import (
    NS,
    ORB,
    PRIMARY,
    calendar,
    digest,
    dump,
    embargo,
    historical,
    immutable,
    native,
    prospective_calendar,
    session,
)
from ai_hft.shadow.models import (
    completed_training,
    forecast,
    monthly,
    training_arrays,
    training_sample,
)


def test_padded_single_day_and_holiday():
    normal = session("2026-08-03", full=True)
    assert normal.end - normal.start == 23400 * NS
    assert pd.Timestamp(normal.start, unit="ns", tz="UTC").hour == 13
    assert pd.Timestamp(session("2026-12-15").start, unit="ns", tz="UTC").hour == 14
    assert session("2026-11-27").end - session("2026-11-27").start == 12600 * NS
    for day in ("2026-11-27", "2026-12-25", "2026-12-12", "20260803"):
        with pytest.raises(ValueError):
            session(day, full=True)
    with pytest.raises(ValueError, match="examined history"):
        historical("2026-12-14")


def test_calendar_uses_new_york_enrollment_day():
    # 00:30 UTC is the preceding local evening. No calendar is enrolled here.
    days = prospective_calendar(datetime(2026, 12, 15, 0, 30, tzinfo=UTC))
    assert days[0]["day"] == "2026-12-15"
    assert len({d["day"] for d in days}) == 252
    assert all(d["end"] - d["start"] == 23400 * NS for d in days)
    assert "2026-12-24" not in {d["day"] for d in days}
    assert embargo("2026-12") == "2026-11-30"
    assert embargo("2027-01") == "2026-12-31"
    with pytest.raises(ValueError, match="timezone-aware"):
        prospective_calendar(datetime(2026, 12, 15))


def test_numpy_paths_are_valid_strict_json():
    assert json.loads(
        dump(
            native(
                {"a": np.array([3, np.nan]), "b": np.int64(13), "c": np.bool_(True), "d": np.inf}
            )
        )
    ) == {"a": [3, None], "b": 13, "c": True, "d": None}
    with pytest.raises(ValueError):
        dump({"bad": np.nan})
    day = "2026-08-03"
    start = session(day).start
    dates = pd.date_range(pd.Timestamp(start + NS, tz="UTC", unit="ns"), periods=3600, freq="s")
    frame = pd.DataFrame(
        {
            "mid": 100 + np.sin(np.arange(len(dates)) * 0.002) * 0.1,
            "quote_valid": True,
            "quote_age_ms": 30.0,
            "spread_bps": 2.0,
            "imbalance": 0.5,
            "volume": 12,
        },
        index=dates,
    )
    signal = {
        "signal_ns": np.int64(start + 1020 * NS),
        "direction": 1,
        "boundary": 100.0,
        "width": 0.5,
        "risk_qty": 200,
    }
    result = completed_training(
        day,
        frame,
        signal,
        {ORB: {"gross_pnl_usd": 2.0, "base_net_pnl_usd": 1.0, "entry_notional_usd": 20000}},
    )
    decoded = json.loads(dump(result))
    assert decoded["path"]["has_signal"]
    assert decoded["path"]["cost_bps"] == 0.5
    assert len(decoded["path"]["decision_ns"]) == 11
    assert decoded["path"]["states"][0][0] == 0
    assert decoded["daily"]["venue_volume"] == len(frame) * 12
    assert not completed_training(day, frame, None, {})["path"]["has_signal"]
    frame.loc[dates[1040], "mid"] = np.nan
    unavailable = completed_training(day, frame, signal, {})["path"]
    assert unavailable["training_label_unavailable"] and not unavailable["has_signal"]


def make_rows():
    dates = calendar(2026).sessions_in_range("2026-04-01", "2026-09-04")
    rows = {}
    r = np.random.default_rng(123)
    for i, ts in enumerate(dates):
        d = ts.date().isoformat()
        path = {
            "date": d,
            "has_signal": True,
            "states": r.normal(size=(11, 6)),
            "gross_values_bps": np.linspace(0, 10, 11) + r.normal(),
            "cost_bps": float(i % 7 + 1),
        }
        path["states"][:, 0] = np.arange(11)
        if i == 1:
            path["states"][2, 4] = np.nan
        rows[d] = {
            "instrument": PRIMARY.key,
            "path": path,
            "daily": {"date": d, "venue_volume": 200 + i, "daily_rv": 0.01},
            "hash": digest(d),
        }
    return rows


def test_subtract_each_training_days_cost_once():
    rows = make_rows()
    sample = training_sample(rows, "2026-08")
    x, y = training_arrays(sample)
    for i, a in enumerate(sample["sessions"]):
        np.testing.assert_allclose(y[i], np.array(a["gross_values_bps"]) - a["cost_bps"])
    assert x.shape[1:] == (11, 6)
    assert np.isnan(x[1, 2, 4])
    assert np.ptp([r["cost_bps"] for r in sample["sessions"]]) > 0
    with pytest.raises(ValueError, match="60"):
        training_sample(rows, "2026-05")


def test_train_only_monthly_transition_and_embargo(tmp_path):
    rows = make_rows()
    actual = monthly(rows, "2026-08", tmp_path)
    x, y = training_arrays(training_sample(rows, "2026-08"))
    ref = fit_stopping_models(x, y, alpha=10.0)
    for step in range(11):
        expect = stopping_decision(ref, x[1, step], step)
        got = actual.decide(x[1, step], step)
        assert expect["action"] == got["action"]
        for k in ("entry_value_bps", "continuation_value_bps"):
            assert expect[k] == pytest.approx(got[k], abs=1e-10)
    assert actual.decide(np.full(6, np.nan), 9)["action"] == "wait"
    assert actual.decide(np.full(6, np.nan), 10)["action"] == "abandon"
    assert actual.last < embargo("2026-08")
    for d in ("2026-07-31", "2026-08-03", "2026-09-01"):
        rows[d]["path"]["gross_values_bps"] += 1e4
        rows[d]["path"]["states"][:, 4] *= 1e3
    same = monthly(rows, "2026-08", tmp_path, verify_fit=True)
    assert (same.version, same.train_hash) == (actual.version, actual.train_hash)
    following = monthly(rows, "2026-09", tmp_path)
    assert following.count > actual.count and following.version != actual.version
    assert following.last < embargo("2026-09")
    rows[actual.last]["path"]["cost_bps"] = 13.0
    with pytest.raises(FileExistsError, match="immutable"):
        monthly(rows, "2026-08", tmp_path)


def test_model_refuses_altered_coefficients_even_with_new_self_hash(tmp_path):
    rows = make_rows()
    monthly(rows, "2026-08", tmp_path)
    file = tmp_path / PRIMARY.partition / "2026-08/model.json"
    packet = json.loads(file.read_bytes())
    packet["parameters"]["entry"][0]["intercept"] += 5
    file.write_bytes(dump(packet))
    with pytest.raises(ValueError, match="changed"):
        monthly(rows, "2026-08", tmp_path)
    packet["sha256"] = digest(packet["parameters"])
    file.write_bytes(dump(packet))
    with pytest.raises(FileExistsError):
        monthly(rows, "2026-08", tmp_path, verify_fit=True)


def test_lagged_impact_forecast_never_reads_current_day(tmp_path):
    rows = make_rows()
    f = forecast(rows, "2026-08-03")
    assert f["source_days"][-1] == "2026-07-31" and len(f["source_days"]) == 20
    rows["2026-08-03"]["daily"] = {}
    assert forecast(rows, "2026-08-03") == f
    with pytest.raises(ValueError, match="Insufficient"):
        forecast(rows, "2026-04-02")
    p = tmp_path / "immutable"
    immutable(p, b"ok")
    immutable(p, b"ok")
    with pytest.raises(FileExistsError):
        immutable(p, b"attempted replacement")
    assert p.read_bytes() == b"ok"
