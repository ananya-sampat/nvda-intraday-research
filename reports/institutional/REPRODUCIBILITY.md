# Reproduce the institutional-capacity extension

This is the historical replay guide. For the public notebooks, aggregate checks and archive requirements, see the [public edition guide](../PUBLICATION.md).

Use the existing Python 3.12 environment, or install the pinned `requirements-final.txt` and `python -m pip install -e . --no-deps`. The historical replay was performed on the private research branch `research/institutional-capacity`. Readers of the public `institutional-research` branch should start with the public edition guide above. The private branch name is recorded for provenance and need not be available publicly. No remote push is part of any command.

From the repository root:

```sh
python scripts/run_institutional_capacity.py --workers 2
```

The default performs baseline verification, the original IOC scale grid, parent execution, bounded adaptive diagnostics, a conservative known-book bound, lagged impact overlays, accounting/participation diagnostics, a chronological allocation gate, publication, three notebook executions, pytest, Ruff and validation. It makes no API calls. Maximum workers is two. Raw DBNs are not repeatedly decoded; the first stage builds a private causal arrival-book projection from the existing normalized events.

Individual stages, in order:

```sh
python -m ai_hft.institutional.data --stage baseline --workers 2
python -m ai_hft.institutional.data --stage capacity --workers 2
python -m ai_hft.institutional.parents --workers 2
python -m ai_hft.institutional.followup --workers 2
python -m ai_hft.institutional.visibility --workers 2
python -m ai_hft.institutional.analysis
python -m ai_hft.institutional.diagnostics
python -m ai_hft.institutional.allocation
python -m ai_hft.institutional.publication
python scripts/validate_institutional.py
```

Publication rebuilds new notebooks without outputs; the full command executes them afterward in isolated IPython subprocesses, captures actual rich outputs and applies nbformat validation. This avoids the local Jupyter-socket restriction encountered in this environment. Outside that restriction, they are normal portable Jupyter notebooks. Expensive backtests are outside the notebook cells. Aggregate tables/figures are sufficient to execute the new notebooks; event replay requires a license and local data.

## Required private data and cache layout

Supply the original NVDA/CRWV XNAS.ITCH MBP-1 dataset and the prepared per-session files identified by `configs/institutional/research.json`. Expected layout is `data/processed/research/run-DATE-DATE/features/DATE.parquet` with sibling `events/DATE/NVDA.parquet` and `manifest.json`. The existing preparation pipeline and `data/README.md` describe normalization. All 163 expected sessions, April 1–November 20, 2026, are required; missing inputs fail clearly. The raw/processed links point to the preserved earlier project and must not be published.

`results/institutional/private/arrival500/` is a new necessary projection, not a copy of the raw dataset. Private per-day checkpoints pin source/configuration/feature hashes; source changes refuse silent cache reuse. The baseline compares against the original private 93-trade ledgers in `results/final/private/` and `results/final_holdout/`. Restore those licensed local artifacts to reproduce the exact historical audit; a clean public clone does not contain detailed fills.

## Resume and recovery

The same command resumes completed per-day work; successful checkpoints are reused. Never delete or rewrite historical data to make a checkpoint pass. A mismatched source/configuration requires returning to its recorded Git version or creating a separately archived research run. If a private derived artifact is missing/corrupt, preserve the current private run directory under a distinct archive name and rebuild the private derived artifacts from the unchanged licensed inputs. Do not silently substitute zeros, synthetic books or a partial-date sample.

The original strategy source/configuration hashes and the starting main commit are recorded in `configs/institutional/original_freeze.json`. Public audit/validation manifests record numerical reconciliation and generated artifact hashes. Raw events, detailed fills, credentials and large caches are Git-ignored. Derived figures remain subject to the applicable data agreement before any public distribution.
