"""Read Databento historical DBN files through the official SDK."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from databento import DBNStore

SYMBOLS = ("NVDA", "CRWV")


def discover(directory: Path) -> list[Path]:
    """Find nested compressed and uncompressed DBN files."""
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.name.lower().endswith((".dbn", ".dbn.zst"))
    )


def open_store(path: Path) -> DBNStore:
    """Open a read-only SDK store."""
    from databento import DBNStore

    store = DBNStore.from_file(path)
    sidecar = path.with_name("symbology.json")
    if (
        sidecar.is_file()
        and not store.mappings
        and str(store.stype_in) == "raw_symbol"
        and str(store.schema) == "mbp-1"
    ):
        with sidecar.open() as handle:
            store.insert_symbology_json(handle)
    return store


def inspect(path: Path, store: DBNStore) -> dict:
    """Describe requested coverage and date-effective mappings from the header."""
    metadata = store.metadata
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "dataset": metadata.dataset,
        "schema": str(metadata.schema),
        "start": str(pd.Timestamp(metadata.start, unit="ns", tz="UTC")),
        "end_exclusive": (
            str(pd.Timestamp(metadata.end, unit="ns", tz="UTC")) if metadata.end else None
        ),
        "stype_in": str(metadata.stype_in),
        "stype_out": str(metadata.stype_out),
        "symbols": list(metadata.symbols),
        "partial": list(metadata.partial),
        "not_found": list(metadata.not_found),
        "mappings": metadata.mappings,
        "symbology_sidecar": (
            str(path.with_name("symbology.json"))
            if path.with_name("symbology.json").is_file()
            and not metadata.mappings
            and str(metadata.stype_in) == "raw_symbol"
            and str(metadata.schema) == "mbp-1"
            else None
        ),
    }


def mbp_chunks(store: DBNStore, chunk_rows: int) -> Iterator[pd.DataFrame]:
    """Decode bounded batches and resolve date-effective historical instrument IDs."""
    if store.metadata.dataset != "XNAS.ITCH" or str(store.metadata.schema) != "mbp-1":
        return
    if str(store.metadata.stype_in) != "raw_symbol":
        raise ValueError("Request NVDA and CRWV with stype_in=raw_symbol for unambiguous mapping.")
    yield from store.to_df(count=chunk_rows, map_symbols=True, pretty_ts=True, price_type="float")
