# Reproduce the liquidity supplement

This is the historical replay guide. For the public notebooks, aggregate checks and archive requirements, see the [public edition guide](../PUBLICATION.md).

For public inspection, use `institutional-research`. Historical replay was performed on the private `research/institutional-capacity` branch; commit `95570f7297384d51d314f7a76bbd8a006c048746` identifies the prior research milestone and need not be reachable in the published history. The supplement adds independent source, outputs and notebooks under the `liquidity` directories. The code runs from the repository root on macOS with the original Python 3.12 environment and pinned dependencies.

```bash
python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
python scripts/run_liquidity.py --workers 2
python -m pytest -q
python -m ruff check src scripts tests notebooks/liquidity
python -m ruff format --check src scripts tests notebooks/liquidity
```

**For the original private checkout with completed checkpoints**, regenerate the empirical tables, plots, report and executed notebook without resimulating a single order:

```bash
python scripts/run_liquidity.py --stage publish
```

### Inputs and checkpoints

The licensed XNAS.ITCH NVDA MBP-1 DBNs, the original receive-clock normalizations, the prepared strategy features and previous private capacity checkpoints must be available. Place the MBP-1 export under `data/raw/`. There is a separate CRWV-only MBO purchase. The five raw DBN spot checks use existing local files. No Databento API key, paid query, network retrieval or synthetic fallback is involved. The private inputs and all per-signal results remain ignored by Git.

A new licensed installation should first recreate or restore the previous capacity milestone following its [instructions](../institutional/REPRODUCIBILITY.md). Supply the detailed original strategy ledgers for the archived baseline reconciliation. The liquidity extension consumes those verified artifacts in place. Running the prior pipeline again is unnecessary when its checkpoints already exist.

```bash
python scripts/run_liquidity.py --stage observe --workers 2
python scripts/run_liquidity.py --stage replay --workers 2
python scripts/run_liquidity.py --stage publish
```

The observation stage streams the 163 normalized Parquets in bounded batches and computes quarter-hour profiles and signal-window measures. Replay reads the economically relevant slice of each event file and expands to the close if a residual position requires it. At most two sessions execute concurrently. Checkpoints contain source/input signatures and use temporary-file replacement. Starting the runner with a changed input refuses to replace previous signed checkpoints. For a revised experiment preserve the original version and private checkpoints, then use a separate checkout and private result directory.

The publication stage reconciles all fills, measures the matched sampling-resolution diagnostic, checks five raw records, regenerates the six figures, renders the paper and executes the notebook. Resolution checkpoints are reused. Block bootstrap draws use seed 20261212, 3,000 replicates and blocks of five consecutive sessions. All paired policies share calendar draws. Tables with an unavailable impact coefficient or a denominator specific to the other impact model record a missing value in that field.

### Map from results to claims

| Question | Derived artifact under `results/liquidity/` |
|---|---|
| How large is each order at each signal? | `private/order_vs_volume.parquet` has all seven notionals, nine horizons, both entry/exit anchors and signal dates. `tables/order_vs_window_volume.csv` gives publishable percentiles and denominator checks. |
| How much book turnover is observed? | `tables/sampling_resolution.csv`, `window_liquidity.csv`, `microstructure_by_side.csv`, `intraday_profile.csv` and `liquidity_rank_correlations.csv`. |
| How much can the simulation fill? | `tables/legacy_directional_bridge.csv`, `execution_comparison.csv`, `paired_contrasts.csv` and `cumulative_fills.csv`. |
| What consumes the remaining edge? | `tables/impact_break_even.csv`, `fixed_exit_decay.csv`, `subgroups.csv` and `simultaneous_uncertainty.csv`. |
| What reserve is being assumed? | `tables/capital_efficiency.csv`. |
| Can I inspect every transaction? | Existing licensed local `private/replay/YYYY-MM-DD.parquet` files give decision, observation and fill clocks, quantities, prices, inventory and fees. The JSON contains daily results, triggers and parameters recoverable by registry name. |
| What was validated? | `validation.json` records counts, preserved benchmarks, raw spot dates and artifact hashes. The private replay contains the complete ledger. |

The executed [notebook](../../notebooks/liquidity/01_signal_windows_and_execution.ipynb) can be read or run from public aggregates. Its cells work in Jupyter and in the repository’s isolated IPython executor used in the sandbox. The [main paper](LIQUIDITY_STUDY.md) distinguishes observed venue facts, simulated routing and assumed impact.

### Recorded validation

The complete test suite passed all 104 tests, including 11 tests for this supplement. Ruff passed on the active source, scripts, tests and new notebook. The historical source archive retains its original formatting. The notebook executed all five code cells. We checked all six PNGs, 25 artifact hashes, all local paper links and every session’s checkpoint signatures. Independent cash, FIFO borrow and inventory checks covered 2,143,041 simulated child fills.
