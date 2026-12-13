"""Offline checks for aggregate results, manuscript numbers, figures and notebook outputs."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

import nbformat
import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results/alpha"
DOC = ROOT / "reports/alpha"
PAPER = DOC / "RESEARCH_PAPER.md"
NBS = ROOT / "notebooks/alpha"
LABELS = {
    "Five-minute reference": "orb",
    "Five-minute ORB": "orb",
    "Ten-minute ORB": "ten_minute",
    "Book confirmation": "book_confirm",
    "Failed breakout reversal": "failure",
    "Afternoon trend": "pm_sync",
    "Afternoon absorption": "pm_absorb",
    "Exclusive portfolio": "exclusive",
    "Volatility sizing": "risk_budget",
    "Clock trend, exploratory": "clock_trend",
    "Clock with opposing queue": "clock_against",
    "Gross ridge": "ridge_gross",
    "Net ridge": "ridge_net",
    "Shallow tree": "tree_net",
    "Net ridge without flow": "no_flow",
    "Opposing queue": "queue_against",
}


def check(condition, why):
    if not condition:
        raise ValueError(why)


def read(name):
    return pd.read_csv(RES / "tables" / (name + ".csv"))


def amount(cell, number):
    cleaned = cell.replace(",", "").replace("−", "-").removesuffix(" bp").strip()
    x = number * 100 if cleaned.endswith("%") else number
    printed = cleaned.rstrip("%")
    decimals = len(printed.split(".")[1]) if "." in printed else 0
    check(abs(float(printed) - x) <= 0.500001 * 10 ** (-decimals), f"Printed {cell} vs {x}")


def verify_manuscript(text):
    tables = [x for x in text.split("\n\n") if x.startswith("| ")]
    check(len(tables) == 7, "Unexpected paper table count")
    refs = read("benchmarks").set_index("policy")
    perf = read("performance").set_index(["period", "strategy"])
    paths = read("conditional_paths").query("by=='direction+reason'").set_index("bucket")
    errors = read("prediction_errors").query("period=='late'").set_index("model")
    checks = 0
    for i, (table, number) in enumerate(zip(tables, [3, 4, 3, 9, 4, 6, 5], strict=True), 1):
        rows = table.splitlines()[2:]
        check(len(rows) == number, f"Row count for Table {i}")
        for j, line in enumerate(rows):
            label, *values = [v.strip() for v in line.strip("|").split("|")]
            if i == 1:
                r = refs.loc[["small_ioc", "event_front", "event_10min"][j]]
                expected = [r.trades, r.mean_entry, r.net, r.breakeven_bp]
            elif i == 2:
                r = perf.loc[["dev", "aug_sep", "oct_nov", "full"][j], "orb"]
                expected = [r.sessions, r.trades, r.impact_trades]
            elif i == 3:
                a = paths.loc["long+" + label.lower()]
                b = paths.loc["short+" + label.lower()]
                expected = [a.trades, a.net, b.trades, b.net]
            elif i == 4:
                r = perf.loc["full", LABELS[label]]
                expected = [r.trades, r.net / 1000, r.y05 / 1000, r.k25 / 1000, r.breakeven_bp]
            elif i == 5:
                r = errors.loc[LABELS[label]]
                expected = [r.selected, r.ratio, r.rank_ic, r.calibration_slope]
            elif i == 6:
                r = perf.loc["late", LABELS[label]]
                expected = [
                    r.trades,
                    r.mean_entry / 1e6,
                    r.net / 1000,
                    r.y05 / 1000,
                    r.k25 / 1000,
                    r.breakeven_bp,
                ]
            else:
                r = perf.loc["late", LABELS[label]]
                expected = [
                    r.sharpe,
                    r.win_rate,
                    r.profit_factor,
                    r.drawdown_usd / 1000,
                    r.daily_es05 / 1000,
                ]
            for cell, val in zip(values, expected, strict=True):
                amount(cell, val)
                checks += 1
    return checks


def publication_tables():
    """Independently cross-check the README, summary and later selection audit."""

    def rows(file, header, count):
        tables = [z for z in file.read_text().split("\n\n") if z.startswith("| " + header + " |")]
        check(len(tables) == 1, f"Missing or duplicate {header} table")
        lines = tables[0].splitlines()[2:]
        check(len(lines) == count, f"Unexpected {header} row count")
        return [[y.strip() for y in x.strip("|").split("|")] for x in lines]

    checked = 0
    path = DOC / "SELECTION_AUDIT.md"
    perf = read("performance").query("period=='late'").set_index("strategy")
    for f, tag in [
        (ROOT / "README.md", "Simulated policy"),
        (DOC / "EXECUTIVE_SUMMARY.md", "Strategy"),
    ]:
        for row, k in zip(
            rows(f, tag, 4), ["orb", "ten_minute", "ridge_gross", "ridge_net"], strict=True
        ):
            v = perf.loc[k]
            values = [
                v.trades,
                *([v.net] if tag == "Strategy" else []),
                v.breakeven_bp,
                v.y05,
                v.k25,
            ]
            for cell, target in zip(row[1:], values, strict=True):
                amount(cell, target)
                checked += 1
    folder = RES / "review"
    choices = pd.read_csv(folder / "screen_choices.csv").query("outcome=='net_target'")
    labels = {
        "updates_s": "Quote update rate",
        "move5": "Five-minute move",
        "queue_early": "Four-minute queue displacement",
    }
    for printed, c in zip(rows(path, "Scoring month", 4), choices.itertuples(), strict=True):
        name, n, test, picked, rank, rho = printed
        check(
            name == pd.Timestamp(c.month + "-01").month_name() and picked == labels[c.picked],
            "Wrong training choice",
        )
        for cell, target in zip(
            [n, test, rank, rho],
            [c.training, c.scored, c.queue_early_rank, c.queue_early_rho],
            strict=True,
        ):
            amount(cell, target)
            checked += 1
    original = (
        read("forecast_family").query("outcome=='net_target' and test=='pre_confirmation'").iloc[0]
    )
    more = (
        pd.read_csv(folder / "joint_errors.csv")
        .query("outcome=='net_target'")
        .set_index(["test", "block"])
    )
    for i, item in enumerate(rows(path, "Forecast", 5)):
        name, size, block, gain, interval, probability = item
        method = "screen_then_fit" if name == "Prior-only monthly choice" else "queue_early"
        check(
            int(size) == (16 if i == 0 else 82) and int(block) == [5, 5, 3, 10, 5][i],
            "Wrong family or block",
        )
        ref = original if i == 0 else more.loc[(method, int(block))]
        left, right = interval.strip("[]").split(", ")
        for cell, target in zip(
            [gain, left, right, probability],
            [ref.estimate, ref.simul_low, ref.simul_high, ref.max_t_p],
            strict=True,
        ):
            amount(cell, target)
            checked += 1
    precision = pd.read_csv(folder / "precision.csv").query("kappa==1")
    scenarios = [
        (150, "balanced"),
        (186, "balanced"),
        (252, "balanced"),
        (186, "uneven"),
        (186, "noisier"),
    ]
    for printed, (count, case) in zip(
        rows(DOC / "PROSPECTIVE_PRECISION.md", "Paired forecasts", 5), scenarios, strict=True
    ):
        n, description, reference, required = printed
        check(description.lower() == case, "Wrong analytical reference")
        match = precision[(precision.paired == count) & (precision.scenario == case)]
        check(len(match) == 1, "Ambiguous prospective precision scenario")
        r = match.iloc[0]
        for cell, target in zip(
            [n, reference, required],
            [r.paired, r.reference_probability, r.required_kappa],
            strict=True,
        ):
            amount(cell, target)
            checked += 1
    return checked


def links(doc, source):
    count = 0
    for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", source):
        if target.startswith(("https://", "http://", "#")):
            continue
        path = (doc.parent / unquote(target.split("#", 1)[0])).resolve()
        check(
            path.is_relative_to(ROOT) and path.exists(),
            f"Broken local link in {doc.name}: {target}",
        )
        count += 1
    return count


def editorial_checks():
    paper = PAPER.read_text()
    checks = verify_manuscript(paper)
    check(paper.count("<!-- page -->") == 18, "Missing article sections")
    check(paper.splitlines().count("$$") == 16, "Display delimiters")
    check(paper.count("![") == 10, "Expected ten embedded charts")
    return checks


def compare_registry(registry):
    """Reconcile every field, including nulls, and require one-to-one coverage of each table."""
    scenarios = read("execution_sensitivity")
    perf = read("performance")
    controls = perf[perf.strategy.isin(["cash", "ten_minute"]) & perf.period.isin(["full", "late"])]
    design = {
        "frozen benchmark": (read("benchmarks"), ("policy",)),
        "archived fixed-mask comparison": (
            read("archive_contrasts"),
            ("strategy", "base", "alternative"),
        ),
        "controls": (controls, ("strategy", "period")),
        "policies": (scenarios, ("strategy", "period", "contract", "request")),
    }
    remaining = {}
    for name, (df, keys) in design.items():
        remaining[name] = {tuple(x[k] for k in keys): x for x in df.to_dict("records")}
        check(len(remaining[name]) == len(df), f"Repeated aggregate key in {name}")
    count = 0
    diagnostics = set()
    for item in registry:
        group = item["type"]
        if group == "mechanism diagnostic":
            location = item["table"]
            check(location == f"tables/{item['id'].split('/')[-1]}.csv", "Wrong diagnostic pointer")
            check(location not in diagnostics, "Duplicate diagnostic table")
            check(item["rows"] == len(pd.read_csv(RES / location)), "Wrong diagnostic count")
            diagnostics.add(location)
            continue
        row = item["result"]
        if group in {"benchmark", "initial", "allocation", "adaptive"}:
            group = "controls" if row["strategy"] in {"ten_minute", "cash"} else "policies"
        check(group in design, f"Unknown group {group}")
        identity = tuple(row[k] for k in design[group][1])
        expected = remaining[group].pop(identity, None)
        check(expected is not None, f"Missing or duplicate result for {item['id']}")
        check(set(expected) == set(row), f"Unexpected columns for {item['id']}")
        for key, value in row.items():
            other = expected[key]
            if value is None:
                same = pd.isna(other)
            elif isinstance(value, (bool, str)):
                same = value == other
            else:
                count += 1
                same = np.isfinite(value) and np.isclose(value, other, rtol=1e-10, atol=1e-10)
            check(same, f"Mismatch for {item['id']} in {key}")
    check(len(diagnostics) == 7 and not any(remaining.values()), "Incomplete registry")
    return count


def artifacts():
    validation = json.loads((RES / "validation.json").read_text())
    sources = (json.dumps(validation["source_sha256"], indent=2) + "\n").encode()
    check(
        hashlib.sha256(sources).hexdigest() == validation["research_fingerprint"],
        "Source manifest drift",
    )
    for group in ["source_sha256", "artifacts"]:
        for name, digest in validation[group].items():
            f = ROOT / name
            check(
                f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == digest,
                f"Drift at {name}",
            )
    registry = [json.loads(v) for v in (RES / "experiment_registry.jsonl").read_text().splitlines()]
    check(
        len({v["id"] for v in registry}) == len(registry) == validation["registry_entries"],
        "Registry mismatch",
    )
    check(
        all(row["fingerprint"] == validation["research_fingerprint"] for row in registry),
        "Different experiment configurations",
    )
    count = compare_registry(registry)
    review = RES / "review"
    precision = json.loads((review / "precision.json").read_text())
    check(
        precision["prospective_records_accessed"] == precision["executed_orders"] == 0
        and precision["rows"] == len(pd.read_csv(review / "precision.csv")) == 54,
        "Wrong reference design",
    )
    for name, ref in (precision["source_sha256"] | precision["artifacts"]).items():
        check(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == ref,
            f"Planning input drift at {name}",
        )
    clock = json.loads((review / "prefix_audit.json").read_text())
    check(
        clock["resolved"] == clock["unresolved_one_minute_earlier"] == validation["sessions"]
        and clock["matched_features"] == validation["breakouts"]
        and clock["matched_lagged_daily_forecasts"] == validation["forecast_eligible_dates"]
        and clock["max_abs_difference_bp"] < 1e-9,
        "Clock reconciliation failed",
    )
    for name, ref in clock["source_sha256"].items():
        check(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == ref, f"Clock drift at {name}"
        )
    m = json.loads((review / "validation.json").read_text())
    check(
        m["historical_fingerprint"] == validation["research_fingerprint"], "Review research drift"
    )
    for name, ref in (m["source_sha256"] | m["artifacts"]).items():
        check(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == ref, f"Review drift at {name}"
        )
    additions = [json.loads(row) for row in (review / "registry.jsonl").read_text().splitlines()]
    check(len({r["id"] for r in additions}) == len(additions) == 5, "Incomplete review log")
    check(
        all(
            r["rows"] == len(pd.read_csv(ROOT / r["result"]))
            and r["executed_orders"] == 0
            and r["retrospective"]
            for r in additions
        ),
        "Review scope mismatch",
    )
    figures = json.loads((RES / "figure_manifest.json").read_text())
    extra = json.loads((review / "figure.json").read_text())
    check(
        next(iter(extra.values()))["source_sha256"]
        == hashlib.sha256((ROOT / "scripts/plot_alpha_review.py").read_bytes()).hexdigest(),
        "Review plot source drift",
    )
    figures.update(extra)
    images = set()
    for name, meta in figures.items():
        file = ROOT / name
        with Image.open(file) as im:
            check(
                im.size == (meta["width"], meta["height"]) and im.width >= 2200,
                "Bad image geometry",
            )
            im.verify()
        check(
            hashlib.sha256(file.read_bytes()).hexdigest() == meta["sha256"], "Image digest mismatch"
        )
        images.add(meta["sha256"])
    check(len(images) == 10, "Duplicate or missing chart")
    return count, images


def validate_release():
    n, images = artifacts()
    checks = editorial_checks()
    count = cells = html_tables = 0
    used = set()
    for file in [*DOC.glob("*.md"), ROOT / "README.md"]:
        count += links(file, file.read_text())
    summary = {}
    for path in sorted(NBS.glob("*.ipynb")):
        nb = nbformat.read(path, 4)
        nbformat.validate(nb)
        codes = [c for c in nb.cells if c.cell_type == "code"]
        for cell in nb.cells:
            if cell.cell_type == "markdown":
                count += links(path, cell.source)
        for position, c in enumerate(codes, 1):
            check(c.execution_count == position and c.outputs, "Unexecuted notebook cell")
            for output in c.outputs:
                check(
                    output.output_type != "error" and output.get("name") != "stderr",
                    "Failed notebook output",
                )
                html_tables += int("<table" in output.get("data", {}).get("text/html", ""))
                png = output.get("data", {}).get("image/png")
                if png:
                    used.add(hashlib.sha256(base64.b64decode(png)).hexdigest())
        cells += len(codes)
        summary[path.name] = len(codes)
    check(len(summary) == 3 and used == images, "Notebook figures do not match published PNGs")
    paths = [
        *RES.glob("*.json*"),
        *(RES / "review").glob("*.json*"),
        *(RES / "review").glob("*.csv"),
        ROOT / "configs/alpha_review.json",
        ROOT / "configs/alpha_precision.json",
        *(RES / "tables").glob("*.csv"),
        *DOC.glob("*.md"),
        *NBS.glob("*.ipynb"),
        *(ROOT / "configs/alpha").glob("*.json"),
    ]
    for f in paths:
        check(
            not re.search(r"/Users/|/private/tmp/|/home/|db-[a-zA-Z0-9]{26,}", f.read_text()),
            "Potential local path or key in " + f.name,
        )
    return {
        "manuscript_numeric_cells": checks,
        "registry_numeric_cells": n,
        "additional_table_values": publication_tables(),
        "local_links": count,
        "notebook_cells": cells,
        "notebook_tables": html_tables,
        "unique_notebook_pngs": len(used),
        "notebooks": summary,
    }


def pdf_check(python):
    command = """
from pypdf import PdfReader
import sys
r=PdfReader(sys.argv[1])
assert len(r.pages)==len(r.outline)==19
for i,page in enumerate(r.pages,1):
    t=page.extract_text()
    assert len(t)>450 and "INTRADAY RESEARCH" in t
    assert f"{i:02}" in t
assert "152.7" in r.pages[10].extract_text()
assert "0.064" in r.pages[14].extract_text()
assert "0.159" in r.pages[15].extract_text()
assert "2.53%" in r.pages[15].extract_text()
assert len(r.pages[-1].get('/Annots',[]))>=6
print('PDF verified with 19 pages, 19 bookmarks and external references')
"""
    subprocess.run([python, "-c", command, str(PAPER.with_suffix(".pdf"))], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf-python", help="Interpreter with pypdf installed, for the optional PDF audit"
    )
    args = parser.parse_args()
    print(json.dumps(validate_release(), indent=2))
    if args.pdf_python:
        pdf_check(args.pdf_python)
