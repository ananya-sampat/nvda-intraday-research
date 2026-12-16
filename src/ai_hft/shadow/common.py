"""Shared clocks, strict encodings and immutable local files for v2."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "results/shadow"
PRIVATE = OUT / "private"
HIST = ROOT / "results/optimal-stopping/private"
CONFIG = json.loads((ROOT / "configs/shadow/v2.json").read_bytes())
SPEC = json.loads((ROOT / "configs/prospective-timing/corrected_spec.json").read_bytes())
ORIGINAL = json.loads((ROOT / "configs/institutional/research.json").read_bytes())["original"]
ORB, DELAY, LSMC = SPEC["strategies"]
CONTROL = "immediate_entry_fixed_signal_deadline_control"
CASH = "cash"
NAMES = (ORB, DELAY, LSMC, CONTROL, CASH)
NS = 1_000_000_000
MS = 1_000_000
NY = ZoneInfo("America/New_York")
SAFETY = CONFIG["safety"]
RESERVE = SPEC["capital"]["reserve_usd"]
ZERO = "0" * 64


def native(v):
    """Convert numpy types explicitly. Invalid input observations become JSON null."""
    if isinstance(v, np.ndarray):
        return native(v.tolist())
    if isinstance(v, np.generic):
        return native(v.item())
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: native(x) for k, x in v.items()}
    if isinstance(v, (tuple, list)):
        return [native(x) for x in v]
    return v


def dump(value) -> bytes:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(value) -> str:
    return hashlib.sha256(value if isinstance(value, bytes) else dump(value)).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def immutable(path: Path, data: bytes):
    """Fsync before exclusive publication, permitting identical concurrent producers."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        try:
            os.link(f.name, path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != data:
                raise FileExistsError(f"Refuse to replace immutable {path.name}") from None
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(f.name).unlink()


@dataclass(frozen=True, slots=True)
class Instrument:
    """Data identity only. No ticker can override a parameter or cost schedule.

    Sessions, prices and fees currently use the US listed-equity, USD, XNAS
    contract. Each instrument has its own feed adapter and evidence stream.
    """

    symbol: str
    dataset: str = "XNAS.ITCH"

    def __post_init__(self):
        if self.dataset != "XNAS.ITCH" or not re.fullmatch(r"[A-Z][A-Z0-9.+-]{0,19}", self.symbol):
            raise ValueError("Expected an XNAS equity raw symbol")

    @property
    def key(self):
        return self.dataset + "/" + self.symbol

    @property
    def partition(self):
        return digest(self.key)


PRIMARY = Instrument(CONFIG["symbol"], CONFIG["dataset"])


def policy_id():
    """Evidence of common parameters across instruments. Code is pinned separately."""
    return digest(
        {
            "signal": {k: v for k, v in ORIGINAL["strategy"].items() if k != "symbol"},
            "scaled_risk": ORIGINAL["risk"],
            "strategies": list(NAMES),
            "capital": SPEC["capital"],
            "entry": {**SPEC["entry"], "cost_hurdle": CONFIG["cost_label"]},
            "risk": SPEC["risk"],
            "router": SPEC["execution"],
            "timing": CONFIG["execution"],
            "safety": SAFETY,
        }
    )


@dataclass(frozen=True)
class Session:
    day: str
    start: int
    end: int


@lru_cache(maxsize=8)
def calendar(year: int):
    # Padded year also covers the December embargo for a January target.
    return xc.get_calendar("XNAS", start=f"{year - 1}-12-01", end=f"{year + 1}-01-31")


@lru_cache(maxsize=1024)
def session(day: str, full=False) -> Session:
    dt = date.fromisoformat(day)
    if dt.isoformat() != day:
        raise ValueError("Expected calendar date YYYY-MM-DD")
    cal = calendar(dt.year)
    if not cal.is_session(day):
        raise ValueError(f"{day} is not an XNAS session")
    start, end = cal.session_open(day).value, cal.session_close(day).value
    if full and end - start != 23_400 * NS:
        raise ValueError("Short sessions excluded from prospective scoring")
    return Session(day, int(start), int(end))


def prospective_calendar(enrolled_utc: datetime) -> list[dict]:
    if enrolled_utc.tzinfo is None:
        raise ValueError("Use a timezone-aware enrollment instant")
    d = enrolled_utc.astimezone(NY).date()
    days = []
    while len(days) < CONFIG["statistics"]["sessions"]:
        d += timedelta(days=1)
        if calendar(d.year).is_session(d.isoformat()):
            s = session(d.isoformat())
            if s.end - s.start == 23_400 * NS:
                days.append(vars(s))
    return days


def embargo(month: str) -> str:
    day = date.fromisoformat(month + "-01")
    return (
        calendar(day.year)
        .date_to_session(pd.Timestamp(day) - pd.Timedelta(days=1), direction="previous")
        .date()
        .isoformat()
    )


def historical(day: str) -> Session:
    if not CONFIG["history_first"] <= day <= CONFIG["history_last"]:
        raise ValueError("Replay is restricted to examined history through 2026-12-11")
    return session(day)


def history_days():
    return sorted(
        p.stem
        for p in (HIST / "session_paths").glob("*.json")
        if CONFIG["history_first"] <= p.stem <= CONFIG["history_last"]
    )


def event_file(day):
    historical(day)
    return ROOT / f"data/processed/research/run-{day}-{day}/events/{day}/{PRIMARY.symbol}.parquet"
