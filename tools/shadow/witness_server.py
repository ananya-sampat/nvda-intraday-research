"""Only for the independent custodian. Receive hashes, never market data."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import ssl
import subprocess
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ZERO = "0" * 64


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def hex64(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


class Registry:
    def __init__(self, database, key, clock=time.time_ns):
        self.db = sqlite3.connect(database)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS anchors(stream TEXT,n INTEGER,kind TEXT,hash TEXT,proof BLOB,PRIMARY KEY(stream,n))"
        )
        for verb in ("UPDATE", "DELETE"):
            self.db.execute(
                f"CREATE TRIGGER IF NOT EXISTS no_{verb} BEFORE {verb} ON anchors BEGIN SELECT RAISE(ABORT,'append only'); END"
            )
        self.key = key
        self.clock = clock

    def sign(self, body):
        signature = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(self.key)],
            input=canonical(body),
            check=True,
            capture_output=True,
            timeout=2,
        ).stdout
        return {"record": body, "signature": base64.b64encode(signature).decode("ascii")}

    def handle(self, endpoint, body):
        now = self.clock()
        if not isinstance(body, dict) or not hex64(body.get("stream")):
            raise ValueError("Invalid stream id")
        stream = body["stream"]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                "SELECT n,kind,hash,proof FROM anchors WHERE stream=? ORDER BY n DESC LIMIT 1",
                (stream,),
            ).fetchone()
            head = row[2] if row else ZERO
            if endpoint == "head" and set(body) == {"stream", "nonce"} and hex64(body["nonce"]):
                return self.sign({**body, "head": head})
            if endpoint != "anchor" or set(body) != {
                "stream",
                "number",
                "kind",
                "hash",
                "previous",
                "sent_ns",
            }:
                raise ValueError("Unexpected payload")
            if (
                not hex64(body["hash"])
                or type(body["sent_ns"]) is not int
                or type(body["number"]) is not int
            ):
                raise ValueError("Invalid types")
            if row and body["number"] == row[0]:
                saved = json.loads(row[3])
                if saved["record"] == {**body, "received_ns": saved["record"]["received_ns"]}:
                    return saved
                raise ValueError("Cannot replace a sealed record")
            if body["previous"] != head or body["number"] != (row[0] + 1 if row else 1):
                raise ValueError("Fork or replay")
            if body["kind"] not in (
                ("start", "enrollment")
                if not row
                else ("decision", "order_commit", "close", "failure")
            ):
                raise ValueError("Unexpected anchor")
            if row and (
                row[1] in ("close", "failure", "enrollment")
                or now < json.loads(row[3])["record"]["received_ns"]
            ):
                raise ValueError("Closed stream or clock reversal")
            if not -250_000_000 <= now - body["sent_ns"] <= 1_500_000_000:
                raise ValueError("Stale or future request")
            proof = self.sign({**body, "received_ns": now})
            data = canonical(proof)
            self.db.execute(
                "INSERT INTO anchors VALUES(?,?,?,?,?)",
                (stream, body["number"], body["kind"], hashlib.sha256(data).hexdigest(), data),
            )
            return proof


def serve(registry, secret, context, bind, port):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            token = self.headers.get("Authorization", "").encode()
            if not hmac.compare_digest(token, b"Bearer " + secret) or self.path not in (
                "/v1/head",
                "/v1/anchor",
            ):
                self.send_error(403)
                return
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 2048:
                    raise ValueError("Oversize")
                data = canonical(registry.handle(self.path[4:], json.loads(self.rfile.read(size))))
            except (ValueError, TypeError, KeyError, sqlite3.Error):
                self.send_error(409)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            return

        def setup(self):
            super().setup()
            self.connection.settimeout(3)

    with HTTPServer((bind, port), Handler) as http:
        http.socket = context.wrap_socket(http.socket, server_side=True)
        http.serve_forever()


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("database", "signer", "tls-cert", "tls-key"):
        p.add_argument("--" + option, type=Path, required=True)
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--port", type=int, default=9443)
    a = p.parse_args()
    secret = os.environ["NVDA_WITNESS_TOKEN"].encode()
    if len(secret) < 32 or a.signer.stat().st_mode & 0o077:
        raise ValueError("Require a protected signing key and a high-entropy bearer token")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(a.tls_cert, a.tls_key)
    serve(Registry(a.database, a.signer), secret, tls, a.bind, a.port)


if __name__ == "__main__":
    main()
