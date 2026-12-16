"""Statistical decisions on arithmetic fixtures. No prospective observations or registration."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from html.parser import HTMLParser

import pytest

from ai_hft.shadow import dashboard, protocol, scoring
from ai_hft.shadow.common import (
    CASH,
    DELAY,
    LSMC,
    NAMES,
    NS,
    ORB,
    PRIMARY,
    digest,
    dump,
    prospective_calendar,
)
from ai_hft.shadow.journal import Journal
from ai_hft.shadow.protocol import admit, live_day
from ai_hft.shadow.replay import directory


def calendar_fixture():
    return prospective_calendar(datetime(2024, 3, 4, 20, tzinfo=UTC))


def panels():
    dates = [d["day"] for d in calendar_fixture()]
    rows = []
    for i, d in enumerate(dates):
        for name in NAMES:
            # Unit fixtures check zero-day handling, calendar block limits and aliases.
            active = i % 3 != 0 and name != CASH
            y = 0.0 if not active else float((i % 7) - 3)
            if active and name in (DELAY, LSMC):
                y += (2 + (i % 5)) * (1 if name == DELAY else -1)
            rows.append(
                {
                    "instrument": PRIMARY.key,
                    "session": d,
                    "strategy": name,
                    "status": "completed",
                    "unresolved_shares": 0,
                    "shares": int(active),
                    "gross_pnl_usd": y,
                    "base_net_pnl_usd": y,
                    "y05_net_pnl_usd": y,
                    "k25_net_pnl_usd": y,
                    "side": (1 if i % 2 else -1) if active else 0,
                    "weighted_entry_delay_seconds": 300.0 * active,
                    "holding_seconds": 1500.0 * active,
                    "entry_notional_usd": 1000.0 * active,
                    "exit_notional_usd": 1000.0 * active,
                    "desired_shares": int(active),
                }
            )
    return dates, rows


def test_common_sessions_with_zero_days_and_two_simultaneous_comparisons():
    dates, rows = panels()
    other = next(r for r in rows if r["strategy"] == LSMC and r["shares"])
    other.update(step0_forecast=1.0, step0_label=-1.0)
    rows[-1]["k25_net_pnl_usd"] = None
    answer = scoring.calendar_analysis(dates, rows)
    assert answer["paired_sessions"] == 252
    assert [r["decision"] for r in answer["gates"]] == ["pass", "fail"]
    assert [r["completed_trades"] for r in answer["gates"]] == [168, 168]
    assert answer["inference"]["draws"] == 10000
    assert answer["inference"]["block_length_sessions"] == 5
    assert answer["inference"]["seed"] == 141226
    assert answer["inference"]["confidence"] == 0.95
    assert len(answer["inference"]["simultaneous_lower_usd"]) == 2
    by_name = {r["strategy"]: r for r in answer["metrics"]}
    assert by_name[CASH]["win_rate_traded_sessions"] is None
    assert by_name[CASH]["daily_sharpe"] is None
    assert by_name[CASH]["k25_net_pnl_usd"] is None
    assert by_name[ORB]["mean_holding_seconds"] == 1500.0
    assert answer["secondary"][LSMC]["step_zero"]["bias_bps"] == 2.0
    assert json.loads(dump(answer))["paired_sessions"] == 252


def test_one_sided_missing_data_excludes_the_day_without_calendar_compression():
    dates, rows = panels()
    for row in rows:
        if row["strategy"] == LSMC and row["session"] in dates[:4]:
            row["y05_net_pnl_usd"] = None
    answer = scoring.calendar_analysis(dates, rows)
    assert answer["paired_sessions"] == 248
    assert {r["coverage_sessions"] for r in answer["metrics"]} == {248}
    assert all(g["block_coverage_sessions"] == [59, 63, 63, 63] for g in answer["gates"])
    assert all(g["decision"] == "inconclusive" for g in answer["gates"])
    assert scoring.calendar_analysis(dates, [])["decision"] == "inconclusive"


def test_duplicate_foreign_or_unregistered_labels_rejected():
    dates, rows = panels()
    with pytest.raises(ValueError, match="252"):
        scoring.calendar_analysis(dates[1:], rows)
    with pytest.raises(ValueError, match="duplicate"):
        scoring.calendar_analysis(dates, [*rows, rows[-1]])
    with pytest.raises(ValueError, match="primary"):
        scoring.calendar_analysis(dates, [{**rows[0], "instrument": "OTHER"}])
    with pytest.raises(ValueError):
        directory("live", "2026-08-03")


def test_no_interim_analysis_or_anonymous_enrollment(tmp_path, monkeypatch):
    calls = []

    def stub(*, online):
        calls.append(online)
        return {"calendar": [{"end": 2**62}]}, None

    monkeypatch.setattr(scoring, "load_enrollment", stub)
    with pytest.raises(PermissionError, match="Interim"):
        scoring.analyze()
    assert calls == [False]
    monkeypatch.setattr(protocol, "ENROLLMENT", tmp_path / "fake.json")
    doc = {"body": {"scope": "test"}}
    protocol.ENROLLMENT.write_bytes(dump(doc))
    monkeypatch.delenv("NVDA_ENROLLMENT_SHA256", raising=False)
    with pytest.raises(PermissionError, match="retained"):
        protocol.load_enrollment(online=False)


def test_fixed_calendar_and_preopen_window():
    body = {"calendar": prospective_calendar(datetime(2026, 12, 14, 21, tzinfo=UTC))}
    s = live_day(body, "2026-12-15")
    assert admit(body, s.day, s.start - 100 * NS) == s
    with pytest.raises(PermissionError):
        admit(body, s.day, s.start)
    with pytest.raises(PermissionError):
        admit(body, s.day, s.start - 3601 * NS)
    with pytest.raises(ValueError):
        live_day(body, "2026-12-11")
    with pytest.raises(ValueError):
        live_day(body, "2026-12-24")


def test_implementation_freeze_is_offline_exclusive_and_fails_on_drift(tmp_path, monkeypatch):
    payload = {"version": "test", "n": 1}
    monkeypatch.setattr(protocol, "freeze_payload", lambda: dict(payload))
    monkeypatch.setattr(protocol, "FREEZE", tmp_path / "implementation.json")
    monkeypatch.setattr(protocol, "ENROLLMENT", tmp_path / "unused")
    assert protocol.freeze() == protocol.check_freeze() == digest(payload)
    assert not protocol.ENROLLMENT.exists()
    payload["n"] = 2
    with pytest.raises(ValueError, match="changed"):
        protocol.check_freeze()
    with pytest.raises(FileExistsError):
        protocol.freeze()


class HTMLAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = 0
        self.remote = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables += 1
        for key, value in attrs:
            if key in ("src", "href", "action"):
                self.remote.append(value)


def test_dashboard_private_read_only_escaped_and_self_contained(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "PRIVATE", tmp_path / "local")
    path = tmp_path / "db.sqlite"
    with Journal(path, "dummy") as log:
        log.record("start", 1, {"mode": "replay"})
        log.publish(
            {"status": "<risk>", "symbol": "FICT.A", "range": [100.0, 102.0], "price": 101.0}
        )
        before = log.head
        page = dashboard.export(path)
        assert log.head == before
        assert page.stat().st_mode & 0o077 == 0
    html = page.read_text()
    assert "FICT.A" in html and "&lt;risk&gt;" in html and "SIMULATED FILLS ONLY" in html
    assert "No broker" in html and "Historical replay" in html
    assert 'http-equiv="refresh"' in dashboard.render({}, True)
    assert "$symbol" not in html and "$rows" not in html
    parsed = HTMLAudit()
    parsed.feed(html)
    assert parsed.tables == 2 and not parsed.remote
    assert "Last snapshot" in dashboard.render({"live": True, "updated_ms": 1})
    assert "Quarantined" in dashboard.render({"last_record": "failure"})
