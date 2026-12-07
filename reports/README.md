# Research history

The [research paper](FINAL_REPORT.pdf) is the main account of the NVDA opening-range study. The documents below retain the experiments that preceded it, including negative findings. They are organized by research question rather than by file creation date.

## How the research evolved

The original idea was to investigate whether information travels between NVIDIA and CoreWeave at different speeds. Short-horizon predictive models produced little executable activity after costs. Subsequent experiments explored whether longer holding horizons, alternative labels, passive execution or a stable cross-stock equilibrium could improve the economics. The results did not establish a robust edge, leading to a simpler NVDA-only opening-range rule and a more explicit treatment of execution.

| Research question | Supporting study |
|---|---|
| Can NVDA improve short-horizon forecasts of CRWV? | [Early order-flow and lead–lag evaluation](results.md) |
| Can the entry gate or horizon improve the economics? | [Execution and signal quality](followup.md) |
| Does training on executable outcomes help? | [Trade-outcome labels](path_returns.md) |
| Can passive entry reduce crossing costs? | [MBP-1 feasibility](passive_entry.md), [MBO queue replay](passive_mbo.md) |
| Do liquidity shocks create reversal opportunities? | [Liquidity dislocation](dislocation.md) |
| Is the cross-stock spread stable enough to mean-revert? | [Cointegration](cointegration.md) |
| Can CRWV continuation be improved with NVDA confirmation? | [Continuation](continuation.md), [execution audit](continuation_audit.md) |
| What motivated the final single-stock rule? | [Exploratory strategy comparison](autonomous_research.md), [experiment summary](autonomous_execution_summary.md) |

## Current NVDA study

- [Research paper (PDF)](FINAL_REPORT.pdf): condensed nine-page manuscript covering both historical periods.
- [Extended technical report](FINAL_REPORT.md): precise strategy, execution, statistical methodology and detailed results.
- [October–November evaluation](FINAL_HOLDOUT_EVALUATION.md): fixed-rule historical replay and robustness diagnostics.
- [Methodology](methodology.md), [validation record](FINAL_VALIDATION.md) and [limitations](limitations.md): supporting technical documentation.

The reported positive historical P&L does not establish independently validated alpha. Both historical periods were examined during the broader research program. Historical experiment labels and test counts refer to their respective stages, not the current code state.

For reproduction, see [REPRODUCIBILITY.md](../REPRODUCIBILITY.md). The original generation pipeline may overwrite the edited documentation and published paper; use a separate checkout.
