"""Artificial, isolated clock fixtures. No new historical or prospective prices."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_hft import alpha_forward as f
from ai_hft.alpha import shadow


def fixture_prefix(day="2030-01-02", minute=17, side=1, failed=False, attempt=16):
    t = pd.date_range(day + " 09:30:01", periods=minute * 60, freq="s", tz=f.TZ).as_unit("ns")
    m = np.full(len(t), 100.0)
    m[59] = 100.5
    m[4] = 200  # Intraminute excursions never enter the minute-end range.
    m[attempt * 60 - 1 :] = 100 + side
    if failed:
        m[(attempt + 1) * 60 - 1 :] = 100.5
    return pd.DataFrame(
        {
            "nvda_quote_available": t,
            "nvda_quote_ts_recv": t - pd.Timedelta(milliseconds=1),
            "nvda_quote_ts_event": t - pd.Timedelta(milliseconds=2),
            "nvda_quote_valid": True,
            "nvda_bid": m - 0.01,
            "nvda_ask": m + 0.01,
            "nvda_bid_size": 300.0,
            "nvda_ask_size": 100.0,
        },
        index=t,
    )


@pytest.mark.parametrize("side", [1, -1])
def test_forecast_requires_confirmation_and_the_correct_window(side):
    q = fixture_prefix(side=side)
    assert f.resolve(q.iloc[:-60]) is None
    record = f.resolve(q)
    assert record.status == "entry_intent" and record.side == side
    assert record.window_end_inclusive_ns == q.index[-61].value
    assert record.window_start_exclusive_ns == q.index[-301].value
    mids = (q.nvda_ask + q.nvda_bid).iloc[-300:-60] / 2
    expected = side * 1e4 * (0.01 * 0.5 / mids).mean()
    assert record.feature == pytest.approx(expected, abs=1e-10)
    q.loc[q.index[-60:], "nvda_bid_size"] = 0.1
    q.loc[q.index[:-300], "nvda_ask_size"] = 1e7
    assert f.resolve(q) == record
    last = fixture_prefix(minute=121, attempt=120, side=side)
    assert f.resolve(last.iloc[:-60]) is None and f.resolve(last).side == side
    assert f.resolve(fixture_prefix(minute=120, attempt=121)).status == "no_breakout"
    assert f.resolve(fixture_prefix(failed=True, side=side)).status == "acceptance_failed"


def test_no_implicit_future_access_or_late_messages():
    q = fixture_prefix()
    with pytest.raises(ValueError, match="extends beyond"):
        f.resolve(fixture_prefix(minute=18))
    with pytest.raises(ValueError, match="quote prefix"):
        f.resolve(q.assign(ret_1800=0.0))
    with pytest.raises(ValueError, match="late quote"):
        f.resolve(q.assign(nvda_quote_ts_recv=q.index + pd.Timedelta(nanoseconds=1)))
    with pytest.raises(ValueError, match="Stale"):
        f.resolve(q.assign(nvda_quote_ts_event=q.index - pd.Timedelta(seconds=3)))
    q.loc[q.index[-150], "nvda_quote_valid"] = False
    with pytest.raises(ValueError, match="Incomplete pre-confirmation"):
        f.resolve(q)
    with pytest.raises(ValueError, match="irregular"):
        f.resolve(q.drop(q.index[300:360]))


def test_forecast_seals_require_independently_stored_calendar_and_parameters(
    tmp_path, queue_test_only
):
    dates = pd.bdate_range("2030-01-02", periods=252).strftime("%Y-%m-%d").tolist()
    key = sha256(shadow.FREEZE.read_bytes()).hexdigest()
    ch = f.calendar_hash(dates)
    q = fixture_prefix()
    assert f.payload(q.iloc[:-60], dates, key, ch) is None
    rec = f.payload(q, dates, key, ch)
    assert rec["forecast"] == pytest.approx(shadow.predict(rec["feature"]))
    assert "actual" not in rec
    with pytest.raises(ValueError, match="calendar"):
        f.payload(q, dates, key, "invalid")
    with pytest.raises(ValueError, match="Parameters"):
        f.payload(q, dates, "invalid", ch)
    with pytest.raises(ValueError, match="Session not enrolled"):
        f.payload(fixture_prefix("2026-09-30"), dates, key, ch)
    with pytest.raises(ValueError, match="outcome"):
        f.write_once(tmp_path, {**rec, "actual": 0})
    token = f.write_once(tmp_path, rec)
    with pytest.raises(FileExistsError):
        f.write_once(tmp_path, rec)
    q.loc[q.index[-1], "nvda_ask_size"] += 10
    assert f.payload(q, dates, key, ch)["prefix_sha256"] != rec["prefix_sha256"]
    assert token == sha256((tmp_path / f"{dates[0]}.json").read_bytes()).hexdigest()


def test_complete_only_readout_uses_receipts_and_separate_outcomes(tmp_path, queue_test_only):
    dates = pd.bdate_range("2030-01-02", periods=252).strftime("%Y-%m-%d").tolist()
    key = sha256(shadow.FREEZE.read_bytes()).hexdigest()
    ch = f.calendar_hash(dates)
    seals = {}
    values = []
    for i, day in enumerate(dates):
        q = fixture_prefix(day, failed=i % 5 == 0)
        rec = f.payload(q, dates, key, ch)
        seals[day] = f.write_once(tmp_path, rec)
        values.append({"date": day, "intent_id": rec["intent_id"], "actual": rec["forecast"]})
    data = pd.DataFrame(values)
    result = f.sealed_score(tmp_path, dates, key, ch, seals, data)
    assert result["paired"] == 201 and result["gain"] == pytest.approx(1.0)
    with pytest.raises(ValueError, match="out-of-order"):
        f.sealed_score(tmp_path, dates, key, ch, seals, data.iloc[:-1])
    with pytest.raises(ValueError, match="receipt mismatch"):
        f.sealed_score(tmp_path, dates, key, ch, {**seals, dates[0]: "broken"}, data)
    with pytest.raises(ValueError, match="Unmatched"):
        f.sealed_score(tmp_path, dates, key, ch, seals, data.assign(intent_id="other"))
    data.loc[0, "actual"] = 5
    with pytest.raises(ValueError, match="idle day"):
        f.sealed_score(tmp_path, dates, key, ch, seals, data)


def test_historical_decisions_reconciled_to_prefixes(archived_omissions):
    report = json.loads(Path("results/alpha/review/prefix_audit.json").read_text())
    assert report["resolved"] == report["unresolved_one_minute_earlier"] == 163
    assert report["matched_features"] == 120
    assert report["valid_queue_endpoints"] == 240 * 120
    assert report["matched_lagged_daily_forecasts"] == 158
    assert report["max_abs_difference_bp"] < 1e-9
    for source, digest in report["source_sha256"].items():
        if source in archived_omissions:
            assert not Path(source).exists()
            assert archived_omissions[source] == digest
            continue
        assert sha256(Path(source).read_bytes()).hexdigest() == digest
