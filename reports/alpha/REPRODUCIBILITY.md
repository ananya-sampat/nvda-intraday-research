# Reproducing the alpha study

For public inspection, use the repository root on `institutional-research`. The original private alpha replay was performed on `research/alpha-discovery`, starting from milestone `40f338337c98d044fd3bb1cd1922309300d408c0`. That branch and milestone describe the private research archive and need not be available in the public Git history. No command below switches branches, contacts a market-data service, places orders or requires an API key. Installing packages needs a package source or an existing environment.

There are two levels of evidence. The public package checks the reported numbers and renders the exhibits from aggregates. Reconstructing the actual signals, fills and inference requires licensed data and the prior private study inputs. Neither route needs the separate publication review checkout.

## 1. Environment

Use Python 3.12. In a fresh clone create a new environment. If the pinned research environment already exists, activate it and skip installation.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
# Optional typesetting and PDF verification
python -m pip install -r requirements-pdf.txt pypdf==6.10.0
```

Numerical work uses at most two session processes. Restrict nested threads on Apple Silicon. The experiment seeds, date bounds and comparisons are in [the design](../../configs/alpha/design.json). Do not run Python with assertions disabled.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export MKL_NUM_THREADS=1 ARROW_NUM_THREADS=1
```

## 2. Inspect the public evidence offline

Run the integrity check **before** rebuilding. The optional interpreter argument adds PDF text, bookmark and external reference checks. Omit it if pypdf is unavailable.

```sh
python scripts/verify_alpha_discovery.py
python scripts/assess_alpha_precision.py
python scripts/verify_alpha_discovery.py --pdf-python "$(command -v python)"
python -m pytest -q
python -m ruff check src scripts tests notebooks/alpha
python -m ruff format --check src scripts tests notebooks/alpha
```

The [planning calculation](PROSPECTIVE_PRECISION.md) verifies 54 analytical scenarios using the frozen standardized coefficient and the published historical error scale. It requires no session data and does not enroll the study. The [design record](../../results/alpha/review/precision.json) is separate from the trading and selection registries.

On a disposable local copy, the following commands rebuild the graphs from the published CSVs, execute the notebooks and typeset the Markdown paper. The manuscript is an authored interpretation. The verifier compares every numeric cell in its seven tables with the underlying aggregates. The PDF builder refuses a page overflow. If using separate runtimes, invoke the builder with ReportLab and add `--math-python` pointing to the Matplotlib interpreter.

```sh
python scripts/run_alpha_discovery.py --stage figures
python scripts/plot_alpha_review.py
python scripts/run_alpha_notebooks.py
python scripts/build_alpha_paper.py
python scripts/verify_alpha_discovery.py --pdf-python "$(command -v python)"
```

PNG and PDF bytes can depend on font, rendering and dependency versions. Keep the released hashes. If a different platform changes a render, compare the original CSVs and investigate the difference in a separate checkout. Do not replace a research manifest just to pass a hash check. The notebooks contain saved outputs, read only public aggregates and run in isolated IPython processes. They require neither kernel sockets nor market-data processing.

1. [The price path and the execution ledger](../../notebooks/alpha/01_price_path_and_execution.ipynb) reconstructs the cost bridge and direction asymmetry.
2. [Chronological forecasts](../../notebooks/alpha/02_chronological_forecasts.ipynb) compares estimation, selection, matched controls and queue timing.
3. [Capacity and risk](../../notebooks/alpha/03_capacity_and_risk.ipynb) separates ticket size, access, commission minimums, concentration and reserve assumptions.

## 3. Licensed historical replay

The first command reproduces the original historical estimates. The next two use saved predictions to audit feature selection and use time-limited quote inputs to verify the decision clock, respectively. The last command renders the selection figure.

```sh
python scripts/run_alpha_discovery.py --stage all --workers 2
python scripts/review_alpha_uncertainty.py
python scripts/audit_alpha_prefixes.py
python scripts/plot_alpha_review.py
```

The main runner validates and reuses signed sessions, computes missing stages in dependency order, checks the accounting against the earlier results and publishes the aggregate CSVs, figures, registry and validation file. Use `--workers 1` for lower peak memory. The final assembly operates on session summaries, with bounded reads of the prepared bars. No prospective data are queried. Run the notebook, PDF and verification commands in section 2 after a fresh research build. A material change in the estimates requires editorial review of the paper and an explicit new research version.

The independent [historical clock check](../../scripts/audit_alpha_prefixes.py) reads only the historical dates. Its optional `--pilot` mode checks the first two sessions without updating the saved report. The full run also checks the 158 daily impact forecasts using only earlier observations. The [forward implementation guide](FORWARD_IMPLEMENTATION.md) describes the separate, unenrolled forecast test. No historical command produces prospective forecasts.

### Required inputs

Use the original licensed NVDA and CRWV XNAS.ITCH MBP-1 files, the original [preparation convention](../../data/README.md), the [capacity checkpoints](../institutional/REPRODUCIBILITY.md) and the [liquidity supplement](../liquidity/REPRODUCIBILITY.md). A new installation must restore or recreate those inputs in order. Do not rerun prior studies when their validated inputs already exist. No raw data, keys, private trades, forecasts by session or per-message records belong in Git.

| Relative path | Requirement |
|---|---|
| `data/processed/research/**/features/YYYY-MM-DD.parquet` | Exactly one aligned file for each of 163 scheduled sessions, 1 April to 20 November 2026. Both tickers on 23,399 one-second endpoints. The [extractor](../../src/ai_hft/alpha/features.py) lists the required columns. |
| `events/YYYY-MM-DD/NVDA.parquet` and `CRWV.parquet` beside that run's `features/` | Normalized event records with availability, exchange and receive clocks, quote validity, bid and ask prices and sizes, action, size, side, flags and trade price. Earlier normalization supplies issuer and calendar checks. |
| `results/institutional/private/baseline_trades.csv` and `baseline_daily.csv` | The original 93 completed orders and the full session calendar, reconciled against `results/institutional/baseline_audit.json`. |
| `results/institutional/private/lagged_forecasts.csv` | Prior-only Nasdaq volume and daily realized volatility inputs. Five initial sessions have no forecast. |
| `results/liquidity/private/daily_analysis.parquet` | The earlier event-router ledger. Executions shared with an archived specification are reused at their original size and timestamps. |
| `results/liquidity/validation.json` and the files it identifies | All 25 prior aggregate artifact digests must match. Restore the matching milestone if a historical publication changed. |

The [calendar discovery code](../../src/ai_hft/final_project.py) rejects missing and duplicate sessions. The alpha workflow checks exact bounds and sample membership again. An empty environment fails at the private data stage. There is no simulated data substitute. Deterministic mathematical fixtures occur only in tests.

### Stage-by-stage operation

For a first licensed installation, the pilot flag restricts each stage to two dates. The execution scheduler validates the presence of the full feature calendar before scheduling any orders. Prepare all features between the signing pilot and the execution pilot. The scheduler also needs both days of execution before the follow-up pilot. This sequence reuses the completed dates.

```sh
python scripts/run_alpha_discovery.py --stage features --pilot
python scripts/run_alpha_discovery.py --stage signing --pilot
python scripts/run_alpha_discovery.py --stage features
python scripts/run_alpha_discovery.py --stage execution --pilot
python scripts/run_alpha_discovery.py --stage followup --pilot
python scripts/run_alpha_discovery.py --stage all
```

For a partial run, the full command fills missing dates and validates completed files. To run complete stages individually, use the following sequence.

```sh
python scripts/run_alpha_discovery.py --stage features --workers 2
python scripts/run_alpha_discovery.py --stage signing --workers 2
python scripts/run_alpha_discovery.py --stage execution --workers 2
python scripts/run_alpha_discovery.py --stage followup --workers 2
python scripts/run_alpha_discovery.py --stage analysis
```

`features` builds decision-time inputs and separate outcome columns. `signing` checks native and inferred signs against bounded event windows. `execution` reuses identical archived orders and replays the remaining contracts. `followup` constructs hourly controls and the reduced-access and sizing stresses. `analysis` is the shortest route from completed checkpoints to verified estimates. It validates all dependencies before loading the study, reruns the statistical comparisons and regenerates public tables and figures. A changed source, calendar or input signature fails the relevant stage.

### Recovery and data integrity

Under `results/alpha/private/`, each date in `features_v2`, `signing`, `execution`, `clock` and `extra_execution` has a Parquet and JSON pair. These 815 pairs are the reusable boundaries. The runner also keeps a content-keyed timing cache and regenerable local panels in `derived/`. Earlier provisional feature directories remain distinct from `features_v2`. The [research log](RESEARCH_LOG.md) explains the signed arithmetic correction. Never substitute an earlier pilot for the accepted cache.

Each stage writes via a temporary file and verifies the completed artifact hash and its input signature. Prepared features and key dependencies have content digests. Very large event inputs use size and nanosecond modification time for fast invalidation. Those metadata do not prove identical raw bytes. Preserve original vendor manifests and normalized file provenance independently. Restoring a file with altered metadata may invalidate a cache even if its prices are unchanged. Preserve mismatched results and use a separate authorized working copy to rebuild from the original inputs. Avoid simultaneous writers. Replay reads event windows and audits child fills in memory. The daily checkpoints retain scenario summaries, so reconstructing individual new fills requires replay of that window.

## 4. Evidence map

All filenames below are under [results/alpha/tables](../../results/alpha/tables/). Amounts are USD unless identified as shares, seconds, rates or bp. The [feature guide](FEATURES.md) and [paper](RESEARCH_PAPER.md) define the clocks, units, trigger conditions and signs.

| Question | CSV tables |
|---|---|
| Can the old and new cash ledgers be reconciled? | `benchmarks`, `performance`, `shortfall` |
| Does the result depend on selection, size, entry timing or price of access? | `execution_sensitivity`, `archive_policies`, `archive_contrasts` |
| What happened across months, sides, capital reserves and market states? | `months`, `directions`, `allocation`, `regimes`, `portfolio` |
| How dispersed and concentrated were the results? | `equity_blocks`, `concentration`, `conditional_paths` |
| What is observable and predictive at decision time? | `signing`, `markouts`, `feature_screen`, `conditional_regression`, `queue_controls` |
| Which decisions were actually tested? | `model_fits`, `prediction_errors`, `calibration`, `matched_selection`, `paired`, `paired_bp`, `promotion` |
| Does the post-screen result survive controls? | `queue_falsifications`, `queue_stability`, `queue_attribution`, `queue_forecasts`, `forecast_family` |

`full` means 163 reused dates. `dev` means April to July. `late` combines the 42 August–September and 37 October–November dates. Monthly estimated models are reported only where their forecasts exist. `gross` uses the midpoints of filled quantities, `executed_gross` reflects spread and modeled slippage, and `net` further subtracts fees and borrow. `y05` and `k25` apply separate incremental impact scenarios. Use `net_on_impact_dates` and `k25_on_impact_dates` for comparisons on identical dates with available lagged inputs. An idle cash day contributes zero to calendar metrics. Undefined ratios, unsupported stresses and detail suppressed in small cells remain empty. In tables marked `thin`, one- and two-trade groups retain counts with sensitive financial detail withheld.

The [uncertainty audit](SELECTION_AUDIT.md) adds a separate [review directory](../../results/alpha/review/) with five tables. The review runner verifies the reference hashes, reads the signed checkpoints and the previously saved chronological predictions, and checks all 16 historical forecast comparisons before evaluating 82. Only the plotting command is needed to regenerate its exhibit from public aggregates. The review produces no orders.

The [registry](../../results/alpha/experiment_registry.jsonl) includes 3 frozen references, 239 strategy, size and calendar summaries, 56 archived execution comparisons and 7 diagnostic indexes. The 305 entries include dependent reuses of the same trades. Check [validation](VALIDATION.md) and the [machine-readable manifest](../../results/alpha/validation.json) before interpreting the simulated results. The [forward test](PROSPECTIVE_PROTOCOL.md) is separate from every historical command.
