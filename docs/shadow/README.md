# NVDA shadow system

The shadow engine feeds the same observed event stream to independent paper accounts for the five-minute ORB, five-minute delayed entry, LSMC entry, the immediate fixed-deadline control and cash. Each tracks its own cash, orders, fills and inventory. Each simulated account sees its own copy of displayed depth. Adding their P&Ls would count the same historical supply more than once.

No broker connector exists. Every fill is a market-data-based simulation and cannot establish how the hypothetical order would affect the market. No capital is deployed.

Read the [strategy and execution walkthrough](EXECUTION.md), [proposed V2 protocol](PROTOCOL.md), [sample and impact reconciliations](../RESULTS.md), and [publication data boundaries](../PUBLICATION.md).

## Install

Tested with the included research environment's pinned Python 3.12 packages. Supply the licensed data separately. To prepare a new environment with a compatible Python:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,notebooks]'
```

The pinned components used for the V2 rehearsal are also listed in [requirements.txt](../../configs/shadow/requirements.txt). Do not put a feed key in the repository.

## Offline public checks

```sh
python -m pytest -q
python -m ruff check src scripts tests examples tools
python -m ruff format --check src scripts tests examples tools
python tools/publication/notebooks.py
python examples/shadow_demo.py --out build/shadow-demo
```

The [four notebooks](../../notebooks/01_signal_and_execution.ipynb) read only reviewed aggregate tables and images. They execute with a socket-free IPython kernel. The toy dashboard demo calls the production renderer and event engine with generated data. It writes five HTML pages to a local ignored build folder and never connects to a provider.

To open it after generating, run `python3 -m http.server --directory build/shadow-demo 8000` and visit `http://127.0.0.1:8000`. The pages and values are synthetic.

## What the rehearsal checked

The shadow engine was exercised through chronological replay on previously examined sessions. Its separate accounts, event ordering, fills, costs, impact adjustments and end-of-session flatness were checked against private research results. The private session and execution ledgers are deliberately not included here. This is a software rehearsal, not evidence of live fills or an independently validated trading edge.

A signed-receipt fixture test exercised the live guards with an in-process test signer and no network connection. It is not an independently operated witness. Historical MBP-1 records do not include live local receipt clocks or all venue-status messages.

The 100 ms slower-feed stress changed the number of confirmed signals from 66 to 68. This includes changes to the signal path, not just fill quality. It is an altered-clock historical sensitivity.

## Start an offline historical replay

The public checkout does not include the licensed session data or private LSMC training history. It cannot run the full historical replay here. Place licensed inputs in the local project paths documented in [the data guide](../../data/README.md) and [reproduction steps](../../REPRODUCIBILITY.md). Keep them out of Git. Those records also do not reproduce local clocks or an external receipt.

Once the required paths exist, replay one already examined date or the full examined calendar:

```sh
python scripts/shadow_replay.py --day 2026-08-03
python scripts/shadow_replay.py --all --mode both --workers 2
python scripts/shadow_sdk_check.py
python scripts/shadow_reconcile.py
```

The runners write protected audit records to `results/shadow/private/`. They reuse existing checkpoints. The report writer has separate `--write` behavior.

`python scripts/shadow_reconcile.py` compares replay output with the V1 private archives. A public export has no V1 individual ledgers and cannot perform this reconciliation. It will fail clearly until those private records are provided locally. This is expected. The public aggregates are for reading and tests.

## Dashboard demonstration

```sh
python examples/shadow_demo.py --out build/shadow-demo
```

The HTML starts with **SYNTHETIC DEMO**. It generates a fictional quote tape, uses a deterministic toy ridge fit to illustrate enter and wait actions, processes partial simulated children and a stop, and ends all five accounts flat. It creates no P&L dataset, does not enroll the prospective study, and is never labelled a historical replay.

## Frozen research status

The V2 strategy implementation was frozen for a proposed prospective experiment. It includes one shared observable stream, sequential LSMC decisions, separate portfolio accounting, timed orders, risk limits, recovery and a local display. The historical replay was reconciled against private calculations.

The append-only external receipt service is provided as source at [`tools/shadow/witness_server.py`](../../tools/shadow/witness_server.py). The service was not deployed for this study. A local hash chain or test signer is not independent evidence of when a decision was recorded; production use requires a separately operated custodian and retained receipts.

The amendment still requires owner approval to enroll, appropriate data rights, live-feed testing, an independently operated receipt service and a new calendar. This repository contains the implementation freeze and proposed protocol, not a private enrollment, signer, receipt archive, fitted model or prospective score.

The live-entry commands are deliberately omitted from this public guide because the reviewed public checkout lacks the private enrollment and V1 freeze records they require. See the protocol for what evidence and authorizations a future operator would need.

`python scripts/shadow_live.py status` is an offline integrity check. It requires the separate private V1 enrollment freeze. It must fail closed in this public checkout. No live-feed run is available here.
