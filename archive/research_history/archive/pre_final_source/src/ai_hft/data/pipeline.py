"""Stage DBN chunks on disk, then process one Nasdaq session at a time."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import date
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import yaml

from ai_hft.data.align import align
from ai_hft.data.databento_loader import SYMBOLS, discover, inspect, mbp_chunks, open_store
from ai_hft.data.resample import one_second
from ai_hft.data.validate import clean_session, normalize

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    raw_dir: str
    processed_dir: str
    start: str
    end: str
    chunk_rows: int = 250_000
    processing_latency_ms: int = 0
    max_quote_age_ms: int = 2000
    clock: str = "receive"
    corporate_actions: str | None = None

    @classmethod
    def load(cls, path: Path, **overrides: str | None) -> "Settings":
        settings = yaml.safe_load(path.read_text())
        settings.update({key: value for key, value in overrides.items() if value is not None})
        return cls(**settings)

    def __post_init__(self) -> None:
        if date.fromisoformat(self.start) > date.fromisoformat(self.end):
            raise ValueError("start must be on or before end.")
        if self.chunk_rows < 1 or self.max_quote_age_ms < 1:
            raise ValueError("chunk_rows and max_quote_age_ms must be positive.")
        if self.clock not in {"receive", "exchange"} or self.processing_latency_ms < 0:
            raise ValueError("Invalid availability clock or negative processing latency.")


def session_hours(start: str, end: str) -> dict[str, tuple[pd.Timestamp, pd.Timestamp]]:
    """Use actual US equity session dates, including early closes and DST."""
    import exchange_calendars as xcals

    calendar = xcals.get_calendar("XNAS")
    sessions = calendar.sessions_in_range(start, end)
    return {
        day.strftime("%Y-%m-%d"): (calendar.session_open(day), calendar.session_close(day))
        for day in sessions
    }


def stage(
    settings: Settings,
    paths: list[Path],
    folder: Path,
    hours: dict[str, tuple[pd.Timestamp, pd.Timestamp]],
) -> list[dict]:
    """Write bounded per-symbol, per-day shards and audit source record order."""
    sources = []
    day_labels = {pd.Timestamp(day): day for day in hours}
    if not hours:
        return sources
    start_bound = hours[min(hours)][0]
    end_bound = hours[max(hours)][1]
    for file_number, path in enumerate(paths):
        store = open_store(path)
        source = inspect(path, store)
        first = pd.Timestamp(source["start"])
        last_date = pd.Timestamp(source["end_exclusive"]) if source["end_exclusive"] else None
        if first >= end_bound or (last_date is not None and last_date <= start_bound):
            continue
        sources.append(source)
        source.update(
            mapped_rows_in_range=0,
            event_time_regressions=0,
            receive_time_regressions=0,
            decoded_rows=0,
            unmapped_rows=0,
        )
        last: dict[tuple[str, str], pd.Timestamp] = {}
        for batch_number, raw in enumerate(mbp_chunks(store, settings.chunk_rows)):
            source["decoded_rows"] += len(raw)
            if "symbol" in raw:
                source["unmapped_rows"] += int(raw["symbol"].fillna("").eq("").sum())
            events = normalize(raw, settings.clock, settings.processing_latency_ms)
            dates = events["ts_event"].dt.tz_convert("America/New_York").dt.tz_localize(None)
            events["session"] = dates.dt.normalize().map(day_labels)
            events = events.loc[events["session"].notna()]
            source["mapped_rows_in_range"] += len(events)
            for symbol, series in events.groupby("symbol", observed=True):
                for column, field in (
                    ("ts_event", "event_time_regressions"),
                    ("ts_recv", "receive_time_regressions"),
                ):
                    times = series[column].dropna()
                    if times.empty:
                        continue
                    key = (symbol, column)
                    source[field] += int(times.diff().lt(pd.Timedelta(0)).sum())
                    if key in last:
                        source[field] += int(times.iloc[0] < last[key])
                    last[key] = times.iloc[-1]
            for (day, symbol), group in events.groupby(["session", "symbol"], observed=True):
                opened, closed = hours[day]
                group = group.loc[group["ts_event"].ge(opened) & group["ts_event"].lt(closed)]
                if group.empty:
                    continue
                partition = folder / day / symbol
                partition.mkdir(parents=True, exist_ok=True)
                group.drop(columns="session").to_parquet(
                    partition / f"{file_number:05d}-{batch_number:08d}.parquet",
                    index=False,
                    compression="zstd",
                )
        LOG.info("event=decoded path=%s rows=%d", path, source["mapped_rows_in_range"])
    return sources


def reviewed_actions(path: str | None) -> dict[str, list[dict[str, str]]]:
    """Validate and index user-reviewed corporate-action annotations."""
    if path is None:
        return {}
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    if not {"date", "symbol", "action"}.issubset(rows.columns):
        raise ValueError("Corporate actions CSV requires date,symbol,action.")
    result: dict[str, list[dict[str, str]]] = {}
    for row in rows[["date", "symbol", "action"]].to_dict("records"):
        day = date.fromisoformat(row["date"]).isoformat()
        if row["symbol"] not in SYMBOLS or not row["action"].strip():
            raise ValueError(f"Invalid corporate-action annotation on {day}.")
        result.setdefault(day, []).append(row)
    return result


def prepare(settings: Settings) -> Path:
    """Publish an isolated run with normalized events, aligned features and diagnostics."""
    paths = discover(Path(settings.raw_dir))
    if not paths:
        raise ValueError(f"No DBN files in {settings.raw_dir}. Place the downloaded batches there.")
    hours = session_hours(settings.start, settings.end)
    actions = reviewed_actions(settings.corporate_actions)
    destination = Path(settings.processed_dir)
    destination.mkdir(parents=True, exist_ok=True)
    run = destination / f"run-{settings.start}-{settings.end}"
    if run.exists():
        raise ValueError(f"{run} already exists. Use --processed-dir for a separate run.")
    stats: dict[str, dict] = {}
    with TemporaryDirectory(prefix=".prepare-", dir=destination) as temporary:
        work = Path(temporary)
        sources = stage(settings, paths, work / "staging", hours)
        if not any(source["mapped_rows_in_range"] for source in sources):
            raise ValueError("No mapped NVDA or CRWV MBP-1 records in the requested sessions.")
        published = work / "run"
        published.mkdir()
        for day, (opened, closed) in hours.items():
            stats[day] = {"coverage": {}, "corporate_actions": actions.get(day, [])}
            daily = {}
            for symbol in SYMBOLS:
                shards = work / "staging" / day / symbol
                if not shards.exists():
                    stats[day]["coverage"][symbol] = {"status": "absent"}
                    continue
                joined = pd.read_parquet(shards)
                clean, quality = clean_session(joined)
                if quality["instrument_ids"] != 1 or clean["publisher_id"].nunique() != 1:
                    raise ValueError(
                        f"Conflicting identity for {symbol} on {day}. Review mappings."
                    )
                event_dir = published / "events" / day
                event_dir.mkdir(parents=True, exist_ok=True)
                clean.to_parquet(event_dir / f"{symbol}.parquet", index=False, compression="zstd")
                daily[symbol] = one_second(clean, opened, closed, settings.max_quote_age_ms)
                observations = daily[symbol]
                stats[day]["coverage"][symbol] = {
                    **quality,
                    "first_event": str(clean["ts_event"].min()),
                    "last_event": str(clean["ts_event"].max()),
                    "instrument_id": int(clean["instrument_id"].iloc[0]),
                    "publisher_id": int(clean["publisher_id"].iloc[0]),
                    "grid_seconds": len(observations),
                    "valid_quote_seconds": int(observations["quote_valid"].sum()),
                    "trade_count": int(observations["trade_count"].sum()),
                }
            if len(daily) == len(SYMBOLS):
                feature_dir = published / "features"
                feature_dir.mkdir(exist_ok=True)
                align(daily["NVDA"], daily["CRWV"]).to_parquet(
                    feature_dir / f"{day}.parquet", compression="zstd"
                )
            LOG.info("event=session_prepared date=%s symbols=%d", day, len(daily))
        manifest = {
            "schema_version": 1,
            "settings": asdict(settings),
            "dependencies": {
                package: version(package)
                for package in ("databento", "exchange-calendars", "numpy", "pandas", "pyarrow")
            },
            "sources": sources,
            "sessions": stats,
            "corporate_actions_status": "provided" if settings.corporate_actions else "unverified",
        }
        (published / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
        published.rename(run)
    return run
