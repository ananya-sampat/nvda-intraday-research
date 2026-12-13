# Reading and reproducing the public research

This branch contains three extensions to the original NVDA opening-range study: institutional capacity, event-level liquidity, and alpha discovery. The [original project](https://github.com/ananya-sampat/nvda-intraday-research/tree/main) remains on the default branch.

The public edition includes aggregate results, figures, research code, experiment registries and saved notebooks. Purchased data, account-specific download metadata and private execution ledgers are not required to read the results. Redistribution of derived market-data summaries is subject to the applicable Nasdaq data agreement; this edition is not a grant of market-data rights. See [Databento's redistribution FAQ](https://databento.com/pricing).

## Start with the research

| Study | Overview | Detailed paper | Reproduction |
|---|---|---|---|
| Capacity | [Summary](institutional/EXECUTIVE_SUMMARY.md) | [Paper](institutional/RESEARCH_PAPER.md) | [Guide](institutional/REPRODUCIBILITY.md) |
| Liquidity | [Summary](liquidity/EXECUTIVE_SUMMARY.md) | [Paper](liquidity/LIQUIDITY_STUDY.md) | [Guide](liquidity/REPRODUCIBILITY.md) |
| Alpha | [Summary](alpha/EXECUTIVE_SUMMARY.md) | [PDF](alpha/RESEARCH_PAPER.pdf) | [Guide](alpha/REPRODUCIBILITY.md) |

All three studies reuse the historical archive. The forecast protocol is prospective and has not been enrolled. No simulation result represents an actual fill.

## Public checks

Clone the published branch and install the dependencies using the instructions in the [README](../README.md). Run from the repository root:

```sh
python -m pytest -q
python -m ruff check src scripts tests
python scripts/verify_alpha_discovery.py
python scripts/assess_alpha_precision.py
```

The alpha verifier checks the saved numerical tables, experiment registry, figures, notebooks and fingerprints. The planning calculation uses published aggregate inputs only. The separate capacity publication checker can be invoked with:

```sh
python scripts/check_publication.py
```

It checks tracked release material and reconciles the capacity and liquidity tables. It originated in the capacity-only publication review; the combined public branch has a different set of files. A historical validation pass does not establish that this combined checkout passes every release check. Do not change archived hashes simply to suppress a discrepancy.

There are twelve notebooks in this branch: five original, three institutional, one liquidity and three alpha. The seven extension notebooks are intended to be read from the public aggregates. See the individual guides for notebook reproduction. Use a disposable checkout when regenerating any artifacts, since publication scripts may replace portfolio documentation and papers.

## Historical replay and private reconciliation

Exact regeneration of historical fills requires the original licensed inputs and private checkpoints. For example, the earlier capacity and liquidity audit accepts the root of a private archive:

```sh
python scripts/check_publication.py --private-root /path/to/licensed-checkout
```

The capacity milestone was `95570f7297384d51d314f7a76bbd8a006c048746` and the completed liquidity milestone was `40f338337c98d044fd3bb1cd1922309300d408c0`. These identify original research builds, not necessarily commits reachable from this public branch. Historical manifests may include fingerprints of documents subsequently redacted or revised for publication.

The [alpha reproduction guide](alpha/REPRODUCIBILITY.md) identifies the additional licensed inputs and the stages for exact replay, and the [validation guide](alpha/VALIDATION.md) describes the checks performed on the original research build.

Keep licensed data, individual fills, private forecasts and checkpoints outside Git.
