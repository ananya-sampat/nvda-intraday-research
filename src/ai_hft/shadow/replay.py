"""Streaming historical runner. No paid service and no prospective file path."""

from __future__ import annotations

import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path

import pyarrow as pa

from .common import (
    CONFIG,
    PRIVATE,
    ROOT,
    digest,
    event_file,
    file_hash,
    historical,
    history_days,
)
from .engine import Engine
from .journal import Journal, exclusive, inspect
from .market import replay_events
from .models import examined_history, forecast, monthly


def core_hash():
    files = [
        Path(__file__).parent / (x + ".py")
        for x in ("common", "models", "signals", "oms", "journal", "engine", "market", "replay")
    ]
    files += [ROOT / "configs/shadow/v2.json"]
    original = json.loads(
        (ROOT / "results/prospective-timing/validation_manifest.json").read_bytes()
    )
    for path, sha in original["frozen_code_and_configuration_sha256"].items():
        if file_hash(ROOT / path) != sha:
            raise ValueError(f"Original freeze changed: {path}")
    files += [
        ROOT / "src/ai_hft" / k for k in ("institutional/execution.py", "institutional/data.py")
    ]
    return digest(
        {
            "v2": {str(p.relative_to(ROOT)): file_hash(p) for p in files},
            "v1": original["freeze_sha256"],
        }
    )


def directory(mode, day, version=None):
    historical(day)
    if mode not in ("primary", "stress"):
        raise ValueError("Unknown policy")
    return PRIVATE / "replay" / (version or core_hash()) / mode / day


def completed(folder):
    # Only sealed sessions can be reused. Preserve all interrupted attempts.
    sealed = []
    for path in sorted(folder.glob("attempt-*.sqlite")):
        session_log = inspect(path)
        if session_log["terminal"] == "close":
            sealed.append((path, session_log))
    if len(sealed) > 1:
        raise ValueError("Multiple completed replays in one checkpoint")
    return sealed[0] if sealed else (None, None)


@lru_cache(maxsize=12)
def replay_model(month):
    return monthly(examined_history(), month, PRIVATE / "replay" / "models")


def run_one(mode, day, version, monitor=False):
    os.umask(0o077)
    pa.set_cpu_count(1)
    day_spec = historical(day)
    if version != core_hash():
        raise ValueError("Engine changed during rehearsal")
    folder = directory(mode, day, version)
    model = replay_model(day[:7])
    predicted = forecast(examined_history(), day)
    source = {"engine": version, "input": file_hash(event_file(day))}
    with exclusive(folder):
        path, done = completed(folder)
        if path:
            meta = done["start"]
            if (
                meta["source"] != source
                or meta["model"] != model.version
                or meta["forecast"] != predicted
            ):
                raise ValueError("Input or parameter drift. Preserve checkpoint.")
            return "cached"
        idx = len(list(folder.glob("attempt-*.sqlite"))) + 1
        path = folder / f"attempt-{idx:03d}.sqlite"
        with Journal(path, f"replay/{version}/{mode}/{day}") as log:
            engine = Engine(
                day_spec, model, predicted, log, mode=mode, source=source, monitor=monitor
            )
            for m in replay_events(day_spec, CONFIG["execution"][mode]["feed_delay_ms"]):
                engine.market(m)
            engine.finish()
            return "complete"


def scored_days():
    return [d for d in history_days() if d >= CONFIG["scored_first"]]


def run(modes, days, workers, monitor=False):
    if not 1 <= workers <= 6 or not days or not set(days) <= set(scored_days()):
        raise ValueError("Use 1–6 workers and dates in the archived scored sample")
    version = core_hash()
    tasks = [(mode, d, version, monitor) for mode in modes for d in days]
    print(f"Engine {version} | {len(tasks)} historical sessions", flush=True)
    if workers == 1:
        for i, args in enumerate(tasks, 1):
            print(i, *args[:2], run_one(*args), flush=True)
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(run_one, *args): args[:2] for args in tasks}
            failures = []
            for i, result in enumerate(as_completed(futures), 1):
                try:
                    print(i, *futures[result], result.result(), flush=True)
                except Exception as e:  # noqa: BLE001 - continue other days and fail the run below
                    failures.append(futures[result])
                    print(
                        "quarantined", futures[result], type(e).__name__, str(e)[:180], flush=True
                    )
            if failures:
                raise RuntimeError(f"{len(failures)} failed. Review the private journals.")
