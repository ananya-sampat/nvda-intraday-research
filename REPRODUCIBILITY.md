# Reproducing the research

This checkout contains the reviewed code, configurations, aggregate evidence, paper, and four executed notebooks. Licensed market observations and private ledgers are intentionally absent.

## Environment

The tested environment is Python 3.12. Install the pinned dependencies with:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

For the original empirical replay, independently provide the licensed Databento XNAS.ITCH MBP-1 sessions described in [`data/README.md`](data/README.md). Set the local input roots in the relevant configuration. Do not place licensed input files or private ledgers in Git.

## Checks that do not require licensed data

```sh
python -m pytest -q
python -m ruff check .
python scripts/check_publication.py
```

The notebooks use the checked-in aggregate evidence and can be executed in order with Jupyter. The shadow dashboard demonstration is a deterministic, synthetic **software demonstration**, not empirical trading evidence:

```sh
python examples/shadow_demo.py
```

The frozen historical replay requires the local session data and the separately retained archive. The public checkout cannot claim exact replay reconciliation without those materials. The [shadow guide](docs/shadow/README.md) describes the replay boundary and simulated-fill assumptions.

## Paper

The 12-page paper is at [`paper/nvda.pdf`](paper/nvda.pdf); its editable source is [`paper/nvda.tex`](paper/nvda.tex). To rebuild where LaTeX is installed:

```sh
cd paper && latexmk -pdf -interaction=nonstopmode nvda.tex
```

See the [`publication and data-provenance note`](docs/PUBLICATION.md) before redistributing the aggregate empirical outputs.
