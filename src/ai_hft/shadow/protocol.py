"""Separate v2 enrollment, historical provenance and session admission gates."""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from .common import (
    CONFIG,
    HIST,
    LSMC,
    NS,
    NY,
    OUT,
    PRIMARY,
    PRIVATE,
    ROOT,
    ZERO,
    digest,
    dump,
    file_hash,
    history_days,
    immutable,
    policy_id,
    prospective_calendar,
    session,
)
from .journal import Journal, exclusive, inspect
from .models import examined_history, forecast, monthly
from .recovery import recover
from .replay import core_hash
from .witness import Witness, public_hash

FREEZE = OUT / "freeze.json"
LIVE = PRIVATE / "live"
ENROLLMENT = LIVE / "enrollment.json"
STOP = PRIVATE / "HALT"
PROTOCOL = "NVDA-ORB-timing-v2"
REGISTRY_STREAM = digest({"protocol": PROTOCOL, "role": "enrollment"})


def freeze_payload():
    if PRIMARY.key != "XNAS.ITCH/NVDA":
        raise ValueError("This experiment registers NVDA only")
    checked = json.loads((OUT / "reconciliation.json").read_text())
    if (
        checked.get("primary_differences") != 0
        or checked["engine_sha256"] != core_hash()
        or any(checked["modes"][k]["sessions"] != 93 for k in ("primary", "stress"))
    ):
        raise ValueError("Reconciliation missing, incomplete, or obsolete")
    v1 = json.loads((ROOT / "results/prospective-timing/validation_manifest.json").read_text())
    names = set(v1["frozen_code_and_configuration_sha256"])
    names.update(
        [
            "results/prospective-timing/validation_manifest.json",
            "results/prospective-timing/historical_reproduction.csv",
            "configs/shadow/v2.json",
            "configs/shadow/requirements.txt",
            "docs/shadow/README.md",
            "docs/shadow/PROTOCOL.md",
            "docs/shadow/EXECUTION.md",
            "results/shadow/rehearsal_summary.csv",
            "results/shadow/reconciliation.json",
            "src/ai_hft/institutional/execution.py",
            "src/ai_hft/__init__.py",
            "src/ai_hft/institutional/__init__.py",
            "src/ai_hft/strategy/__init__.py",
        ]
    )
    names.update(
        [
            "src/ai_hft/" + p + ".py"
            for p in (
                "backtest/__init__",
                "backtest/continuation_audit",
                "backtest/engine",
                "backtest/execution",
                "backtest/metrics",
                "backtest/portfolio",
                "final_project",
                "liquidity/__init__",
                "strategy/risk",
                "strategy/signals",
            )
        ]
    )
    for pattern in (
        "src/ai_hft/shadow/*.py",
        "src/ai_hft/shadow/*.html",
        "scripts/shadow*.py",
        "tools/shadow/*.py",
        "tests/test_shadow*.py",
    ):
        names.update(str(p.relative_to(ROOT)) for p in ROOT.glob(pattern))
    hashes = {p: file_hash(ROOT / p) for p in sorted(names)}
    history = history_days()
    if len(history) != 177 or history[-1] != CONFIG["history_last"]:
        raise ValueError("Historical training baseline is incomplete")
    root = digest({d: file_hash(HIST / "session_paths" / f"{d}.json") for d in history})
    packages = [
        "numpy",
        "pandas",
        "scipy",
        "scikit-learn",
        "pyarrow",
        "exchange_calendars",
        "databento",
        "databento-dbn",
        "tzdata",
        "joblib",
        "threadpoolctl",
        "PyYAML",
        "zstandard",
    ]
    return {
        "protocol": PROTOCOL,
        "instrument": PRIMARY.key,
        "policy": policy_id(),
        "files": hashes,
        "examined_path_root": root,
        "versions": {**{k: version(k) for k in packages}, "python": sys.version.split()[0]},
        "v1_preserved": v1["freeze_sha256"],
        "rehearsal_engine": core_hash(),
        "evaluation": CONFIG["statistics"],
        "live_execution": CONFIG["execution"]["primary"],
        "calendar_rule": "First 252 full XNAS sessions strictly after independently receipted approval date in New York",
    }


def freeze():
    """Offline only. Does not touch any enrollment file or network."""
    content = freeze_payload()
    frozen = {"scope": "implementation only", "sha256": digest(content), "payload": content}
    immutable(FREEZE, (json.dumps(frozen, sort_keys=True, indent=2) + "\n").encode())
    return frozen["sha256"]


def check_freeze():
    recorded = json.loads(FREEZE.read_bytes())
    actual = freeze_payload()
    if recorded["payload"] != actual or recorded["sha256"] != digest(actual):
        raise ValueError("Implementation, dependencies, historical provenance or rules changed")
    return recorded["sha256"]


def witness_for(pinned):
    return Witness(
        os.environ["NVDA_WITNESS_URL"], Path(os.environ["NVDA_WITNESS_PUBLIC_KEY"]), pinned
    )


def register(approval, approve_key, confirmed=False):
    """Operator only, after explicit approval. Irreversible and distinct from v1."""
    if not confirmed or not approval or not approve_key:
        raise PermissionError("Explicit owner approval required")
    sha = check_freeze()
    if approval != sha or approve_key != public_hash(os.environ["NVDA_WITNESS_PUBLIC_KEY"]):
        raise PermissionError("Approve the exact code and independent signer first")
    witness = witness_for(approve_key)
    with exclusive(LIVE):
        if ENROLLMENT.exists() or witness.head(REGISTRY_STREAM) != ZERO:
            raise FileExistsError("A v2 registration already exists. Reconcile independently.")
        enrollment_ns = time.time_ns()
        now = datetime.fromtimestamp(enrollment_ns / NS, UTC)
        cal = prospective_calendar(now)
        first = cal[0]["day"]
        if first <= CONFIG["history_last"]:
            raise ValueError("History overlap")
        model = monthly(examined_history(), first[:7], LIVE / "models", verify_fit=True)
        # Allow no silent calendar roll across midnight while preparing the initial model.
        sent = time.time_ns()
        if now.astimezone(NY).date() != datetime.fromtimestamp(sent / NS, NY).date():
            raise RuntimeError("Registration crossed midnight")
        body = {
            "protocol": PROTOCOL,
            "instrument": PRIMARY.key,
            "policy": policy_id(),
            "approval_sha256": sha,
            "calendar": cal,
            "model": model.version,
            "training": model.train_hash,
            "signer_sha256": approve_key,
            "authorized_ns": sent,
            "origin": os.environ["NVDA_WITNESS_URL"],
        }
        root = digest(body)
        immutable(LIVE / "pending-enrollment.json", dump(body))
        proof = witness.seal(REGISTRY_STREAM, 1, "enrollment", root, ZERO, sent)
        if (
            prospective_calendar(datetime.fromtimestamp(proof["record"]["received_ns"] / NS, UTC))
            != cal
        ):
            raise ValueError("Receipt crossed calendar boundary. Quarantine this registration.")
        immutable(ENROLLMENT, dump({"body": body, "proof": proof}))
        return root


def load_enrollment(online=True):
    if not ENROLLMENT.is_file():
        raise PermissionError("v2 is not enrolled. No provider connection was opened.")
    doc = json.loads(ENROLLMENT.read_bytes())
    body = doc["body"]
    # The owner retains this digest outside the data directory at approval time.
    if digest(body) != os.environ.get("NVDA_ENROLLMENT_SHA256"):
        raise PermissionError("Missing or incorrect independently retained enrollment fingerprint")
    if body["instrument"] != PRIMARY.key or body["policy"] != policy_id():
        raise ValueError("Unapproved instrument or policy")
    if body["approval_sha256"] != check_freeze() or body["protocol"] != PROTOCOL:
        raise ValueError("Unapproved freeze")
    if os.environ["NVDA_WITNESS_URL"] != body["origin"]:
        raise ValueError("Witness origin changed")
    witness = witness_for(body["signer_sha256"])
    witness.verify(
        doc["proof"], REGISTRY_STREAM, 1, "enrollment", digest(body), ZERO, body["authorized_ns"]
    )
    time_at = datetime.fromtimestamp(doc["proof"]["record"]["received_ns"] / NS, UTC)
    if prospective_calendar(time_at) != body["calendar"]:
        raise ValueError("Calendar drift")
    if online and witness.head(REGISTRY_STREAM) != digest(doc["proof"]):
        raise ValueError("Enrollment anchor unavailable")
    return body, witness


def stream_id(body, day):
    return digest({"enrollment": digest(body), "date": day})


def live_day(body, day):
    s = session(day, full=True)
    if not any(d == vars(s) for d in body["calendar"]) or day <= CONFIG["history_last"]:
        raise ValueError("Outside the enrolled calendar")
    return s


def check_prior_chain(path, witness, stream):
    """Premarket only. A fresh signed tip authenticates all chained proof bytes.

    Each receipt links the digest of its signed predecessor. The independent
    receiver signs its own stored tip with an unpredictable verifier nonce.
    Keep this adapter private to the online-only check. Live acquisition,
    daily certification and final scoring verify every individual signature.
    """

    class Chain:
        verify = staticmethod(Witness.check_envelope)

        def head(self, requested):
            if requested != stream:
                raise ValueError("Wrong remote evidence stream")
            return witness.head(requested)

    return inspect(path, witness=Chain(), stream=stream, online=True)


def verified_prior(body, witness, before, *, verify_capture=False):
    """Only consume sealed past outcomes. Explicitly identify missing and quarantined days."""
    rows = dict(examined_history())
    valid = []
    missing = []
    checked_models = {}
    for d in body["calendar"]:
        day = d["day"]
        if day >= before:
            break
        if d["end"] >= time.time_ns():
            raise ValueError("Future or incomplete day")
        stream = stream_id(body, day)
        path = LIVE / day / "ledger.sqlite"
        if not path.exists():
            if witness.head(stream) != ZERO:
                raise RuntimeError("Independent session exists but the local record is missing")
            missing.append({"day": day, "reason": "no session recorded"})
            continue
        result = (
            inspect(path, witness=witness, stream=stream, online=True)
            if verify_capture
            else check_prior_chain(path, witness, stream)
        )
        start = result["start"]
        if (
            start["instrument"] != PRIMARY.key
            or start["policy"] != body["policy"]
            or start["mode"] != "live"
            or start["session"] != day
            or not start["simulated"]
            or start["execution"] != CONFIG["execution"]["primary"]
            or start["source"]["registration"] != digest(body)
        ):
            raise ValueError("Incorrect evidence provenance")
        recon = recover(path, result)
        if recon["requires_reconciliation"] or not result["terminal"]:
            raise RuntimeError("Unresolved ledger. Retain all evidence and halt pending review.")
        if result["terminal"] != "close":
            missing.append({"day": day, "reason": result.get("reason", "failed")})
            continue
        if not recon["verified_live_close"]:
            raise RuntimeError("No verified live close")
        if verify_capture:
            cap = recon["captures"][0]
            if (
                file_hash(path.parent / "stream.dbn") != cap["raw_sha256"]
                or file_hash(path.parent / "callback-clocks.bin") != cap["clock_sha256"]
            ):
                raise ValueError("Capture changed")
        if result["start"]["forecast"] != forecast(rows, day):
            raise ValueError("Lagged forecast drift")
        if day[:7] not in checked_models:
            checked_models[day[:7]] = monthly(rows, day[:7], LIVE / "models", verify_fit=True)
        model = checked_models[day[:7]]
        if (
            result["training"]["instrument"] != PRIMARY.key
            or result["training"]["daily"]["date"] != day
            or result["training"]["path"]["date"] != day
            or any(
                v["instrument"] != PRIMARY.key or v["session"] != day or k != v["strategy"]
                for k, v in result["outcomes"].items()
            )
        ):
            raise ValueError("Session labels or outcomes misdated")
        if (
            result["start"]["model"] != model.version
            or model.train_hash != result["start"]["training_sha256"]
        ):
            raise ValueError("Wrong causal monthly training sample")
        path_data = result["training"]["path"]
        steps = recon["steps"]
        if path_data.get("has_signal") and not steps:
            raise ValueError("Confirmed signal has no sequential decisions")
        for index, step in enumerate(steps):
            if index != step["step"] or (index and steps[index - 1]["action"] != "wait"):
                raise ValueError("Out-of-order LSMC trace")
            predicted = model.decide(step["state"], index)
            if any(predicted[k] != step[k] for k in predicted):
                raise ValueError("LSMC decision drift")
        if steps and steps[-1]["action"] == "wait":
            raise ValueError("Incomplete LSMC trajectory")
        rows[day] = {**result["training"], "hash": digest(result["training"])}
        # Compute the secondary diagnostic only in the terminal analysis.
        if verify_capture and steps and path_data.get("cost_bps") is not None:
            result["outcomes"][LSMC] = {
                **result["outcomes"][LSMC],
                "step0_forecast": steps[0]["entry_value_bps"],
                "step0_label": path_data["gross_values_bps"][0] - path_data["cost_bps"],
            }
        valid.extend(result["outcomes"].values())
    return rows, valid, missing


def admit(body, day, now):
    s = live_day(body, day)
    if now >= s.start or now < s.start - 60 * 60 * NS:
        raise PermissionError("Launch only in the hour before the scheduled open")
    return s


def live(day, *, authorized=False):
    """A separate explicit switch is required every day, even after signed enrollment."""
    if not authorized:
        raise PermissionError("Owner authorization for live market data is required")
    if STOP.exists():
        raise PermissionError("Kill switch present")
    body, witness = load_enrollment()
    s = admit(body, day, time.time_ns())
    stream = stream_id(body, day)
    root = LIVE / day
    from .engine import Engine
    from .live import run_authorized

    if not os.environ.get("DATABENTO_API_KEY"):
        raise PermissionError("No market data credentials supplied")
    with exclusive(root):
        if (root / "ledger.sqlite").exists() or witness.head(stream) != ZERO:
            raise FileExistsError("Do not restart an enrolled session")
        history, _, missing = verified_prior(body, witness, day)
        model = monthly(history, day[:7], LIVE / "models", verify_fit=True)
        if day[:7] == body["calendar"][0]["day"][:7] and (
            model.version != body["model"] or model.train_hash != body["training"]
        ):
            raise ValueError("Initial model mismatch")
        prediction = forecast(history, day)
        admit(body, day, time.time_ns())
        with Journal(root / "ledger.sqlite", stream, witness=witness) as log:
            engine = Engine(
                s,
                model,
                prediction,
                log,
                live=True,
                source={"registration": digest(body), "missing_prior": len(missing)},
            )
            run_authorized(engine, root, STOP, authorized=authorized)
        result = inspect(root / "ledger.sqlite", witness=witness, stream=stream, online=True)
        return recover(root / "ledger.sqlite", result)["verified_live_close"]
