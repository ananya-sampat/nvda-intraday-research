"""Prepare independent session partitions with bounded multiprocessing."""

import argparse
import logging
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from ai_hft.data.pipeline import Settings, prepare, session_hours

LOG = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--processed-dir", default="data/processed/research")
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.load(args.config, processed_dir=args.processed_dir)
    days = session_hours(args.start, args.end)
    jobs = [
        replace(settings, start=day, end=day)
        for day in days
        if not (Path(settings.processed_dir) / f"run-{day}-{day}" / "manifest.json").is_file()
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        errors = []
        futures = [(job.start, pool.submit(prepare, job)) for job in jobs]
        for day, future in futures:
            try:
                print(future.result(), flush=True)
            except Exception as error:  # noqa: BLE001 - retain other independent session results
                errors.append(f"{day} {type(error).__name__}: {error}")
                LOG.error("event=prepare_failed date=%s message=%s", day, error)
        if errors:
            raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
