"""Remote receipts over TLS. Only digests, timing and opaque stream IDs leave the host."""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from .common import MS, SAFETY, dump


class ReceiptError(RuntimeError):
    pass


def public_hash(key):
    return hashlib.sha256(Path(key).read_bytes()).hexdigest()


def verify_signature(public, payload, signature):
    """OpenSSL supports the same P-256/SHA-256 proof on macOS and Linux."""
    with tempfile.NamedTemporaryFile() as sig:
        sig.write(base64.b64decode(signature, validate=True))
        sig.flush()
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", sig.name],
            input=dump(payload),
            capture_output=True,
            timeout=3,
            check=False,
        )
        if result.returncode:
            raise ReceiptError("Witness signature mismatch")


def anchor(stream, number, kind, head, previous, wall):
    return {
        "stream": stream,
        "number": number,
        "kind": kind,
        "hash": head,
        "previous": previous,
        "sent_ns": wall,
    }


class Witness:
    def __init__(self, base_url, public_key, pinned):
        loc = urlsplit(base_url)
        if (
            loc.scheme != "https"
            or not loc.hostname
            or loc.path not in ("", "/")
            or loc.username
            or loc.password
            or loc.query
            or loc.fragment
            or loc.hostname in ("localhost", "127.0.0.1", "::1")
        ):
            raise ValueError("An independently operated HTTPS witness origin is required")
        if public_hash(public_key) != pinned:
            raise ReceiptError("Wrong pinned witness key")
        self.key = Path(public_key)
        self.pinned = pinned
        self.loc = loc

    def request(self, path, data):
        token = os.environ.get("NVDA_WITNESS_TOKEN", "")
        if len(token) < 32:
            raise ReceiptError("Set NVDA_WITNESS_TOKEN through a private secret provider")
        conn = http.client.HTTPSConnection(self.loc.hostname, self.loc.port or 443, timeout=1.5)
        try:
            conn.request(
                "POST",
                "/v1/" + path,
                dump(data),
                {"Content-Type": "application/json", "Authorization": "Bearer " + token},
            )
            resp = conn.getresponse()
            if resp.status != 200:
                raise ReceiptError("Witness did not acknowledge the record")
            body = resp.read(8193)
            if len(body) > 8192:
                raise ReceiptError("Receipt too large")
            return json.loads(body)
        finally:
            conn.close()

    @staticmethod
    def check_envelope(proof, stream, number, kind, head, previous, wall):
        """Check the link itself. Authenticity must be established separately."""
        expected = anchor(stream, number, kind, head, previous, wall)
        if (
            not isinstance(proof, dict)
            or not isinstance(proof.get("record"), dict)
            or type(proof["record"].get("received_ns")) is not int
            or not isinstance(proof.get("signature"), str)
        ):
            raise ReceiptError("Malformed receipt")
        if set(proof) != {"record", "signature"} or proof["record"] != {
            **expected,
            "received_ns": proof["record"].get("received_ns"),
        }:
            raise ReceiptError("Receipt does not bind this exact event and predecessor")
        gap = proof["record"]["received_ns"] - wall
        if not -SAFETY["max_clock_skew_ms"] * MS <= gap <= SAFETY["max_decision_receipt_ms"] * MS:
            raise ReceiptError("Witness clock or latency outside bound")

    def verify(self, proof, stream, number, kind, head, previous, wall):
        self.check_envelope(proof, stream, number, kind, head, previous, wall)
        if public_hash(self.key) != self.pinned:
            raise ReceiptError("Witness key was replaced")
        verify_signature(self.key, proof["record"], proof["signature"])

    def seal(self, stream, number, kind, head, previous, wall):
        started = time.monotonic_ns()
        proof = self.request("anchor", anchor(stream, number, kind, head, previous, wall))
        self.verify(proof, stream, number, kind, head, previous, wall)
        if time.monotonic_ns() - started > SAFETY["max_decision_receipt_ms"] * MS:
            raise ReceiptError("Late receipt. Stop processing.")
        return proof

    def head(self, stream):
        challenge = secrets.token_hex(32)
        packet = self.request("head", {"stream": stream, "nonce": challenge})
        record = packet["record"]
        if (
            public_hash(self.key) != self.pinned
            or record["nonce"] != challenge
            or record["stream"] != stream
        ):
            raise ReceiptError("Invalid witness challenge response")
        verify_signature(self.key, record, packet["signature"])
        return record["head"]
