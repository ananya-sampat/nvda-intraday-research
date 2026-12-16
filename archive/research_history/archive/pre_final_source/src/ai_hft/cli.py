"""Offline commands for Phase 1 data preparation."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from ai_hft.data.databento_loader import discover, inspect, open_store
from ai_hft.data.pipeline import Settings, prepare


def main(command: str | None = None) -> int:
    """Run the installed CLI or a dedicated repository script."""
    parser = argparse.ArgumentParser(description=__doc__)
    if command is None:
        parser.add_argument("command", choices=["inspect", "prepare"])
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--raw-dir")
    parser.add_argument("--processed-dir")
    parser.add_argument("--start")
    parser.add_argument("--end")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        settings = Settings.load(
            args.config,
            raw_dir=args.raw_dir,
            processed_dir=args.processed_dir,
            start=args.start,
            end=args.end,
        )
        if (command or args.command) == "inspect":
            paths = discover(Path(settings.raw_dir))
            if not paths:
                print(f"No Databento DBN files found in {settings.raw_dir}.")
                return 0
            print(
                json.dumps(
                    [inspect(path, open_store(path)) for path in paths], indent=2, default=str
                )
            )
        else:
            print(prepare(settings))
    except (OSError, ValueError, ImportError, TypeError, AttributeError) as error:
        parser.exit(2, f"error: {error}\n")
    return 0
