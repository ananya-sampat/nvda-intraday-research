"""Frozen prospective-enrollment and append-only audit utilities.

This module handles the study boundary, not market-data interpretation. Decisions
and outcomes are stored separately so a future outcome cannot be edited into a
pre-outcome decision record. Licensed session data and ledgers remain private.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import exchange_calendars as xcals
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "results/prospective-timing/private"
FREEZE = PRIVATE / "freeze_manifest.json"
ENROLLMENT = PRIVATE / "enrollment.json"
DECISIONS = PRIVATE / "decisions.jsonl"
OUTCOMES = PRIVATE / "outcomes.jsonl"
FAILURES = PRIVATE / "failures.jsonl"
SPEC = ROOT / "configs/prospective-timing/corrected_spec.json"
PROTOCOL = ROOT / "reports/PROSPECTIVE_TIMING_PROTOCOL.md"
FROZEN_FILES = (
    "configs/prospective-timing/corrected_spec.json",
    "configs/optimal-stopping/frozen.json",
    "configs/institutional/research.json",
    "src/ai_hft/optimal_stopping.py",
    "src/ai_hft/optimal_stopping_router.py",
    "src/ai_hft/prospective_timing.py",
    "src/ai_hft/prospective_timing_metrics.py",
    "src/ai_hft/liquidity/router.py",
    "src/ai_hft/liquidity/tape.py",
    "src/ai_hft/liquidity/analysis.py",
    "src/ai_hft/data/databento_loader.py",
    "src/ai_hft/data/resample.py",
    "src/ai_hft/data/validate.py",
    "src/ai_hft/institutional/data.py",
    "src/ai_hft/strategy/opening_range.py",
    "scripts/run_optimal_stopping.py",
    "scripts/prospective_timing.py",
    "tests/test_prospective_timing.py",
    "pyproject.toml",
    "requirements-final.txt",
    "reports/PROSPECTIVE_TIMING_PROTOCOL.md",
    "src/ai_hft/prospective_timing.py",
)
STRATEGIES = (
    "frozen_orb_5m_original_clock",
    "delay_5m_fixed_signal_deadline",
    "lsmc_entry_only_fixed_signal_deadline",
    "immediate_entry_fixed_signal_deadline_control",
    "cash",
)


def utc_now() -> datetime:
    return datetime.now(UTC)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _full_session_calendar(enrolled_at: datetime, count: int = 252) -> list[dict[str, str]]:
    """Return the next 252 scheduled 6.5-hour XNAS sessions after enrollment date."""
    if enrolled_at.tzinfo is None:
        raise ValueError("Enrollment timestamp must be timezone aware")
    ny_date = pd.Timestamp(enrolled_at).tz_convert("America/New_York").date()
    start = pd.Timestamp(ny_date) + pd.Timedelta(days=1)
    end = start + pd.Timedelta(days=600)
    cal = xcals.get_calendar("XNAS", start=start, end=end)
    schedule = cal.schedule.loc[start:end]
    duration = (schedule["close"] - schedule["open"]).dt.total_seconds()
    full = schedule.loc[duration.eq(6.5 * 3600)].head(count)
    if len(full) != count:
        raise RuntimeError(f"Calendar returned only {len(full)} full sessions; need {count}")
    return [
        {
            "session": index.strftime("%Y-%m-%d"),
            "open_utc": row.open.isoformat(),
            "close_utc": row.close.isoformat(),
        }
        for index, row in full.iterrows()
    ]


def create_freeze(output: Path = FREEZE, now: datetime | None = None) -> dict:
    """Freeze protocol/code hashes and the fixed enrollment calendar, once only."""
    if output.exists() or ENROLLMENT.exists():
        raise FileExistsError("A freeze/enrollment already exists; preserve it and do not replace")
    now = now or utc_now()
    if now.tzinfo is None:
        raise ValueError("Freeze timestamp must be timezone aware")
    missing = [name for name in FROZEN_FILES if not (ROOT / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Cannot freeze; missing study files: {missing}")
    manifest = {
        "study": "prospective-nvda-entry-timing",
        "status": "protocol_frozen_before_enrollment",
        "frozen_at_utc": now.astimezone(UTC).isoformat(),
        "branch": "research/prospective-timing",
        "git_commit": _git_head(),
        "hash_algorithm": "sha256",
        "files": {name: sha256_file(ROOT / name) for name in FROZEN_FILES},
        "strategies": list(STRATEGIES),
        "calendar": _full_session_calendar(now),
        "calendar_rule": "first 252 scheduled full XNAS sessions strictly after the New York enrollment date; 6.5-hour regular sessions only",
        "outcomes_accessed": False,
    }
    first_month = manifest["calendar"][0]["session"][:7]
    initial_model = PRIVATE / "models" / f"entry_{first_month}.joblib"
    initial_sidecar = initial_model.with_suffix(".json")
    if not initial_model.is_file() or not initial_sidecar.is_file():
        raise FileNotFoundError(
            f"Fit the frozen prior-history model before enrollment: {initial_model}"
        )
    model_metadata = json.loads(initial_sidecar.read_text())
    if (
        model_metadata.get("target_month") != first_month
        or model_metadata.get("ridge_alpha") != 10.0
    ):
        raise ValueError("Initial month model metadata does not match the frozen procedure")
    manifest["initial_month_model"] = {
        "month": first_month,
        "model_sha256": sha256_file(initial_model),
        "metadata_sha256": sha256_file(initial_sidecar),
        "training_signature_sha256": model_metadata["training_signature_sha256"],
        "training_sessions": model_metadata["training_sessions"],
        "training_end": model_metadata["training_end"],
        "embargo_session": model_metadata["embargo_session"],
    }
    _atomic_json(output, manifest)
    return manifest


def create_enrollment(output: Path = ENROLLMENT, now: datetime | None = None) -> dict:
    """Record enrollment only when all frozen source hashes still match."""
    if not FREEZE.is_file():
        raise FileNotFoundError("Freeze manifest must exist before enrollment")
    if output.exists():
        raise FileExistsError("Enrollment is already recorded")
    now = now or utc_now()
    frozen = json.loads(FREEZE.read_text())
    mismatches = {
        name: {"frozen": digest, "current": sha256_file(ROOT / name)}
        for name, digest in frozen["files"].items()
        if digest != sha256_file(ROOT / name)
    }
    if mismatches:
        raise ValueError(f"Frozen file hashes changed; enrollment prohibited: {mismatches}")
    month_model = frozen["initial_month_model"]
    model_path = PRIVATE / "models" / f"entry_{month_model['month']}.joblib"
    metadata_path = model_path.with_suffix(".json")
    if (
        sha256_file(model_path) != month_model["model_sha256"]
        or sha256_file(metadata_path) != month_model["metadata_sha256"]
    ):
        raise ValueError("Initial month model changed after freeze; enrollment prohibited")
    calendar = _full_session_calendar(now)
    if calendar != frozen["calendar"]:
        raise ValueError("Enrollment calendar differs from the calendar frozen in the protocol")
    record = {
        "status": "enrolled",
        "enrolled_at_utc": now.astimezone(UTC).isoformat(),
        "freeze_sha256": sha256_file(FREEZE),
        "first_session": calendar[0]["session"],
        "last_session": calendar[-1]["session"],
        "scheduled_full_sessions": len(calendar),
        "outcomes_accessed": False,
    }
    _atomic_json(output, record)
    return record


def _git_head() -> str | None:
    import subprocess

    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".pending")
    temp.write_bytes(json.dumps(value, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n")
    temp.replace(path)


def _read_chain(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    previous = "0" * 64
    for line_no, line in enumerate(path.read_text().splitlines(), start=1):
        row = json.loads(line)
        digest = row.pop("record_sha256", None)
        if row.get("previous_sha256") != previous or digest != sha256_bytes(canonical_json(row)):
            raise ValueError(f"Hash chain invalid at {path}:{line_no}")
        row["record_sha256"] = digest
        records.append(row)
        previous = digest
    return records


def append_chained(path: Path, payload: dict, key_fields: tuple[str, ...]) -> dict:
    """Append immutable JSONL record; reject duplicate keys and nonfinite JSON values."""
    path.parent.mkdir(parents=True, exist_ok=True)
    records = _read_chain(path)
    key = tuple(payload.get(field) for field in key_fields)
    if any(tuple(row.get(field) for field in key_fields) == key for row in records):
        raise ValueError(f"Duplicate record key: {key}")
    previous = records[-1]["record_sha256"] if records else "0" * 64
    core = {"previous_sha256": previous, **payload}
    digest = sha256_bytes(canonical_json(core))
    record = {**core, "record_sha256": digest}
    with path.open("ab") as stream:
        stream.write(canonical_json(record) + b"\n")
    return record


def record_decision(payload: dict) -> dict:
    if not ENROLLMENT.is_file():
        raise FileNotFoundError("Cannot record a decision before prospective enrollment")
    _validate_session(payload["session"])
    if payload.get("strategy") not in STRATEGIES:
        raise ValueError("Unknown strategy in decision record")
    if payload["strategy"] == "cash" and payload.get("action") != "cash":
        raise ValueError("Cash benchmark must remain in cash")
    if payload.get("decision_at_utc") is None or payload.get("input_sha256") is None:
        raise ValueError("Decision requires decision_at_utc and a source-data hash")
    decision_time = pd.Timestamp(payload["decision_at_utc"])
    opened = pd.Timestamp(_calendar_row(payload["session"])["open_utc"])
    closed = pd.Timestamp(_calendar_row(payload["session"])["close_utc"])
    if decision_time.tzinfo is None or not opened <= decision_time.tz_convert("UTC") < closed:
        raise ValueError("Decision timestamp must be within its frozen session")
    payload = {**payload, "recorded_at_utc": utc_now().isoformat()}
    return append_chained(DECISIONS, payload, ("session", "strategy"))


def record_outcome(payload: dict) -> dict:
    if not ENROLLMENT.is_file():
        raise FileNotFoundError("Cannot record outcomes before enrollment")
    _validate_session(payload["session"])
    decision_rows = [
        row
        for row in _read_chain(DECISIONS)
        if row.get("session") == payload["session"]
        and row.get("strategy") == payload.get("strategy")
    ]
    if len(decision_rows) != 1:
        raise ValueError("Outcome must link to exactly one sealed pre-outcome decision")
    decision = decision_rows[0]
    if payload.get("decision_sha256") != decision["record_sha256"]:
        raise ValueError("Outcome references a different decision record")
    available_at = pd.Timestamp(payload["outcome_available_at_utc"])
    decision_at = pd.Timestamp(decision["decision_at_utc"])
    if available_at.tzinfo is None or decision_at.tzinfo is None or available_at <= decision_at:
        raise ValueError("Outcome availability must follow the decision timestamp")
    payload = {**payload, "recorded_at_utc": utc_now().isoformat()}
    return append_chained(OUTCOMES, payload, ("session", "strategy"))


def record_failure(payload: dict) -> dict:
    """Record a missing input or operational failure without inventing a return."""
    if not ENROLLMENT.is_file():
        raise FileNotFoundError("Cannot record an evaluation failure before enrollment")
    _validate_session(payload["session"])
    if payload.get("strategy") not in STRATEGIES:
        raise ValueError("Unknown strategy in failure record")
    if not payload.get("failure_code") or not payload.get("description"):
        raise ValueError("Failure records need a code and human-readable description")
    payload = {**payload, "recorded_at_utc": utc_now().isoformat()}
    return append_chained(FAILURES, payload, ("session", "strategy"))


def _calendar_row(session: str) -> dict:
    if not FREEZE.is_file():
        raise FileNotFoundError("No freeze manifest")
    rows = json.loads(FREEZE.read_text())["calendar"]
    matches = [row for row in rows if row["session"] == session]
    if len(matches) != 1:
        raise ValueError(f"Session not in frozen calendar: {session}")
    return matches[0]


def inspect_mbp1_file(path: Path, session: str) -> dict:
    """Validate an already-purchased local NVDA DBN file without changing it."""
    _validate_session(session)
    from ai_hft.data.databento_loader import inspect, open_store

    store = open_store(path)
    metadata = inspect(path, store)
    if metadata["dataset"] != "XNAS.ITCH" or metadata["schema"] != "mbp-1":
        raise ValueError("Expected Databento XNAS.ITCH MBP-1")
    if metadata["stype_in"] != "raw_symbol":
        raise ValueError("Expected raw_symbol input symbology")
    symbols = set(metadata["symbols"])
    if "NVDA" not in symbols:
        raise ValueError(f"NVDA absent from DBN metadata symbols: {sorted(symbols)}")
    if symbols - {"NVDA"}:
        raise ValueError(f"Unexpected symbols in single-name evaluation file: {sorted(symbols)}")
    start = pd.Timestamp(metadata["start"])
    end = pd.Timestamp(metadata["end_exclusive"]) if metadata["end_exclusive"] else None
    row = _calendar_row(session)
    opened, closed = pd.Timestamp(row["open_utc"]), pd.Timestamp(row["close_utc"])
    if end is None or start >= closed or end <= opened:
        raise ValueError("DBN metadata does not overlap the frozen evaluation session")
    return {
        **metadata,
        "session": session,
        "file_sha256": sha256_file(path),
        "schema_valid": True,
        "coverage_overlap_valid": True,
    }


def prepare_dbn_session(
    path: Path, session: str, output_root: Path | None = None, *, chunk_rows: int = 250_000
) -> dict:
    """Normalize one locally supplied session to private event and 1s feature files.

    The DBN source is read-only. Existing session outputs are never overwritten.
    This step makes no decisions and calculates no trading P&L.
    """
    import exchange_calendars as calendars

    from ai_hft.data.databento_loader import mbp_chunks, open_store
    from ai_hft.data.resample import one_second
    from ai_hft.data.validate import clean_session, normalize

    if chunk_rows < 1:
        raise ValueError("chunk_rows must be positive")
    source = Path(path).expanduser().resolve()
    metadata = inspect_mbp1_file(source, session)
    output_root = output_root or (PRIVATE / "sessions")
    destination = Path(output_root) / session
    if destination.exists():
        raise FileExistsError(
            f"Session output exists; preserve it and choose a new run id: {destination}"
        )
    cal = calendars.get_calendar("XNAS", start=session, end=session)
    day = cal.sessions_in_range(session, session)[0]
    opened, closed = cal.session_open(day), cal.session_close(day)
    store = open_store(source)
    shards = []
    rows = 0
    for raw in mbp_chunks(store, chunk_rows):
        events = normalize(raw, "receive", 0)
        events = events.loc[events["symbol"].eq("NVDA")]
        events = events.loc[events["ts_event"].ge(opened) & events["ts_event"].lt(closed)]
        if not events.empty:
            shards.append(events)
            rows += len(events)
    if not shards:
        raise ValueError(f"No in-session NVDA records in {source.name} for {session}")
    cleaned, counts = clean_session(pd.concat(shards, ignore_index=True))
    if not cleaned["available"].is_monotonic_increasing:
        raise ValueError("Normalized availability timestamps are not ordered")
    observation = one_second(cleaned, opened, closed, max_age_ms=2000)
    expected_seconds = int((closed - opened).total_seconds()) - 1
    if len(observation) != expected_seconds:
        raise ValueError("Resampled panel does not cover every regular-session decision second")
    features = pd.DataFrame(index=observation.index)
    features["nvda_mid"] = (observation["bid"] + observation["ask"]) / 2
    features["nvda_quote_valid"] = observation["quote_valid"].astype(bool)
    features["nvda_quote_age_ms"] = observation["quote_age_ms"].astype(float)
    features["nvda_spread_bps"] = (
        10_000 * (observation["ask"] - observation["bid"]) / features["nvda_mid"]
    )
    depth = observation["bid_size"] + observation["ask_size"]
    features["nvda_imbalance"] = (observation["bid_size"] - observation["ask_size"]) / depth
    features["nvda_volume"] = observation["volume"].astype(float)
    for name in ("bid", "ask", "bid_size", "ask_size"):
        features[f"nvda_{name}"] = observation[name]
    destination.mkdir(parents=True)
    event_path_out = destination / "NVDA.parquet"
    feature_path_out = destination / "features.parquet"
    cleaned.to_parquet(event_path_out, index=False)
    features.to_parquet(feature_path_out)
    result = {
        "session": session,
        "source_sha256": metadata["file_sha256"],
        "source_name": source.name,
        "source_bytes": metadata["bytes"],
        "dataset": metadata["dataset"],
        "schema": metadata["schema"],
        "stype_in": metadata["stype_in"],
        "symbols": metadata["symbols"],
        "coverage_start": metadata["start"],
        "coverage_end_exclusive": metadata["end_exclusive"],
        "symbol": "NVDA",
        "event_rows_before_deduplication": rows,
        **counts,
        "feature_rows": len(features),
        "valid_quote_seconds": int(features["nvda_quote_valid"].sum()),
        "event_output_sha256": sha256_file(event_path_out),
        "feature_output_sha256": sha256_file(feature_path_out),
    }
    _atomic_json(destination / "manifest.json", result)
    return result


def first_causal_orb(frame: pd.DataFrame, session_close: pd.Timestamp) -> dict | None:
    """Find the existing first confirmed ORB using only growing one-second prefixes.

    A NaN sentinel communicates the known scheduled close to the frozen strategy's
    cutoff calculation; it contains no future market observation.
    """
    from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig

    required = {"nvda_mid", "nvda_quote_valid", "nvda_quote_age_ms"}
    if not required.issubset(frame.columns) or not frame.index.is_monotonic_increasing:
        raise ValueError("Need ordered one-second NVDA mid/validity features")
    if frame.index.has_duplicates:
        raise ValueError("Duplicate decision timestamps")
    end = pd.Timestamp(session_close)
    if end.tz is None:
        raise ValueError("Session close must be timezone aware")
    strategy = OpeningRangeAcceptance(OpeningRangeConfig())
    minute_times = frame.index[(frame.index.second == 0) & (frame.index < end)]
    for stamp in minute_times:
        prefix = frame.loc[frame.index <= stamp]
        sentinel_time = end - pd.Timedelta(seconds=1)
        if sentinel_time <= stamp:
            sentinel_time = stamp + pd.Timedelta(seconds=1)
        sentinel = pd.DataFrame(
            {column: [np.nan] for column in frame.columns},
            index=pd.DatetimeIndex([sentinel_time], name=frame.index.name),
        )
        prefix = pd.concat([prefix, sentinel]).sort_index()
        sides, info = strategy.generate(prefix, liquidation_seconds=90)
        if info["status"] == "entry_intent":
            return {
                "signal_ns": int(sides.dropna().index[0].value),
                "direction": int(sides.dropna().iloc[0]),
                "boundary": float(
                    info["opening_high"] if int(sides.dropna().iloc[0]) > 0 else info["opening_low"]
                ),
                "width": float(info["opening_high"] - info["opening_low"]),
                "info": info,
            }
        if info["status"] == "acceptance_failed":
            return None
    return None


def causal_entry_state(
    frame: pd.DataFrame, signal_ns: int, direction: int, boundary: float, step: int
) -> np.ndarray:
    """Construct the frozen six-feature LSMC state at one minute using no later row."""
    if not 0 <= step <= 10 or direction not in {-1, 1}:
        raise ValueError("Invalid entry-state step or direction")
    from ai_hft.optimal_stopping import ENTRY_FEATURES, _rv_bps

    stamp = int(signal_ns + step * 60_000_000_000)
    index_ns = frame.index.as_unit("ns").asi8
    ix = int(np.searchsorted(index_ns, stamp, side="right") - 1)
    if ix < 0 or stamp - index_ns[ix] > 1_000_000_000:
        return np.full(len(ENTRY_FEATURES), np.nan)
    mid = frame["nvda_mid"].to_numpy(dtype=float)
    valid = frame["nvda_quote_valid"].to_numpy(dtype=bool)
    age = frame["nvda_quote_age_ms"].to_numpy(dtype=float)
    current = mid[ix]
    if (
        not valid[ix]
        or not np.isfinite(age[ix])
        or age[ix] > 2000
        or not np.isfinite(current)
        or current <= 0
    ):
        return np.full(len(ENTRY_FEATURES), np.nan)
    prior = mid[ix - 60] if ix >= 60 else np.nan
    return np.asarray(
        [
            float(step),
            direction * (current - boundary) / current * 10_000,
            direction * (current / prior - 1) * 10_000
            if np.isfinite(prior) and prior > 0
            else np.nan,
            _rv_bps(mid, ix),
            float(frame["nvda_spread_bps"].iloc[ix]),
            float(frame["nvda_imbalance"].iloc[ix]),
        ],
        dtype=float,
    )


def sequential_lsmc_decision(model, frame, signal_ns: int, direction: int, boundary: float) -> dict:
    """Evaluate entry/wait/abandon sequentially, stopping at its first entry/abandon."""
    from ai_hft.optimal_stopping import stopping_decision

    records = []
    for step in range(11):
        state = causal_entry_state(frame, signal_ns, direction, boundary, step)
        result = stopping_decision(model, state, step)
        record = {"step": step, **result}
        records.append(record)
        if result["action"] in {"enter", "abandon"}:
            return {"step": step if result["action"] == "enter" else None, "decisions": records}
    raise AssertionError("LSMC policy failed to terminate at its fixed horizon")


def _prefix_hash(frame: pd.DataFrame, decision_ns: int) -> str:
    prefix = frame.loc[frame.index.asi8 <= decision_ns]
    if prefix.empty:
        raise ValueError("No source observations precede decision")
    values = pd.util.hash_pandas_object(prefix, index=True).to_numpy().tobytes()
    return sha256_bytes(values)


def build_decisions(
    session: str,
    frame: pd.DataFrame,
    session_open: pd.Timestamp,
    session_close: pd.Timestamp,
    lsmc_model,
) -> list[dict]:
    """Build frozen strategy actions from causal prefixes; no future marks enter states."""
    opened, closed = pd.Timestamp(session_open), pd.Timestamp(session_close)
    if opened.tz is None or closed.tz is None or closed <= opened:
        raise ValueError("Session boundaries must be ordered timezone-aware timestamps")
    expected = pd.date_range(opened + pd.Timedelta(seconds=1), closed, freq="s", inclusive="left")
    if not frame.index.equals(expected):
        raise ValueError(
            "Feature session is incomplete, duplicated, misaligned, or not a full session"
        )
    opportunity = first_causal_orb(frame, closed)
    actions: dict[str, tuple[str, int, dict]] = {}
    if opportunity is None:
        # No-breakout is not knowable until the final allowed breakout plus confirmation.
        anchors = frame.index[(frame.index.second == 0) & (frame.index < closed)]
        eligible = anchors[(anchors - opened).total_seconds() / 60 <= 121]
        expected_cutoff = opened + pd.Timedelta(minutes=121)
        if eligible.empty or eligible[-1] != expected_cutoff:
            raise ValueError("Session lacks data through the frozen no-signal decision cutoff")
        decision_ns = int(eligible[-1].value)
        for name in STRATEGIES[:-1]:
            actions[name] = ("no_signal", decision_ns, {"direction": 0, "signal_ns": None})
    else:
        signal_ns = int(opportunity["signal_ns"])
        side = int(opportunity["direction"])
        from ai_hft.institutional.data import risk_quantity
        from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig

        source_config = json.loads((ROOT / "configs/institutional/research.json").read_text())
        sizing = OpeningRangeAcceptance(OpeningRangeConfig()).minute_features(frame)
        signal_time = pd.Timestamp(signal_ns, unit="ns", tz="UTC")
        sigma = float(sizing.loc[signal_time, "sizing_volatility"])
        risk_qty = risk_quantity(
            float(frame.loc[signal_time, "nvda_mid"]), sigma, 1000, source_config["original"]
        )
        fixed_decision = signal_ns + 300 * 1_000_000_000
        if fixed_decision >= int(closed.value):
            raise ValueError("Five-minute decision is outside session")
        lsmc = sequential_lsmc_decision(
            lsmc_model, frame, signal_ns, side, float(opportunity["boundary"])
        )
        lsmc_step = lsmc["step"]
        lsmc_time = signal_ns + (lsmc_step if lsmc_step is not None else 10) * 60_000_000_000
        common = {
            "direction": side,
            "signal_ns": signal_ns,
            "deadline_ns": signal_ns + 1800 * 1_000_000_000,
            "risk_qty": risk_qty,
            "boundary": float(opportunity["boundary"]),
            "width": float(opportunity["width"]),
        }
        actions = {
            "frozen_orb_5m_original_clock": ("enter", signal_ns, {**common, "delay_seconds": 0}),
            "delay_5m_fixed_signal_deadline": (
                "enter",
                fixed_decision,
                {**common, "delay_seconds": 300},
            ),
            "lsmc_entry_only_fixed_signal_deadline": (
                "enter" if lsmc_step is not None else "abandon",
                int(lsmc_time),
                {
                    **common,
                    "delay_seconds": int(lsmc_step * 60 if lsmc_step is not None else 600),
                    "lsmc_decisions": lsmc["decisions"],
                },
            ),
            "immediate_entry_fixed_signal_deadline_control": (
                "enter",
                signal_ns,
                {**common, "delay_seconds": 0},
            ),
        }
    actions["cash"] = ("cash", int(opened.value + 1_000_000_000), {"direction": 0})
    payloads = []
    for strategy, (action, decision_ns, detail) in actions.items():
        payloads.append(
            {
                "session": session,
                "strategy": strategy,
                "action": action,
                "decision_at_utc": pd.Timestamp(decision_ns, unit="ns", tz="UTC").isoformat(),
                "input_sha256": _prefix_hash(frame, decision_ns),
                "details": detail,
            }
        )
    return payloads


def fit_causal_monthly_model(
    target_session: str,
    history_directory: Path | None = None,
    model_directory: Path | None = None,
):
    """Fit/cache the frozen monthly entry model with a preceding-session embargo.

    Training observations are private session-path JSON checkpoints containing
    historical states/labels and base execution cost. Prospective paths may enter
    this directory only after their outcome record has been sealed.
    """
    import joblib

    from ai_hft.optimal_stopping import fit_stopping_models

    history_directories = (
        [
            ROOT / "results/optimal-stopping/private/session_paths",
            PRIVATE / "session_paths",
        ]
        if history_directory is None
        else [Path(history_directory)]
    )
    model_directory = model_directory or (PRIVATE / "models")
    month = target_session[:7]
    by_day = {}
    for directory in history_directories:
        for path_file in directory.glob("*.json"):
            day = path_file.stem
            if day in by_day:
                raise ValueError(f"Duplicate session-path source across history roots: {day}")
            by_day[day] = path_file
    month_start = pd.Timestamp(f"{month}-01")
    calendar = xcals.get_calendar(
        "XNAS", start=month_start - pd.Timedelta(days=10), end=month_start
    )
    prior_sessions = calendar.sessions_in_range(
        calendar.first_session, month_start - pd.Timedelta(days=1)
    )
    if prior_sessions.empty:
        raise ValueError("Could not identify the preceding XNAS embargo session")
    embargo_day = prior_sessions[-1].strftime("%Y-%m-%d")
    prior_files = []
    for day, path_file in sorted(by_day.items()):
        if day >= target_session or day[:7] >= month:
            continue
        prior_files.append((day, path_file, json.loads(path_file.read_text()).get("path", {})))
    train = []
    for day, path_file, row in prior_files:
        if day >= embargo_day or not row.get("has_signal"):
            continue
        cost = row.get("cost_bps")
        if cost is None or not np.isfinite(cost):
            continue
        train.append((day, path_file, row))
    train.sort(key=lambda item: item[0])
    if len(train) < 60:
        raise ValueError(f"Only {len(train)} eligible signal sessions; at least 60 required")
    signature = {
        "target_month": month,
        "embargo_session": embargo_day,
        "training_sessions": [item[0] for item in train],
        "training_path_sha256": {item[0]: sha256_file(item[1]) for item in train},
        "alpha": 10.0,
        "features": [
            "elapsed_minutes",
            "signed_distance_from_boundary_bps",
            "signed_1m_return_bps",
            "trailing_5m_realized_volatility_bps",
            "spread_bps",
            "top_of_book_imbalance",
        ],
    }
    signature_hash = sha256_bytes(canonical_json(signature))
    cache = model_directory / f"entry_{month}.joblib"
    sidecar = cache.with_suffix(".json")
    model_directory.mkdir(parents=True, exist_ok=True)
    if cache.exists() and sidecar.exists():
        metadata = json.loads(sidecar.read_text())
        if metadata.get("training_signature_sha256") != signature_hash:
            raise ValueError(f"Stale monthly model cache preserved: {cache}")
        return joblib.load(cache), metadata
    x = np.stack([np.asarray(row["states"], dtype=float) for _, _, row in train])
    y = np.stack(
        [
            np.asarray(row["gross_values_bps"], dtype=float) - float(row["cost_bps"])
            for _, _, row in train
        ]
    )
    model = fit_stopping_models(x, y, alpha=10.0)
    metadata = {
        "target_month": month,
        "training_sessions": len(train),
        "training_start": train[0][0],
        "training_end": train[-1][0],
        "embargo_session": embargo_day,
        "ridge_alpha": 10.0,
        "training_signature_sha256": signature_hash,
    }
    joblib.dump(model, cache)
    _atomic_json(sidecar, metadata)
    return model, metadata


def cache_completed_training_path(
    session: str,
    frame: pd.DataFrame,
    decision_details: dict | None,
    original_orb_outcome: dict,
) -> Path:
    """Create next-month LSMC labels only after all session outcomes are sealed."""
    from ai_hft.optimal_stopping import build_entry_path

    destination = PRIVATE / "session_paths" / f"{session}.json"
    if destination.exists():
        raise FileExistsError(f"Training path already exists and is immutable: {destination}")
    if decision_details is None:
        path = {"date": session, "has_signal": False}
    else:
        try:
            path = build_entry_path(
                frame,
                int(decision_details["signal_ns"]),
                int(decision_details["direction"]),
                float(decision_details["boundary"]),
                float(decision_details["width"]),
            )
        except (ValueError, IndexError):
            path = {"date": session, "has_signal": False, "training_label_unavailable": True}
        entry = float(original_orb_outcome.get("entry", 0.0))
        gross = float(original_orb_outcome.get("gross_pnl_usd", 0.0))
        net = float(original_orb_outcome.get("base_net_pnl_usd", 0.0))
        if path.get("has_signal"):
            path.update(
                {
                    "date": session,
                    "risk_qty": int(decision_details["risk_qty"]),
                    "cost_bps": (gross - net) / entry * 10_000 if entry > 0 else None,
                }
            )
    record = {
        "signature": {
            "features_sha256": sha256_bytes(
                pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes()
            ),
            "candidate_config_sha256": sha256_file(SPEC),
            "outcome_status": "completed",
        },
        "path": path,
    }
    _atomic_json(destination, record)
    return destination


def _validate_session(session: str) -> None:
    _calendar_row(session)


def audit() -> dict:
    decisions, outcomes = _read_chain(DECISIONS), _read_chain(OUTCOMES)
    failures = _read_chain(FAILURES)
    decision_keys = {(r["session"], r["strategy"]): r for r in decisions}
    for outcome in outcomes:
        key = (outcome["session"], outcome["strategy"])
        if (
            key not in decision_keys
            or outcome["decision_sha256"] != decision_keys[key]["record_sha256"]
        ):
            raise ValueError(f"Orphan/mismatched outcome record: {key}")
    return {
        "frozen": FREEZE.exists(),
        "enrolled": ENROLLMENT.exists(),
        "decision_records": len(decisions),
        "outcome_records": len(outcomes),
        "failure_records": len(failures),
        "outcomes_accessed": len(outcomes) > 0,
        "decision_chain_valid": True,
        "outcome_chain_valid": True,
    }
