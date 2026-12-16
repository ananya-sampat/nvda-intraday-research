"""No external service or keys. Exercise real signatures on disposable test ledgers."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from pathlib import Path
from runpy import run_path

import pytest

from ai_hft.shadow.common import MS, NAMES, NS, RESERVE, ZERO, digest
from ai_hft.shadow.journal import Journal, exclusive, inspect, readonly, snapshot
from ai_hft.shadow.recovery import recover
from ai_hft.shadow.witness import ReceiptError, Witness, public_hash

# The custodian service is deliberately independent of the installed research package.
Registry = run_path(str(Path(__file__).resolve().parents[1] / "tools/shadow/witness_server.py"))[
    "Registry"
]

ID = digest("unit test stream")


def zero():
    return {
        name: {
            "end_cash": RESERVE,
            "fills": 0,
            "orders": 0,
            "gross_pnl_usd": 0.0,
            "base_net_pnl_usd": 0.0,
            "commissions": 0.0,
            "spread": 0.0,
            "slippage": 0.0,
            "borrow": 0.0,
            "shares": 0,
            "sold": 0,
            "unresolved_shares": 0,
        }
        for name in NAMES
    }


@pytest.fixture
def remote(tmp_path, monkeypatch):
    # Signature generation, verification and receiver append rules use real code.
    # Requests are redirected to an in-process independent service fixture.
    priv = tmp_path / "fixture.key"
    pub = tmp_path / "fixture.pub"
    for args in (
        ["ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(priv)],
        ["ec", "-in", str(priv), "-pubout", "-out", str(pub)],
    ):
        subprocess.run(["openssl", *args], check=True, capture_output=True, timeout=5)
    registry = Registry(tmp_path / "other-store.sqlite", priv)
    client = Witness("https://custodian.example", pub, public_hash(pub))
    monkeypatch.setattr(client, "request", registry.handle)
    yield client, registry
    registry.db.close()


def begin(log, live=False):
    log.record(
        "start", 1, {"mode": "live" if live else "replay", "stream": ID, "session": "fixture"}
    )


@pytest.mark.parametrize("point", ["outcomes", "training", "close"])
def test_interrupted_final_transaction_never_leaks_partial_rows(tmp_path, monkeypatch, point):
    path = tmp_path / "atomic.sqlite"
    with pytest.raises(OSError, match="fault"), Journal(path, ID) as log:
        begin(log)
        original = log.record

        def fail_after_insert(k, t, payload):
            h = original(k, t, payload)
            if k == point:
                raise OSError("fault")
            return h

        monkeypatch.setattr(log, "record", fail_after_insert)
        log.finish(100, zero(), {"path": {"states": []}})
    verified = inspect(path)
    assert (
        verified["terminal"] == "failure"
        and "outcomes" not in verified
        and "training" not in verified
    )
    data = readonly(path)
    assert list(data.execute("select kind from events order by seq")) == [("start",), ("failure",)]
    data.close()
    with pytest.raises(FileExistsError):
        Journal(path, ID)


def test_immutable_rows_and_detect_rewritten_content(tmp_path):
    path = tmp_path / "test.sqlite"
    with Journal(path, ID) as log:
        begin(log)
        log.publish({"health": "up"})
        assert snapshot(path)["health"] == "up"
        log.finish(20, zero(), {"ok": True})
        with pytest.raises(ValueError, match="once"):
            log.finish(20, zero(), {})
    result = inspect(path)
    assert result["terminal"] == "close" and result["training"] == {"ok": True}
    assert not recover(path, result)["requires_reconciliation"]
    data = sqlite3.connect(path)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        data.execute("DELETE FROM events")
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        data.execute("UPDATE events SET kind='new'")
    data.rollback()
    data.execute("DROP TRIGGER no_UPDATE_events")
    data.execute("UPDATE events SET payload=? WHERE seq=1", (b"{}",))
    data.commit()
    data.close()
    with pytest.raises(ValueError, match="integrity"):
        inspect(path)


def test_locks_and_malformed_clocks(tmp_path):
    with exclusive(tmp_path), pytest.raises(RuntimeError, match="writer"), exclusive(tmp_path):
        pass
    with Journal(tmp_path / "new.sqlite", ID) as log:
        begin(log)
        with pytest.raises(ValueError, match="nonmonotonic"):
            log.record("other", 0, {})
        with pytest.raises(ValueError, match="five"):
            log.finish(3, {}, {})


def test_witness_seals_and_rejects_forks(remote, tmp_path):
    client, registry = remote
    assert client.head(ID) == ZERO
    path = tmp_path / "stream.sqlite"
    with Journal(path, ID, witness=client) as log:
        begin(log, True)
        log.record("decision", 2, {"action": "wait"})
        assert inspect(path, witness=client, stream=ID, online=True)["anchors"] == 2
        log.record("risk_exit", 3, {"reason": "test"})
        log.record("submitted", 3, {"arrival_ns": time.time_ns() + 500 * MS})
        with pytest.raises(ValueError):
            log.finish(4, zero(), {})
        log.commit_orders(3)
        log.finish(4, zero(), {})
    record = inspect(path, witness=client, stream=ID, online=True)
    assert record["terminal"] == "close" and record["anchors"] == 4
    assert record["receipt_head"] == client.head(ID)
    with pytest.raises(ValueError, match="independent"):
        inspect(path)
    with pytest.raises(ValueError, match="Stream mismatch"):
        inspect(path, witness=client, stream=ZERO)
    with pytest.raises(ValueError):
        client.seal(ID, 1, "start", ZERO, ZERO, time.time_ns())
    with pytest.raises(ValueError, match="Closed"):
        client.seal(ID, 5, "decision", ZERO, record["receipt_head"], time.time_ns())
    with pytest.raises(sqlite3.IntegrityError, match="append"):
        registry.db.execute("delete from anchors")
    registry.db.rollback()


def test_witness_crypto_timing_and_idempotence(remote, tmp_path, monkeypatch):
    client, registry = remote
    now = time.time_ns()
    proof = client.seal(ID, 1, "start", ZERO, ZERO, now)
    assert client.seal(ID, 1, "start", ZERO, ZERO, now) == proof
    with pytest.raises(ReceiptError, match="bind"):
        client.verify(proof, ID, 1, "decision", ZERO, ZERO, now)
    proof["record"]["received_ns"] += 1
    with pytest.raises(ReceiptError, match="signature"):
        client.verify(proof, ID, 1, "start", ZERO, ZERO, now)
    monkeypatch.setattr(registry, "clock", lambda: now + 3 * NS)
    with pytest.raises(ValueError, match="Stale"):
        client.seal(digest("another"), 1, "start", ZERO, ZERO, now)
    with pytest.raises(ReceiptError, match="pinned"):
        Witness("https://example.org", client.key, ZERO)
    with pytest.raises(ValueError, match="HTTPS"):
        Witness("http://localhost:9000", client.key, client.pinned)
    raw = Path(client.key).read_bytes()
    Path(client.key).write_bytes(raw + b"\n")
    with pytest.raises(ReceiptError):
        client.head(ID)


def test_remote_head_detects_local_truncation(remote, tmp_path):
    client, _ = remote
    path = tmp_path / "changed.sqlite"
    with Journal(path, ID, witness=client) as log:
        begin(log, True)
        log.record("decision", 2, {"action": "wait"})
        log.failure("fixture", 3)
    data = sqlite3.connect(path)
    for table in ("events", "receipts"):
        data.execute("DROP TRIGGER no_DELETE_" + table)
        data.execute("DELETE FROM " + table + " WHERE seq=3")
    data.commit()
    data.close()
    with pytest.raises(ValueError, match="head mismatch"):
        inspect(path, witness=client, stream=ID, online=True)


def test_unavailable_receipt_and_forensic_only_inspection(remote, monkeypatch, tmp_path):
    client, _ = remote
    path = tmp_path / "unsealed.sqlite"

    def refuse(*args):
        raise ReceiptError("proof unavailable")

    with pytest.raises(ReceiptError, match="unavailable"), Journal(path, ID, witness=client) as log:
        begin(log, True)
        monkeypatch.setattr(client, "seal", refuse)
        log.record("decision", 2, {"action": "wait"})
    with pytest.raises(ValueError, match="Missing external receipt"):
        inspect(path, witness=client, stream=ID)
    result = inspect(path, forensic=True)
    assert result["forensic_only"] and "outcomes" not in result
    assert result["terminal"] == "failure"
    with pytest.raises(ValueError, match="untrusted"):
        inspect(path, forensic=True, online=True)


def test_receipt_must_precede_ioc_arrival(remote, tmp_path):
    client, _ = remote
    path = tmp_path / "late.sqlite"
    with pytest.raises(RuntimeError, match="missed"), Journal(path, ID, witness=client) as log:
        begin(log, True)
        log.record("submitted", 2, {"arrival_ns": time.time_ns() - 10 * MS})
        log.commit_orders(2)
    assert inspect(path, forensic=True)["terminal"] == "failure"


def test_rollback_if_close_receipt_fails(remote, tmp_path, monkeypatch):
    client, _ = remote
    path = tmp_path / "offline.sqlite"
    with pytest.raises(TimeoutError), Journal(path, ID, witness=client) as log:
        begin(log, True)

        def lost(*args):
            raise TimeoutError

        monkeypatch.setattr(client, "seal", lost)
        log.finish(4, zero(), {"x": 4})
    record = inspect(path, forensic=True)
    assert record["records"] == 2 and record["terminal"] == "failure"
    data = readonly(path)
    assert (
        json.loads(data.execute("select payload from events where kind='failure'").fetchone()[0])[
            "reason"
        ]
        == "TimeoutError"
    )
    data.close()


def test_full_clock_decision_receipt_precedes_order_and_fill(remote, tmp_path, monkeypatch):
    """Exercise the live evidence path on an isolated fabricated clock, with no feed connection."""
    from types import SimpleNamespace

    from test_shadow_engine import DAY, LAG, T, event, model

    from ai_hft.shadow import journal
    from ai_hft.shadow.common import ORB
    from ai_hft.shadow.engine import Engine

    client, registry = remote
    path = tmp_path / "unit_only.sqlite"
    now = [DAY.start - 5 * NS]

    def clock():
        return now[0]

    registry.clock = clock
    monkeypatch.setattr(journal, "time", SimpleNamespace(time_ns=clock))
    with Journal(path, ID, witness=client) as log:
        e = Engine(DAY, model(), LAG, log, live=True, clock=clock)
        # Skip UI snapshots to keep the disposable test small.
        e.monitor = False
        for i in range(1, 23400):
            t = DAY.start + i * NS
            now[0] = t
            mid = 100 + 0.1 * ((i // 60) % 3) if i <= 900 else (100.3 if t < T + 2 * NS else 99.3)
            e.market(event(t, mid))
            e.advance(t)
            if t == T:
                assert e.obs.signal and not e.ports[ORB].pending
                assert client.head(ID) == log.anchor
                now[0] = t + 100 * MS
                e.market(event(now[0], mid, action="T", size=2000))
                now[0] = t + 500 * MS
                e.market(event(now[0], mid, ask=500))
                e.advance(now[0])
                assert e.ports[ORB].pending and not e.ports[ORB].shares
                assert client.head(ID) == log.anchor and not log.bundle
            if t == T + 2 * NS:
                now[0] = t + 100 * MS
                e.market(event(now[0], mid, action="T", size=1000))
                now[0] = t + 500 * MS
                e.advance(now[0])
        now[0] = DAY.end
        e.advance(DAY.end - 1)
        log.record("capture", DAY.end - 1, {"unit_test": True})
        e.finish()
    verified = inspect(path, witness=client, stream=ID, online=True)
    assert verified["terminal"] == "close"
    assert verified["outcomes"][ORB]["shares"] > 0
    assert verified["outcomes"][ORB]["exit_reason"] == "stop"
    inv = recover(path, verified)
    assert inv["verified_live_close"] and not inv["requires_reconciliation"]
    assert not recover(path, inspect(path, forensic=True))["verified_live_close"]
    with sqlite3.connect(path) as database:
        kinds = [r[0] for r in database.execute("select kind from events order by seq")]
    assert (
        kinds.index("decision")
        < kinds.index("submitted")
        < kinds.index("order_commit")
        < kinds.index("filled")
    )


def test_premarket_challenge_authenticates_signatures_and_tip(remote, tmp_path, monkeypatch):
    from ai_hft.shadow import witness
    from ai_hft.shadow.protocol import check_prior_chain

    client, _ = remote
    path = tmp_path / "earlier-day.sqlite"
    with Journal(path, ID, witness=client) as log:
        begin(log, True)
        log.record("decision", 2, {"action": "wait"})
        log.failure("fixture", 3)
    expected = inspect(path, witness=client, stream=ID, online=True)
    calls = []
    verify = witness.verify_signature

    def counted(*args):
        calls.append(args[1])
        verify(*args)

    monkeypatch.setattr(witness, "verify_signature", counted)
    assert expected == check_prior_chain(path, client, ID)
    assert len(calls) == 1 and calls[0]["head"] == expected["receipt_head"]
    assert "nonce" in calls[0]
    data = sqlite3.connect(path)
    data.execute("DROP TRIGGER no_UPDATE_receipts")
    packet = json.loads(data.execute("select proof from receipts where seq=3").fetchone()[0])
    packet["signature"] = "AAAA"
    data.execute("UPDATE receipts SET proof=? WHERE seq=3", (json.dumps(packet).encode(),))
    data.commit()
    data.close()
    with pytest.raises(ValueError, match="head mismatch"):
        check_prior_chain(path, client, ID)


def test_premarket_verification_cannot_fall_back_to_a_local_hash(remote, tmp_path, monkeypatch):
    from ai_hft.shadow.protocol import check_prior_chain

    client, _ = remote
    path = tmp_path / "unreachable.sqlite"
    with Journal(path, ID, witness=client) as log:
        begin(log, True)
        log.failure("unit", 2)

    def offline(*args):
        raise TimeoutError

    monkeypatch.setattr(client, "request", offline)
    with pytest.raises(TimeoutError):
        check_prior_chain(path, client, ID)
