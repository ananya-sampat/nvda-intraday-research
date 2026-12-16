"""Decode two already examined vendor files through the real DBN callback decoder."""

from __future__ import annotations

import os
from pathlib import Path

import databento as db

from .common import PRIMARY, PRIVATE, ROOT, digest, file_hash, historical
from .engine import Engine
from .journal import Journal, exclusive, inspect
from .live import DatabentoAdapter
from .models import examined_history, forecast
from .replay import completed, core_hash, replay_model

DAYS = ("2026-08-03", "2026-11-27")


def locate(day):
    if day not in DAYS:
        raise ValueError("Only the two examined rehearsal dates can use raw DBN")
    filename = "xnas-itch-" + day.replace("-", "") + ".mbp-1.dbn.zst"
    files = set()
    seen = set()
    for root, dirs, names in os.walk(ROOT / "data/raw", followlinks=True):
        folder = Path(root).resolve()
        if folder in seen:
            dirs.clear()
            continue
        seen.add(folder)
        if filename in names:
            files.add((folder / filename).resolve())
    if len(files) != 1:
        raise ValueError(f"Need one local original {filename} under data/raw or its symlinks")
    return files.pop()


def map_from_metadata(metadata, s):
    if (
        metadata.dataset != "XNAS.ITCH"
        or str(metadata.schema) != "mbp-1"
        or str(metadata.stype_in) != "raw_symbol"
        or PRIMARY.symbol not in metadata.symbols
        or metadata.start > s.start
        or metadata.end is None
        or metadata.end < s.end
    ):
        raise ValueError("Mismatched source or incomplete session")
    intervals = [
        x
        for x in metadata.mappings[PRIMARY.symbol]
        if x["start_date"].isoformat() <= s.day < x["end_date"].isoformat()
    ]
    if len(intervals) != 1:
        raise ValueError("Ambiguous NVDA instrument")
    return int(intervals[0]["symbol"])


def checkpoint(day):
    source = {
        "engine": core_hash(),
        "adapter": file_hash(Path(__file__).with_name("live.py")),
        "driver": file_hash(__file__),
        "raw": file_hash(locate(day)),
        "status": "unavailable in historical MBP-1",
        "clock": "max(exchange,capture)",
    }
    return PRIVATE / "sdk" / digest(source) / day, source


def check_one(day, *, create=True):
    from .validation import compare

    s = historical(day)
    directory, source = checkpoint(day)
    with exclusive(directory):
        path, result = completed(directory)
        if not path:
            if not create:
                raise RuntimeError("Run scripts/shadow_sdk_check.py first")
            index = len(list(directory.glob("attempt-*.sqlite"))) + 1
            path = directory / f"attempt-{index:03d}.sqlite"
            store = db.DBNStore.from_file(locate(day))
            instrument = map_from_metadata(store.metadata, s)
            with Journal(path, "dbn/" + day) as log:
                e = Engine(
                    s, replay_model(day[:7]), forecast(examined_history(), day), log, source=source
                )
                adapter = DatabentoAdapter(e)
                # MBP-1 files lack status records. Reproduce ONLY the historical
                # no-status convention here. The live adapter starts unconfirmed.
                adapter.instrument = instrument
                adapter.trading = True
                for record in store:
                    if record.instrument_id != instrument:
                        continue
                    stamp = max(record.ts_recv, record.ts_event)
                    if s.start <= stamp < s.end:
                        adapter.inbound(record, stamp, stamp)
                e.finish()
            result = inspect(path)
        if result["start"]["source"] != source or result["start"]["mode"] != "replay":
            raise ValueError("Stale SDK rehearsal")
        counts, errors = compare(path, result, day)
        if errors:
            raise ValueError("Vendor callback discrepancy: " + ", ".join(sorted(set(errors))))
        return counts
