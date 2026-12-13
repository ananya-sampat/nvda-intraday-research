"""Run bounded, resumable historical alpha research on local market data."""

import argparse
from concurrent.futures import ProcessPoolExecutor

from ai_hft.alpha.features import contexts, extract


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--stage",
        choices=["features", "signing", "execution", "followup", "analysis", "figures", "all"],
        default="all",
    )
    p.add_argument("--workers", type=int, choices=[1, 2], default=2)
    p.add_argument(
        "--pilot",
        action="store_true",
        help="First two dates, extraction, signing, execution or followup only",
    )
    a = p.parse_args()
    if a.pilot and a.stage not in {"features", "signing", "execution", "followup"}:
        p.error("Pilot requires an explicit extraction, signing, execution or followup stage")
    if a.stage == "figures":
        from ai_hft.alpha.charts import from_public_tables

        print(f"Rendered {len(from_public_tables())} aggregate figures")
        return
    for stage in ["features", "signing", "execution", "followup", "analysis"]:
        if a.stage not in ["all", stage]:
            continue
        if stage == "analysis":
            from ai_hft.alpha.publication import publish

            publish()
            continue
        if stage == "features":
            jobs = contexts()
            fn = extract
        elif stage == "signing":
            from ai_hft.alpha.micro_audit import audit
            from ai_hft.liquidity.tape import tasks

            jobs = tasks()
            fn = audit
        else:
            from ai_hft.alpha.execution import jobs_for_replay, replay

            jobs = jobs_for_replay()
            fn = replay
            if stage == "followup":
                from ai_hft.alpha.supplement import supplement

                fn = supplement
        if a.pilot:
            jobs = jobs[:2]
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            for n, _ in enumerate(pool.map(fn, jobs), 1):
                if n % 20 == 0 or n == len(jobs):
                    print(stage, n, len(jobs), flush=True)


if __name__ == "__main__":
    main()
