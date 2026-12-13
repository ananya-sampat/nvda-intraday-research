# Repository guide

Start with [the strategy walkthrough](STRATEGY.md) for the trading rules, worked examples and code entry points. For the main findings, read [the institutional research README](README.md) and the [public reproduction guide](reports/PUBLICATION.md). The [original nine-page paper](reports/FINAL_REPORT.pdf) and [research history](reports/README.md) explain how the original rule was selected. The [19-page alpha paper](reports/alpha/RESEARCH_PAPER.pdf) describes the later signal research.

| Area | Entry point |
|---|---|
| Data preparation and schema | [data/README.md](data/README.md), [data pipeline](src/ai_hft/data/) |
| Feature engineering | [features](src/ai_hft/features/) |
| Frozen strategy | [opening_range.py](src/ai_hft/strategy/opening_range.py), [configuration](configs/final_strategy.json) |
| Event replay and reconciliation | [final_project.py](src/ai_hft/final_project.py) |
| Later evaluation | [holdout_evaluation.py](src/ai_hft/holdout_evaluation.py) |
| Synthetic signal example | [examples/synthetic_signal.py](examples/synthetic_signal.py) |
| Tests | [tests](tests/) |
| Research outputs | [reports](reports/), [results](results/), [notebooks](notebooks/) |
| Institutional capacity | [Paper](reports/institutional/RESEARCH_PAPER.md), [code](src/ai_hft/institutional/), [notebooks](notebooks/institutional/) |
| Event-level liquidity | [Paper](reports/liquidity/LIQUIDITY_STUDY.md), [code](src/ai_hft/liquidity/), [notebook](notebooks/liquidity/) |
| Alpha discovery | [Paper](reports/alpha/RESEARCH_PAPER.pdf), [code](src/ai_hft/alpha/), [notebooks](notebooks/alpha/) |
| Prospective forecasting | [Protocol](reports/alpha/PROSPECTIVE_PROTOCOL.md), [selection audit](reports/alpha/SELECTION_AUDIT.md) |
| Earlier experiments | [archive](archive/), [experiment registry](results/autonomous-summary/) |

The original validation manifests describe historical builds. The public branch includes later research extensions and publication edits. Earlier experiments are kept for provenance, not recommended as the final replay entry point.

## Publication and historical integrity

The original publication scripts regenerate the README, Markdown reports and PDF. Before running the full publication pipeline, preserve this portfolio README or run in a separate checkout. The historical publication hash for README.md describes the original artifact, not this revised portfolio page. Do not overwrite historical manifests just to make documentation hashes match. The [reproduction guide](REPRODUCIBILITY.md) preserves the original technical instructions.

## Published research paper

The public PDF at [reports/FINAL_REPORT.pdf](reports/FINAL_REPORT.pdf) is the manually compiled nine-page December 2026 manuscript. The earlier generated PDF remains in Git history. Its historical validation hash describes that earlier artifact, not the current publication. The original reproduction pipeline may regenerate the older report, so reproduce in a separate checkout to preserve the published paper. The obsolete automated LaTeX publication workflow was removed; software tests and linting remain enabled.
