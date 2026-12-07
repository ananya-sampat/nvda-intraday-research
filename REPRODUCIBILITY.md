# Technical reference and reproducibility

This guide describes how to reproduce the historical research in `nvda-intraday-research`. The numerical results and validation claims refer to the original runs.

**Before reproducing:** use a separate checkout. The original publication pipeline regenerates the README, Markdown reports and an older PDF. The nine-page December 2026 manuscript is the current [published paper](reports/FINAL_REPORT.pdf); its historical predecessor remains in Git history. Do not overwrite original validation hashes to match edited documentation.

### An execution-aware intraday trading study

**Abstract.** A frozen NVDA 15-minute opening-range breakout with one-minute acceptance generated **$131.52 net** on **73 trades** over 126 examined April–September 2026 sessions under a 500ms Nasdaq arrival-state IOC model. Net return is **0.526%** on a fixed $25,000 capital denominator; daily Sharpe is **1.55** and maximum daily-close drawdown **0.299%**. The mean-P&L confidence interval includes zero; June and August lose money, and examined validation fails doubled-cost stress. This is a positive selected historical outcome, **not proven alpha**.

[Final research report](reports/FINAL_REPORT.md) · [PDF report](reports/FINAL_REPORT.pdf) · [Presentation materials](presentation/README.md) · [Final notebooks](notebooks/) · [Verified metrics](results/final/tables/performance_summary.csv)

![Equity and drawdown](results/figures/04_equity_drawdown.png)

## Motivation and trading hypothesis

Initial NVDA–CRWV lead–lag, reversal, dislocation, passive-entry and cointegration research did not establish robust after-cost predictive value. The final single-instrument rule asks whether opening price discovery that survives one more completed minute produces executable continuation. NVDA is traded; CRWV remains market context. The finalization stage does not search, refit or retune strategy parameters.

## Exact frozen strategy

- At exact New York minute endpoints 09:31–09:45, calculate the high and low of the 15 available midpoint observations. Require all anchors and a log range of at least 10bp. **This is sampled-midpoint range, not full trade/quote OHLC.**
- Select the first fresh minute-end break above/below that range by 11:30. At the following minute endpoint, require price still beyond the same boundary. Otherwise abandon the day; do not search for a later favorable breakout. Long and short rules are symmetric; at most one entry intent per session.
- Size with a $25 risk budget, 75-share maximum, $10,000 exposure cap and 25% displayed-depth cap. Use trailing 30-slot RMS minute log returns with at least 10 valid observations. Stops/targets are 80/160bp from the entry-arrival quote midpoint; maximum hold is 30 minutes. Exit intent persists through failed exit attempts; unresolved end-of-day inventory invalidates the run.
- Base fills cross the observable Nasdaq ask/bid after 500ms, with two-second maximum quote age and full-size arrival depth. Add 1bp adverse slippage/leg; commission is max($0.008/share, $0.35/order); short borrow is 10% annualized over actual holding time. These are modeled assumptions, not guaranteed broker/borrow terms.

For midpoint $m_t$, trailing RMS $\widehat\sigma_t$, horizon $h=1800$ seconds and displayed sizes $B_t,A_t$:

$$
d_t=\max(0.008,\widehat\sigma_t\sqrt{h/60}),
$$

$$
q_t=\left\lfloor\min\left(75,10000/m_t,25/(m_td_t),0.25\min(B_t,A_t)\right)\right\rfloor.
$$

For side $u\in\{-1,+1\}$, executed prices $P_e,P_x$, fees $f_e,f_x$ and borrow $b$, net P&L is $u q(P_x-P_e)-f_e-f_x-b$. The $25 budget sizes exposure; it is not a guaranteed maximum realized loss.

![Real annotated example](results/figures/01_opening_range_example.png)

The implementation is [opening_range.py](src/ai_hft/strategy/opening_range.py); all final parameters are in [final_strategy.json](configs/final_strategy.json). It has no notebook state or mutable research-context dependency.

## Data and provenance

Purchased Databento **XNAS.ITCH MBP-1** for NVDA and CRWV supplies normalized event records and causal one-second features. MBO and earlier queue studies remain preserved but are not needed for this marketable-order final strategy. Nasdaq BBO is venue-specific, not NBBO. Availability uses the later of exchange/capture clocks; invalidations prevent stale look-through.

The final replay verifies all 126 expected sessions, quote/clock validity, source fingerprints and flat closing inventory. It exactly reconciles archived trade membership, side, shares and integer-nanosecond fill clocks; prices/costs reconcile within $10^{-8}$ dollars. No raw data are modified or unnecessarily copied. [Reconciliation output](results/final/reconciliation.json) records the checks.

In the original research environment, `data/raw` and `data/processed` were read-only links to licensed local inputs. For an independent checkout, configure a separate writable data preparation destination. The replay reads cached Parquet to avoid re-decoding the raw DBN files.

## Repository organization

```text
configs/final_strategy.json       Frozen signal/risk/execution settings
src/ai_hft/strategy/opening_range.py  Standalone strategy
src/ai_hft/final_project.py        Validation, replay, reconciliation, metrics
src/ai_hft/final_figures.py        Empirical figure generation
src/ai_hft/final_report.py         Generated academic report and tables
scripts/finalize_project.py       Single-command final workflow
notebooks/01_...05_...            Executed final research narrative
results/final/tables/             Shareable numerical summaries
results/final/private/            Private derived ledgers and diagnostics (ignored)
results/figures/                  High-resolution final figures
reports/FINAL_REPORT.md           Extended technical report (current paper is the separate PDF)
presentation/                    Ready-to-insert figures and verified tables
archive/                         Preserved pre-final source/notebooks
```

Original research code/reports and the machine-readable experiment history are retained. Historical source snapshots and original records remain authoritative for their old source hashes. Formatting/refactoring does not rewrite those records. Use the final workflow below, **not the historical autonomous search command**, to reproduce this study.

## Installation

Use Python 3.12 (Python 3.11+ is supported by the package). The tested package versions are pinned:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
```

`requirements-pdf.txt` adds the optional ReportLab renderer. The final cached-data pipeline does not call a paid API or require an API key. The original Databento SDK decoder is available if raw data must be prepared.

## Reproduce the historical analysis

With the licensed prepared cache available:

```sh
python scripts/finalize_project.py --workers 2 --notebook-backend jupyter
```

This runs the frozen strategy and fixed execution/baseline cases, validates all inputs, reconciles against the archived trades when present, generates figures/tables/report, executes and validates all five notebooks, renders PDF when ReportLab is available, and runs pytest, Ruff and documentation-link checks. It performs **no strategy search or tuning**.

The original execution environment did not permit Jupyter kernel sockets. The five notebooks were therefore executed in separate IPython processes, with saved rich outputs and nbformat validation. The same alternative backend is available with:

```sh
python scripts/finalize_project.py --reuse-replay --notebook-backend ipython
```

The IPython backend uses the same Python cells, isolated namespaces and real artifacts; it is not a fabricated-output substitute. Normal Jupyter notebooks remain portable and can run with the standard kernel outside the sandbox. A PDF interpreter override is available through `--pdf-python /path/to/python-with-reportlab`.

Individual phases:

```sh
python -m ai_hft.final_project --workers 2
python -m ai_hft.final_figures
python -m ai_hft.final_report
python -m ai_hft.final_publication
python scripts/build_final_notebooks.py
python scripts/execute_final_notebooks.py --backend jupyter
python scripts/render_final_pdf.py
python -m pytest -q
python -m ruff check src scripts tests
python -m ruff format --check src scripts tests
python scripts/validate_final_project.py
```

`--reuse-replay` checks frozen configuration, feature fingerprints, preparation manifests and reconciliation before rebuilding presentation artifacts. It does not silently substitute old data after an error. Outputs are deterministic apart from execution metadata. Raw source data, trade/event ledgers, credentials and caches are Git-ignored.

## Supplying licensed data independently

A clean clone deliberately omits Databento DBN files, Parquet market caches and detailed historical trade ledgers. Supply your own licensed NVDA/CRWV XNAS.ITCH MBP-1 export for April–September 2026. Preserve Databento symbology metadata and prepare it using the existing commands with an explicit destination:

```sh
python scripts/prepare_data.py --start 2026-04-01 --end 2026-04-01 --processed-dir /your/private/prepared
```

Use `prepare_sessions.py --help` for the bounded multi-session preparation command, retaining its manifests and per-day normalized events/features. Point `data.processed_root` in the configuration to the prepared research root. Expected layout is `run-YYYY-MM-DD-YYYY-MM-DD/features/YYYY-MM-DD.parquet` and corresponding `events/YYYY-MM-DD/NVDA.parquet` and `CRWV.parquet`. Metadata and required fields are documented in [data/README.md](data/README.md).

The current final configuration also points to an existing private archive for exact historical reconciliation. If supplying different licensed observations without that archive, use the documented `--no-archive` replay option: it still performs causal, cash/inventory and end-of-day checks, but cannot claim a match to the original private ledger. Do not reuse the original reported numbers for different inputs. The frozen narrative generator requires archived comparison cases and fails clearly after a no-archive replay; independently supplied observations can still reproduce the numerical replay tables and figures, but require a separately audited report. Without licensed data, the report, notebooks with saved outputs, figures, summary CSVs and synthetic mathematical tests remain usable.

## Verified performance and interpretation

| Metric | Frozen 500ms result |
|---|---:|
| Examined sessions | 126 |
| Completed trades | 73 |
| Net P&L | $131.52 |
| Net / $25,000 | 0.526% |
| Daily-return Sharpe | 1.55 |
| Maximum daily-close drawdown | 0.299% |
| Win rate | 53.42% |
| Net profit factor | 1.419 |
| Examined August–September net | $17.66 |
| Same period, doubled explicit costs | $-11.83 |

![Monthly net P&L](results/figures/05_monthly_pnl.png)

The primary mean-daily-P&L 95% block-bootstrap interval is **[$-0.44, $2.57]**. It crosses zero. Results at 100/500/1,000ms remain pooled-positive, but monthly consistency and examined-validation cost robustness fail. Compare [the simple baseline](results/figures/11_baseline.png) and [cost sensitivity](results/figures/10_doubled_costs.png).

All April–September observations were reused during research; October–November also remains previously examined history. No period is relabeled pristine. Current-library multiple-testing adjustment cannot erase earlier/adaptive data snooping. Venue quotes do not prove live fill capture; short locates, routing and impact remain unverified. The drawdown is daily-close, not an intraday guarantee. The appropriate conclusion is a functioning research algorithm with positive selected historical cash P&L, **not a recommendation to deploy live capital**.

## Research artifacts

The five executed notebooks cover market data/EDA, exact strategy mathematics, execution/accounting, performance, and robustness/conclusions. [Presentation materials](presentation/README.md) contain selected high-resolution charts and verified tables, with no slide deck or presentation script. [The final report](reports/FINAL_REPORT.md) includes all definitions, empirical tables, figures, limitations and literature references.

Derived charts and illustrative examples remain subject to the applicable Databento data agreement; this repository grants no right to redistribute licensed records. No GitHub push or remote change is performed by the workflow.

<!-- FROZEN_LATER_EVALUATION -->

## Additional frozen-strategy historical evaluation

The unchanged frozen NVDA rule was evaluated on **37/37 available sessions, October 1–November 20, 2026**. It earned **$124.78 net (0.499%)** on **20 trades**, versus $131.52 on 73 trades in the previously explored April–September sample. Later daily Sharpe is **4.18** and maximum daily-close drawdown is **0.103%**. The 5-session daily-block-bootstrap 95% interval for mean daily P&L is **[$-1.14, $6.26]**. Doubled fees and slippage produce **$102.95** later-period net. October–November was previously examined for other hypotheses: this is a **strategy-frozen historical evaluation, not a pristine independent research-program holdout**. No entry, exit, sizing or cost parameter was changed.

![Later net P&L](results/final_holdout/figures/01_later_equity.png)

Read [the complete evaluation](reports/FINAL_HOLDOUT_EVALUATION.md), [verified metrics](results/final_holdout/metrics.csv), and [execution sensitivity](results/final_holdout/execution_sensitivity.csv). Detailed later-period trade and daily ledgers remain local and Git-ignored. Prior final artifacts are preserved under `results/final_holdout/private/prior_artifacts/`.

Reproduce, without any search or tuning:

```sh
python scripts/reproduce_holdout.py --workers 2 --notebook-backend ipython
```

The guarded command preserves the existing base-result record, verifies its output hashes and then regenerates diagnostics/publication. Direct `--phase base` is a fresh-result writer; use the guarded command for repeat runs. An optional `--pdf-python /path/to/python-with-reportlab` selects the PDF interpreter. The original 126-session reproduction is required at `results/final_holdout/original_replay/` before the base phase. Generate it with `python -m ai_hft.final_project --output results/final_holdout/original_replay --workers 2`. The original frozen hash manifest must match; do not overwrite a freeze or checkpoint after changing code. Required licensed inputs and installation remain documented above.
