"""Run the event-liquidity supplement using only the existing local data."""

import argparse
from concurrent.futures import ProcessPoolExecutor

from ai_hft.liquidity.tape import observe, tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["observe", "replay", "publish", "all"], default="all")
    parser.add_argument("--workers", type=int, choices=[1, 2], default=2)
    args = parser.parse_args()
    if args.stage in {"all", "observe", "replay"}:
        from ai_hft.liquidity.checks import milestone, protect_existing

        milestone()
        dates = tasks()
        protect_existing(dates)
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for stage in ("observe", "replay"):
                if args.stage not in {"all", stage}:
                    continue
                if stage == "replay":
                    from ai_hft.liquidity.replay import replay_day

                    function = replay_day
                else:
                    function = observe
                for index, _ in enumerate(pool.map(function, dates), 1):
                    if index % 10 == 0 or index == len(dates):
                        print(stage, index, len(dates), flush=True)
    if args.stage in {"all", "publish"}:
        from ai_hft.liquidity.publication import publish

        publish()


if __name__ == "__main__":
    main()
