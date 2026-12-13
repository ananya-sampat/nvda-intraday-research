"""Publish the supplement from verified checkpoints; never rerun an order simulation."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import nbformat

from ai_hft.liquidity.analysis import TABLE, analyze, collect, liquidity
from ai_hft.liquidity.checks import milestone
from ai_hft.liquidity.figures import create_figures
from ai_hft.liquidity.resolution import raw_spots, resolution_table
from ai_hft.liquidity.tape import CFG, OUT, save_json

REPORTS = Path("reports/liquidity")
NOTEBOOK = Path("notebooks/liquidity/01_signal_windows_and_execution.ipynb")


def markdown(columns, rows):
    return "\n".join(
        [
            "| " + " | ".join(columns) + " |",
            "|" + "---|" * len(columns),
            *["| " + " | ".join(str(x) for x in row) + " |" for row in rows],
        ]
    )


def paper(volume, resolution, summary):
    tpl = Path("configs/liquidity/paper.md.in").read_text()
    v = volume.query("phase=='entry' and target_usd==2000000")
    values = {
        "volume_table": markdown(
            ["Horizon (s)", "10th pct (%)", "Median (%)", "90th pct (%)", "Signals at ≤5%"],
            [
                [
                    int(r.seconds),
                    f"{r.p10_pct:,.2f}",
                    f"{r.median_pct:,.2f}",
                    f"{r.p90_pct:,.2f}",
                    int(r.count_le_5pct),
                ]
                for r in v.itertuples()
            ],
        ),
        "resolution_table": markdown(
            [
                "Quote sampling",
                "Median gross increases",
                "Median added shares",
                "Median fraction retained",
            ],
            [
                [
                    f"{int(r.interval_ms)} ms" if r.interval_ms else "Every book update",
                    f"{r.median_increases:,.1f}",
                    f"{r.median_added_shares:,.0f}",
                    f"{r.median_fraction:.2%}",
                ]
                for r in resolution.sort_values("interval_ms", ascending=False).itertuples()
            ],
        ),
    }
    labels = {
        "grid_two_side": "1 s, both sides, event depth",
        "grid_sampled": "1 s, executable side, sampled depth",
        "grid_event_depth": "1 s, executable side, event depth",
        "grid_500ms": "500 ms grid, event depth",
        "event_front": "Event, 5 min, reference",
        "event_10min": "Event, 10 min",
        "event_twap": "Event, 5 min TWAP",
        "event_pov1": "Event, 1% POV",
        "event_persistent": "Event, persistent debit",
        "event_touch_limit": "Event, touch-only collar",
        "event_age100": "Event, 100 ms freshness",
        "event_100ms": "Event, 100 ms latency",
        "event_1000ms": "Event, 1,000 ms latency",
    }
    d = summary.set_index("name")
    values["execution_table"] = markdown(
        [
            "Execution setting",
            "Mean entry ($)",
            "Quantity completion",
            "Net P&L ($)",
            "Mean exit (s)",
        ],
        [
            [
                label,
                f"{d.loc[n, 'entry_mean']:,.0f}",
                f"{d.loc[n, 'completion']:.1%}",
                f"{d.loc[n, 'net']:,.0f}",
                f"{d.loc[n, 'exit_seconds_mean']:.0f}",
            ]
            for n, label in labels.items()
        ],
    )
    for key, value in values.items():
        tpl = tpl.replace("{{" + key + "}}", value)
    assert "{{" not in tpl
    (REPORTS / "LIQUIDITY_STUDY.md").write_text(tpl)


def notebook():
    cells = [
        (
            "md",
            "# NVDA liquidity at the breakout\n\nInvestigate the denominator first. All figures refer to XNAS regular sessions from April 1 through November 20, 2026. The 120 signals and both chronological periods have already informed prior research.",
        ),
        (
            "code",
            "from pathlib import Path\nimport pandas as pd\nfrom IPython.display import Image, display\nroot = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p/'configs/liquidity/study.json').exists())\nresults = root/'results/liquidity'\ndef table(name):\n    return pd.read_csv(results/'tables'/f'{name}.csv')\ndef figure(name):\n    display(Image(filename=str(results/'figures'/f'{name}.png'), width=900))",
        ),
        (
            "md",
            "## How large is the requested order?\n\nDivide whole shares required at the signal midpoint by subsequent venue prints. A 5% router needs time to accumulate its volume budget. The denominator below can be known only after the window.",
        ),
        (
            "code",
            "display(table('order_vs_window_volume').query(\"phase == 'entry' and target_usd == 2000000\")[['seconds','median_pct','p90_pct','count_le_5pct','zero_print_windows']])\nfigure('01_observed_volume')",
        ),
        (
            "md",
            "## Gross displayed additions and accessible shares\n\nFor each price and side retain a debit for shares consumed. Only observed reductions can retire that debit in the intermediate scenario. Accessible shares at arrival are bounded by the current touch and requested size. Repeated quotes confer no credit.",
        ),
        (
            "code",
            "display(table('sampling_resolution'))\ndisplay(table('paired_contrasts')[['base','changed','mean_entry_delta','entry_low','entry_high','daily_net_low','daily_net_high']])\nfigure('02_sampled_and_event_capacity')",
        ),
        (
            "md",
            "## Cost and liquidation\n\nThe price collar bounds the quoted execution price. An additional slippage reserve, fees and borrow enter cash. For an equal extra cost on every share bought or sold, the break-even amount per side is net P&L divided by twice the entry share count.",
        ),
        (
            "code",
            "r = table('execution_comparison').set_index('name').loc['event_front']\nprint(f'Net {r.net:,.2f} USD, cost threshold {r.break_even_per_side_dollars_per_share:.5f} USD/share/side')\ndisplay(table('impact_break_even').query(\"name == 'event_front'\")[['model','coef','sessions','net','daily_low','daily_high']])\nfigure('04_costs_and_participation')",
        ),
        (
            "md",
            "## Allocation decision\n\nRead the cash reserve scenarios together with the paired session intervals and the historical drawdown. Funding terms and the causal impact of own orders remain unobserved.",
        ),
        (
            "code",
            "display(table('capital_efficiency').query(\"name == 'event_front'\")[['capital','net_return_pct','stress_reserve_usd','after_hurdle']])\ndisplay(table('simultaneous_uncertainty').query(\"name == 'event_front'\"))\nfigure('06_uncertainty_and_break_even')",
        ),
        (
            "md",
            "The five-minute reference deployed materially more than the previous two-sided simulator. A wide daily earnings interval and a small remaining round-trip cost budget limit any conclusion about live profitability.",
        ),
    ]
    nb = nbformat.v4.new_notebook()
    nb.metadata["kernelspec"] = {
        "display_name": "Python 3",
        "language": "python",
        "name": "python3",
    }
    for i, (kind, content) in enumerate(cells):
        c = (
            nbformat.v4.new_markdown_cell(content)
            if kind == "md"
            else nbformat.v4.new_code_cell(content)
        )
        c.id = f"nvda-liquidity-{i:02d}"
        nb.cells.append(c)
    NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(nb, NOTEBOOK)
    subprocess.run([sys.executable, "-m", "ruff", "check", "--fix", str(NOTEBOOK)], check=True)
    subprocess.run([sys.executable, "-m", "ruff", "format", str(NOTEBOOK)], check=True)
    subprocess.run(
        [sys.executable, "scripts/execute_final_notebooks.py", "--one", str(NOTEBOOK)], check=True
    )
    checked = nbformat.read(NOTEBOOK, as_version=4)
    nbformat.validate(checked)
    return sum(c.cell_type == "code" and c.execution_count is not None for c in checked.cells)


def publish():
    frozen = milestone()
    d, w, p, b, s, checks = collect()
    v = liquidity(w, p)
    results = analyze(d, w, b, s)
    resolution = resolution_table()
    raw_dates = raw_spots()
    create_figures()
    paper(v, resolution, results)
    count = notebook()
    artifacts = sorted(
        [
            *TABLE.glob("*.csv"),
            *(OUT / "figures").glob("*.png"),
            OUT / "experiment_registry.jsonl",
            REPORTS / "LIQUIDITY_STUDY.md",
            NOTEBOOK,
        ]
    )
    checks.update(
        milestone=CFG["milestone"],
        archived_benchmarks=frozen,
        source_record_match_dates=raw_dates,
        all_positions_flat=True,
        checks=[
            "checkpoint signatures",
            "signal membership",
            "chronological fills and protective trigger",
            "FIFO borrow",
            "cash and inventory",
            "five raw DBN spot matches",
            "archived source and result preservation",
        ],
        notebook_executed_cells=count,
        bootstrap_seed=CFG["seed"],
        bootstrap_draws=CFG["bootstrap_reps"],
        artifacts={str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in artifacts},
    )
    save_json(OUT / "validation.json", checks)
    print(json.dumps({k: v for k, v in checks.items() if k != "artifacts"}, indent=2))
