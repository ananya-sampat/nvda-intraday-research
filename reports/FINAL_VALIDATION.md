# April–September replay: validation record

This record documents the original 126-session replay and its verification, before the later historical evaluation and editorial revisions. Licensed inputs were accessed through local read-only links; historical code and records remain available in the archive and Git history. No strategy search or retuning occurred during this replay.

## Actual execution

- Complete native event replay: **126 sessions**, 2026-04-01 through 2026-09-30.
- Calendar validation: all expected XNAS sessions; complete regular-session decision grids; duplicate dates fail validation.
- Decision seconds: 23,399–23,399 per session (including exchange early close).
- Normalized NVDA event records validated: **383,170,336**.
- Per-session observable NVDA quote coverage: minimum **0.999444**, median **1.000000**. CRWV coverage is lower and is documented in the EDA; CRWV is not an input to the final NVDA signal.
- Input feature SHA-256 and preparation-manifest SHA-256 fingerprints are saved privately. Reuse verifies these plus NVDA event-file sizes. It does not claim a full hash of every DBN/event byte.
- Five scenarios replayed: 100/500/1,000ms IOC, doubled explicit costs, and unconfirmed opening-breakout baseline.
- Archive comparison: exact trade membership, decision/fill clocks, directions and quantities; maximum numeric error **2.8422e-14**. No performance discrepancy required changing the strategy.
- Cash/inventory and gross-minus-costs reconciliation passed; all sessions finish flat. Executable entry and exit records pass causal arrival/quote-clock checks. No future-quote waiting is used.

## Metric definitions clarified

Original midpoint-reference gross P&L is **$225.705**; it is not a simulated midpoint fill. Executed-price gross P&L is **$182.977415**, including crossed spread and adverse slippage. Net is **$131.52085818** after $51.10 fees and $0.35655682 borrow. Final reports distinguish these gross measures. Time in market uses actual exchange-session durations, including early closes, rather than a fixed full-day denominator. These presentation/denominator corrections do not alter fills or net P&L.

## Final checks

**67 pytest tests passed at this stage.** The subsequent October–November validation recorded 74 passing tests. Ruff lint and formatting pass for all 106 current Python files. Tests include causal features, legacy execution safeguards, exact sampled-range equivalence, future perturbations, failed-acceptance abstention, and both long/short cash and inventory accounting.

All five numbered notebooks execute with real saved artifacts and have nbformat validation. The original execution environment did not permit Jupyter kernel sockets, so each notebook ran in a separate IPython process with saved rich outputs. This limitation is explicit; there are no fabricated notebook outputs. Standard kernels can run outside the sandbox.

At this stage, all 15 generated figures and the 15-page generated PDF were rendered and visually inspected. The current public PDF is a separate nine-page manuscript. Final Markdown local links and figure references resolve. The presentation folder contains 10 selected charts and four verified summary tables. The public source manifest is `results/final/source_manifest.json`; original replay fingerprints remain in the local full provenance record. `results/final/finalization.log` records the successful complete artifact-regeneration/check command.

## Scientific limitations

No untouched forward period was evaluated. April–September is examined history. The mean-P&L bootstrap interval includes zero, June and August lose money, and examined August–September fails doubled costs. The project is a finished, reconciled historical trading study; it does not establish deployable alpha. Venue-only quotes, hypothetical IOC fills, assumed short locates and daily-close drawdown limitations remain.

## Reproduction

Install `requirements-final.txt` and the package as shown in the [reproduction guide](../REPRODUCIBILITY.md). Supply the licensed prepared cache, then run `python scripts/finalize_project.py --workers 2`. The verified sandbox command uses `--reuse-replay --notebook-backend ipython --pdf-python /path/to/python-with-reportlab`. The reuse path verifies input/config fingerprints and archived trades before rebuilding artifacts. With independently supplied data and no private archived ledger, use explicit `python -m ai_hft.final_project --no-archive` for numerical replay; the frozen narrative generator refuses to assert original archive reconciliation in that mode.
