"""Deterministic MBP-1-shaped records for software tests only."""

import pandas as pd
import pytest


@pytest.fixture
def opened() -> pd.Timestamp:
    return pd.Timestamp("2026-04-01T13:30:00Z")


@pytest.fixture
def records(opened: pd.Timestamp) -> pd.DataFrame:
    rows = []
    for i, (seconds, action, side) in enumerate(
        [
            (0.1, "A", "B"),
            (0.7, "T", "N"),
            (1.01, "M", "B"),
            (1.5, "T", "A"),
            (3.8, "R", "N"),
            (5, "A", "A"),
        ]
    ):
        event_time = opened + pd.Timedelta(seconds=seconds)
        rows.append(
            {
                "symbol": "NVDA",
                "publisher_id": 2,
                "instrument_id": 101,
                "ts_event": event_time,
                "ts_recv": event_time + pd.Timedelta(milliseconds=10),
                "sequence": i,
                "action": action,
                "side": side,
                "depth": 0,
                "flags": 128,
                "price": 100.0,
                "size": 7,
                "bid_px_00": 100.0 + i,
                "ask_px_00": 100.1 + i,
                "bid_sz_00": 50,
                "ask_sz_00": 80,
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture
def queue_test_only(tmp_path, monkeypatch):
    """Test the historical queue forecast machinery with invented coefficients."""
    import json

    from ai_hft.alpha import shadow

    path = tmp_path / "test-queue.json"
    spec = {
        "as_of": "2026-12-12",
        "prospective_sessions": 252,
        "minimum_paired_scores": 150,
        "minimum_half_scores": 60,
        "seed": shadow.CFG["boot_seed"],
        "block": shadow.CFG["blocks"],
        "draws": shadow.CFG["draws"],
        "alpha_bp": 1.0,
        "beta_bp_per_sd": -2.0,
        "center": 0.0,
        "sd": 0.25,
    }
    path.write_text(json.dumps(spec))
    monkeypatch.setattr(shadow, "FREEZE", path)


@pytest.fixture
def archived_omissions():
    """The private exporter checks each withheld byte hash against the original."""
    import json
    from pathlib import Path

    return json.loads(Path("results/evidence/sources.json").read_text())[
        "archived_omissions_sha256"
    ]
