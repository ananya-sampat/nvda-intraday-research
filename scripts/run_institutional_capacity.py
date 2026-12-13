"""One command for the isolated, checkpointed institutional research extension."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    os.chdir(PROJECT)
    os.environ["PYTHONPATH"] = str(PROJECT / "src")
    sys.path.insert(0, str(PROJECT / "src"))
    os.environ.setdefault("MPLCONFIGDIR", "/private/tmp/hft-institutional-mpl")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

    def run(*command):
        subprocess.run(list(command), check=True)

    for stage in ["baseline", "capacity"]:
        run(
            sys.executable,
            "-m",
            "ai_hft.institutional.data",
            "--stage",
            stage,
            "--workers",
            str(min(args.workers, 2)),
        )
    for module in ["parents", "followup", "visibility"]:
        run(
            sys.executable,
            "-m",
            f"ai_hft.institutional.{module}",
            "--workers",
            str(min(args.workers, 2)),
        )
    for module in ["analysis", "diagnostics", "allocation", "publication"]:
        run(sys.executable, "-m", f"ai_hft.institutional.{module}")
    outcomes = []
    for notebook in sorted((PROJECT / "notebooks/institutional").glob("*.ipynb")):
        result = subprocess.run(
            [sys.executable, "scripts/execute_final_notebooks.py", "--one", str(notebook)],
            check=True,
            capture_output=True,
            text=True,
        )
        outcomes.append(json.loads(result.stdout.splitlines()[-1]))
        print(notebook.name, "executed and validated", flush=True)
    Path("results/institutional/notebook_validation.json").write_text(
        json.dumps(outcomes, indent=2)
    )
    run(sys.executable, "-m", "pytest", "-q")
    run(sys.executable, "-m", "ruff", "check", "src", "scripts", "tests")
    run(sys.executable, "-m", "ruff", "format", "--check", "src", "scripts", "tests")
    run(sys.executable, "scripts/validate_institutional.py")


if __name__ == "__main__":
    main()
