"""Build a reproducible manifest for the public, aggregate-only release."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "results/evidence/publication_manifest.json"
RELEASE_ROOTS = (
    "README.md",
    "REPRODUCIBILITY.md",
    "STRATEGY.md",
    "paper/nvda.tex",
    "paper/nvda.pdf",
    "data/README.md",
    "docs/PUBLICATION.md",
    "docs/RESULTS.md",
    "notebooks/01_signal_and_execution.ipynb",
    "notebooks/02_features_and_ridge.ipynb",
    "notebooks/03_forward_and_regimes.ipynb",
    "notebooks/04_optimal_entry.ipynb",
    "results/evidence",
    "results/publication",
)


def main() -> None:
    files: list[Path] = []
    for name in RELEASE_ROOTS:
        path = ROOT / name
        if path.is_dir():
            files.extend(p for p in path.rglob("*") if p.is_file() and p != OUTPUT)
        elif path.is_file():
            files.append(path)
    records = {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(set(files))
    }
    manifest = {
        "manifest_type": "publication_copy_sha256",
        "market_data_attribution": "Data provided by Databento; underlying source: Nasdaq TotalView-ITCH (XNAS.ITCH, MBP-1).",
        "market_data_included": False,
        "scope": "Public reader materials and grouped aggregate evidence only; not the private archive manifest.",
        "files": records,
    }
    OUTPUT.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {len(records)} publication-copy hashes to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
