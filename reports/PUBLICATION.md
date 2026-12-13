# Reproducing the public edition

The public edition covers the original two-stock research, the frozen opening-range strategy and its two execution studies. The institutional numerical tables, experiment registries and the complete event-level liquidity paper are preserved. The public notebooks load aggregate tables and figures. The release omits purchased data, account-specific download metadata, execution ledgers, sampled price paths and per-order charts. Historical validation manifests describe their original builds. Their file counts and hashes for redacted documents refer to those builds. Public redistribution of the remaining derived summaries is subject to the terms for the purchased Nasdaq dataset. [Databento redistribution FAQ](https://databento.com/pricing)

## Reading and checking the results

Start with the [capacity paper](institutional/RESEARCH_PAPER.md) for the effect of raising risk limits and the [liquidity paper](liquidity/LIQUIDITY_STUDY.md) for the matched comparisons of book sampling and side-specific depth. Both compare scenarios on previously examined history. The [experiment registries for capacity](../results/institutional/experiment_registry.jsonl) and [liquidity](../results/liquidity/experiment_registry.jsonl) include the other policies.

Follow the Python setup in the [README](../README.md). From a checkout or a clean source export, run the following commands.

```sh
python scripts/check_publication.py --execute-notebooks
python -m pytest -q
python -m ruff check src scripts tests
python -m ruff format --check src scripts tests
```

The publication check reads tracked files, verifies relative links and image integrity, checks the saved liquidity artifact fingerprints and matches the README to the tables. The notebook option executes all nine notebooks in temporary copies. A reader can inspect the entire public study without a vendor account.

## Checking the private research archive

A researcher with the original local artifacts can independently reconcile the public tables. Pass the **root of the private checkout**, which contains `results/institutional/private/` and `results/liquidity/private/`:

```sh
python scripts/check_publication.py --private-root /path/to/licensed-checkout
```

This reads the historical checkpoints without changing them. It reconciles entry values, cash, modeled costs, inventory, fill timing, bootstrap intervals and additional impact scenarios. The simulator records counterfactual fills against a single historical venue. Nothing in this check measures the price response to a live order.

For exact regeneration, use a separate private copy of the original research repository. The capacity milestone is `95570f7297384d51d314f7a76bbd8a006c048746` and the completed liquidity milestone is `40f338337c98d044fd3bb1cd1922309300d408c0`. The [capacity instructions](institutional/REPRODUCIBILITY.md) and [liquidity instructions](liquidity/REPRODUCIBILITY.md) specify the licensed inputs, cache layout and execution stages. Run the historical writers and archive validators there. They check the original branch and file hashes and regenerate private notebook outputs and case studies. The public edition retains the aggregate tables and the strategy and execution code for inspection. Exact archive reconciliation requires the original private ledgers.

To render the public original-strategy paper with the same mathematical expressions shown in Markdown, install the additional PDF dependency and run:

```sh
python -m pip install -r requirements-pdf.txt
python scripts/render_final_pdf.py
```
