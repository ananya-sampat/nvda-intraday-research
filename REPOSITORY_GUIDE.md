# Repository guide

Start with [the README](README.md) or the [nine-page research paper](reports/FINAL_REPORT.pdf). The [research history](reports/README.md) explains how the earlier experiments led to the final rule.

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
| Earlier experiments | [archive](archive/), [experiment registry](results/autonomous-summary/) |

The research code and original validation manifests are intentionally unchanged. Earlier experiments are kept for provenance, not recommended as the final replay entry point.

## Publication and historical integrity

The original publication scripts regenerate the README, Markdown reports and PDF. Before running the full publication pipeline, preserve this portfolio README or run in a separate checkout. The historical publication hash for README.md describes the original artifact, not this revised portfolio page. Do not overwrite historical manifests just to make documentation hashes match. The [reproduction guide](REPRODUCIBILITY.md) preserves the original technical instructions.

## Published research paper

The public PDF at [reports/FINAL_REPORT.pdf](reports/FINAL_REPORT.pdf) is the manually compiled nine-page December 2026 manuscript. The earlier generated PDF remains in Git history. Its historical validation hash describes that earlier artifact, not the current publication. The original reproduction pipeline may regenerate the older report, so reproduce in a separate checkout to preserve the published paper. The obsolete automated LaTeX publication workflow was removed; software tests and linting remain enabled.
