"""Append-only private per-session journal. One owner writes, dashboards read."""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .common import NAMES, ZERO, digest, dump, native

ANCHORED = {"start", "decision", "order_commit", "close", "failure"}
BUNDLED = {"submitted", "cancel_request", "risk_exit", "kill"}
SCHEMA = """
CREATE TABLE events (
  seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, sim_ns INTEGER NOT NULL,
  wall_ns INTEGER NOT NULL, payload BLOB NOT NULL, previous TEXT NOT NULL, hash TEXT UNIQUE NOT NULL
);
CREATE TABLE receipts (seq INTEGER PRIMARY KEY REFERENCES events(seq), proof BLOB NOT NULL);
CREATE TABLE dashboard (id INTEGER PRIMARY KEY CHECK(id=1), state BLOB NOT NULL);
CREATE UNIQUE INDEX one_kind ON events(kind) WHERE kind IN ('start','close','training','outcomes','failure');
"""


@contextmanager
def exclusive(directory: Path):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Another writer owns this session") from error
        yield


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    db.execute("PRAGMA query_only=ON")
    return db


def record_hash(seq, kind, t, wall, payload, previous):
    return digest(dump([seq, kind, t, wall, previous]) + b"\n" + payload)


class Journal:
    """File creation is exclusive. Interrupted sessions stay available for inspection."""

    def __init__(self, path, stream, *, witness=None):
        self.path = Path(path)
        self.stream = stream
        self.witness = witness
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        self.db = sqlite3.connect(self.path, timeout=4)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        for table in ("events", "receipts"):
            for verb in ("UPDATE", "DELETE"):
                self.db.execute(
                    f"CREATE TRIGGER no_{verb}_{table} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'immutable'); END"
                )
        self.count = 0
        self.head = ZERO
        self.anchor = ZERO
        self.ended = False
        self.last = 0
        self.seq_receipt = 0
        self.failed_receipt = False
        self.bundle = []

    def __enter__(self):
        return self

    def __exit__(self, typ, exc, tb):
        try:
            if not self.ended:
                reason = typ.__name__ if typ else "unexpected_stop"
                try:
                    self.failure(reason, max(1, self.last))
                except Exception:
                    if exc is None:
                        raise
                    # Leave the original exception intact, with any local failure record.
        finally:
            self.db.close()

    def record(self, kind, t, payload):
        if self.ended or t < self.last:
            raise ValueError(f"Closed or nonmonotonic journal at {kind}")
        self.last = int(t)
        blob = dump(payload)
        wall = time.time_ns()
        h = record_hash(self.count + 1, kind, int(t), wall, blob, self.head)
        self.db.execute(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?)",
            (self.count + 1, kind, int(t), wall, blob, self.head, h),
        )
        self.count += 1
        self.head = h
        if kind not in {"outcomes", "training", "close"} and (
            kind in ANCHORED or self.count % 256 == 0
        ):
            self.db.commit()
        if self.witness is not None and kind in BUNDLED:
            self.bundle.append((self.count, payload.get("arrival_ns")))
        if kind in ANCHORED and self.witness is not None:
            if self.failed_receipt:
                if kind == "failure":
                    return h  # local-only forensic record, never eligible for scoring
                raise RuntimeError("Independent audit already failed")
            try:
                proof = self.witness.seal(
                    self.stream, self.seq_receipt + 1, kind, h, self.anchor, wall
                )
            except BaseException:
                self.failed_receipt = True
                raise
            self.db.execute("INSERT INTO receipts VALUES (?,?)", (self.count, dump(proof)))
            self.anchor = digest(proof)
            self.seq_receipt += 1
            if kind != "close":
                self.db.commit()
        return h

    def commit_orders(self, t):
        """Commit all order/risk decisions for this tick before any later input.

        The witness receives just a chain head. The earliest simulated arrival is
        a hard deadline, regardless of the longer general timestamp timeout.
        """
        if not self.bundle:
            return
        seqs = [s for s, _ in self.bundle]
        due = min((d for _, d in self.bundle if d is not None), default=None)
        self.record("order_commit", t, {"sequences": seqs, "first_arrival_ns": due})
        self.bundle.clear()
        if due is not None:
            proof = json.loads(
                self.db.execute("SELECT proof FROM receipts WHERE seq=?", (self.count,)).fetchone()[
                    0
                ]
            )
            if max(time.time_ns(), proof["record"]["received_ns"]) >= due:
                raise RuntimeError("Independent order commitment missed simulated arrival")

    def publish(self, state):
        self.db.execute("INSERT OR REPLACE INTO dashboard VALUES(1,?)", (dump(native(state)),))
        self.db.commit()

    def flush(self):
        self.db.commit()

    def failure(self, reason, t):
        if self.ended:
            return
        try:
            self.record("failure", max(t, self.last), {"reason": reason})
        finally:
            self.db.commit()
            self.ended = True

    def finish(self, t, outcomes, training):
        if set(outcomes) != set(NAMES) or self.ended or self.bundle or self.failed_receipt:
            raise ValueError("All five outcomes required exactly once")
        self.db.commit()
        state = (self.count, self.head, self.last, self.anchor, self.seq_receipt)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            out = self.record("outcomes", t, outcomes)
            train = self.record("training", t, training)
            self.record("close", t, {"outcomes_sha256": out, "training_sha256": train})
            self.db.commit()
        except BaseException:
            self.db.rollback()
            self.count, self.head, self.last, self.anchor, self.seq_receipt = state
            raise
        self.ended = True


def inspect(path, *, witness=None, stream=None, online=False, forensic=False):
    """Recompute every link and, for live evidence, independently verify receipts."""
    if forensic and (online or witness is not None):
        raise ValueError("Forensic reads are untrusted and offline")
    db = readonly(path)
    prev = anchor = ZERO
    count = prior = anchors = 0
    result = {"terminal": None, "decisions": 0}
    links = {}
    bundle = []
    try:
        db.execute("BEGIN")
        proofs = dict(db.execute("SELECT seq,proof FROM receipts"))
        for seq, kind, t, wall, blob, previous, h in db.execute(
            "SELECT * FROM events ORDER BY seq"
        ):
            if (
                result["terminal"]
                or seq != count + 1
                or t < prior
                or previous != prev
                or h != record_hash(seq, kind, t, wall, blob, prev)
            ):
                raise ValueError("Journal ordering, integrity or terminal violation")
            count, prior, prev = seq, t, h
            if seq == 1 and kind != "start":
                raise ValueError("Start record missing")
            if kind == "start":
                start = result["start"] = json.loads(blob)
                if start.get("mode") == "live" and witness is None and not forensic:
                    raise ValueError("Live journal requires an independent verifier")
                if stream is not None and start.get("stream") != stream:
                    raise ValueError("Stream mismatch")
            if witness is not None and kind in BUNDLED:
                bundle.append((seq, json.loads(blob).get("arrival_ns")))
            if kind in ANCHORED and witness is not None:
                if seq not in proofs:
                    raise ValueError("Missing external receipt")
                proof = json.loads(proofs.pop(seq))
                witness.verify(proof, stream, anchors + 1, kind, h, anchor, wall)
                if kind == "order_commit":
                    due = min((d for _, d in bundle if d is not None), default=None)
                    if not bundle or json.loads(blob) != {
                        "sequences": [s for s, _ in bundle],
                        "first_arrival_ns": due,
                    }:
                        raise ValueError("Invalid order commitment")
                    if due is not None and proof["record"]["received_ns"] >= due:
                        raise ValueError("Late independent order commitment")
                    bundle.clear()
                if kind == "close" and bundle:
                    raise ValueError("Unsealed orders")
                anchor = digest(proof)
                anchors += 1
            if kind == "decision":
                result["decisions"] += 1
            if kind in ("outcomes", "training"):
                links[kind + "_sha256"] = h
                result[kind] = json.loads(blob)
            if kind in ("close", "failure"):
                result["terminal"] = kind
                if kind == "close":
                    if (
                        len(links) != 2
                        or links != json.loads(blob)
                        or set(result["outcomes"]) != set(NAMES)
                    ):
                        raise ValueError("Invalid session seal")
                else:
                    result["reason"] = json.loads(blob)["reason"]
        if proofs and not forensic:
            raise ValueError("Unlinked receipts")
        if online and (witness is None or not anchors or witness.head(stream) != anchor):
            raise ValueError("Remote witness head mismatch")
        if forensic:
            result["forensic_only"] = True
        if result["terminal"] != "close" or forensic:
            result.pop("training", None)
            result.pop("outcomes", None)
        return {
            **result,
            "head": prev,
            "records": count,
            "anchors": anchors,
            "receipt_head": anchor,
        }
    finally:
        db.close()


def snapshot(path):
    db = readonly(path)
    try:
        row = db.execute("SELECT state FROM dashboard WHERE id=1").fetchone()
        state = json.loads(row[0]) if row else {}
        last = db.execute("SELECT kind,wall_ns FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        return {
            **state,
            "last_record": last[0] if last else None,
            "recorded_ns": str(last[1]) if last else None,
        }
    finally:
        db.close()
