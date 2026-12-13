"""Check tracked release material and reconcile the README to saved research outputs.

Run from the repository root. With --private-root, read the original ignored
ledgers and checkpoints without invoking any replay or publication writer.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import nbformat
import numpy as np
import pandas as pd
from PIL import Image

LEAK = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}"
    r"|\bgithub_pat_[a-zA-Z0-9_]{30,}|\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}"
    r"|\bxox[baprs]-[A-Za-z0-9-]{20,}|\bdb-[A-Za-z0-9]{26,}"
    r"|https?://[^/\s:@]+:[^/\s@]+@"
    r"|(?i:\b(?:api[_-]?key|access[_-]?token|password|secret[_-]?key)\s*[:=]\s*"
    r"""["'][A-Za-z0-9_+=/-]{12,}["'])"""
)
HOME = re.compile(r"""(?:/Users/|/home/)[\w.-]+/|[A-Z]:\\Users\\[\w.-]+\\|file:/{3}[A-Za-z]""")
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\n]+)\)")
RAW = {".dbn", ".zst", ".parquet", ".pkl", ".arrow", ".feather", ".zip", ".log", ".pem"}
TABLE = Path("results/liquidity/tables")


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def check_text(text, name):
    ensure(not LEAK.search(text), f"Possible credential in {name}")
    ensure(not HOME.search(text), f"Machine-specific path in {name}")


def check_markdown(text, name):
    for line in text.splitlines():
        if line.startswith("|"):
            fields = {part.strip().lower() for part in line.split("|")}
            ensure(not {"side", "shares", "price"} <= fields, f"Individual trade table in {name}")


def release_files():
    if Path(".git").exists():
        names = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")[:-1]
        return {Path(name) for name in names}
    ensure(Path("configs/liquidity/study.json").exists(), "Run from the project root")
    # A GitHub source archive has no index. Inspect its files, excluding only tooling caches.
    skip = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".ipynb_checkpoints"}
    paths = set()
    for directory, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in skip and not d.endswith(".egg-info")]
        paths.update(Path(directory) / f for f in files if f != ".DS_Store")
    return paths


def check_tree():
    paths = release_files()
    targets = {p.resolve() for p in paths}
    folders = {parent for target in targets for parent in target.parents}
    images = {hashlib.sha256(p.read_bytes()).digest() for p in paths if p.suffix == ".png"}
    links = 0
    notebooks = 0
    for p in sorted(paths):
        ensure(p.is_file() and not p.is_symlink(), f"Missing file or symlink: {p}")
        ensure(
            p.suffix not in RAW
            and "private" not in p.parts
            and not p.is_relative_to("data/raw")
            and not p.is_relative_to("data/processed")
            and not (p.name.startswith(".env") and p.name != ".env.example"),
            f"Private/intermediate file: {p}",
        )
        markdown = ""
        if p.suffix == ".png":
            with Image.open(p) as image:
                check_text(str(image.info), p)
                image.verify()
            continue
        if p.suffix == ".pdf":
            # Compressed PDF text and pages are checked separately during release review.
            ensure(p.read_bytes().startswith(b"%PDF-"), "Invalid PDF")
            continue
        text = p.read_text()
        check_text(text, p)
        if p.suffix == ".json":
            json.loads(text)
        if p.suffix == ".jsonl":
            for line in text.splitlines():
                json.loads(line)
        if p.suffix == ".csv":
            header = set(pd.read_csv(p, nrows=0).columns)
            ensure(
                not header.intersection(
                    {"decision_ns", "fill_ns", "exit_price", "ts_recv", "bid_px_00"}
                ),
                f"Record-level CSV: {p}",
            )
        if p.suffix == ".ipynb":
            n = nbformat.reads(text, as_version=4)
            nbformat.validate(n)
            notebooks += 1
            markdown = "\n".join(c.source for c in n.cells if c.cell_type == "markdown")
            for c in n.cells:
                ensure(not c.get("attachments"), f"Unreviewed attachment in {p}")
                if c.cell_type == "code":
                    ensure(
                        not re.search(
                            r"private_table\(|['\"](?:private/[^'\"]*|trades|daily_pnl)\.csv['\"]",
                            c.source,
                        ),
                        f"Private input in public notebook: {p}",
                    )
                    ensure(c.execution_count is not None, f"Unexecuted cell in {p}")
                    for out in c.outputs:
                        ensure(out.output_type != "error", f"Captured error in {p}")
                        payload = out.get("data", {})
                        ensure(
                            set(payload) <= {"text/plain", "text/html", "image/png"},
                            f"Unreviewed notebook output in {p}",
                        )
                        if "image/png" in payload:
                            digest = hashlib.sha256(
                                base64.b64decode(payload["image/png"], validate=True)
                            ).digest()
                            ensure(digest in images, f"Notebook embeds an unreviewed figure: {p}")
                        rendered = str(out.get("data", {}).get("text/plain", "")) + str(
                            out.get("data", {}).get("text/html", "")
                        )
                        ensure(
                            not re.search(
                                r"\b(fill_ns|exit_fill_ns|exit_price|decision_ns)\b", rendered
                            ),
                            f"Ledger fields in notebook output: {p}",
                        )
        elif p.suffix == ".md":
            markdown = text
        check_markdown(markdown, p)
        for m in LINK.finditer(re.sub(r"\x60{3}.*?\x60{3}", "", markdown, flags=re.DOTALL)):
            url = urlsplit(m[1].strip("<>"))
            if url.scheme or url.netloc or not url.path:
                continue
            dest = (p.parent / unquote(url.path)).resolve()
            ensure(dest in targets or dest in folders, f"Untracked or broken link in {p}: {m[1]}")
            links += 1
    print(f"{len(paths)} publication files, {links} local links and {notebooks} notebooks checked.")


def read_public():
    def table(name):
        return pd.read_csv(TABLE / f"{name}.csv")

    archived = json.loads(Path("results/liquidity/validation.json").read_text())
    for name, digest in archived["artifacts"].items():
        ensure(hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, f"Changed: {name}")
    baseline = json.loads(Path("results/institutional/baseline_audit.json").read_text())
    curve = pd.read_csv("results/institutional/tables/capacity_no_additional_impact.csv")
    capacity_dir = Path("results/institutional")
    registered = pd.DataFrame(
        [
            row
            for line in (capacity_dir / "experiment_registry.jsonl").read_text().splitlines()
            for row in json.loads(line)["periods"]
        ]
    )
    archived_rows = pd.concat([curve, pd.read_csv(capacity_dir / "tables/impact_sensitivity.csv")])
    by = ["method", "scale", "impact_model", "impact_y", "sample", "period"]
    pd.testing.assert_frame_equal(
        registered.set_index(by).sort_index(),
        archived_rows.set_index(by).sort_index(),
        check_like=True,
        check_dtype=False,
        atol=1e-8,
        rtol=1e-8,
    )
    print(
        f"{len(archived_rows):,} institutional policy, period and impact rows reconcile with the registry."
    )
    curve = curve.query("period == 'all'").set_index(["method", "scale"])
    execs = table("execution_comparison").set_index("name")
    impact = table("impact_break_even").set_index(["name", "model", "coef"])
    directional = table("legacy_directional_bridge").set_index("metric").value
    five, ten = execs.loc["event_front"], execs.loc["event_10min"]
    rows = [
        (baseline["mean_entry_notional"], baseline["net_pnl"]),
        curve.loc[("frozen_ioc", 1000), ["mean_entry_notional", "net_pnl"]],
        curve.loc[("front300_childfees_decisionbound", 1000), ["mean_entry_notional", "net_pnl"]],
        (directional["entry_notional"], directional["net_pnl"]),
        (five.entry_mean, five.net),
        (ten.entry_mean, ten.net),
    ]
    article = Path("README.md").read_text()
    for size, pnl in rows:
        ensure(f"| {size:,.0f} | {pnl:,.0f} |" in article, "README capacity table mismatch")
    volume = (
        table("order_vs_window_volume")
        .query("phase == 'entry' and seconds == 300 and target_usd == 2000000")
        .iloc[0]
    )
    sqrt = impact.loc[("event_front", "daily_sqrt", 0.5)]
    stress = impact.loc[("event_front", "window_participation", 25)]
    for literal in [
        f"{ten.entry_mean / rows[0][0]:.0f}×",
        f"{five.break_even_rt_bps:.2f} bp",
        f"{volume.median_pct:.2f}%",
        f"−{abs(five.hurdle_daily_ci_low):,.0f} to +{five.hurdle_daily_ci_high:,.0f}",
        f"{sqrt.sessions:.0f} dates",
        f"USD {sqrt.pre_impact_net:,.0f} to USD {sqrt.net:,.0f}",
        f"USD {abs(stress.net):,.0f} loss",
    ]:
        ensure(literal in article, f"README claim mismatch: {literal}")
    ensure(
        baseline["sessions"] == five.sessions == ten.sessions == stress.sessions == 163
        and five.round_trips == ten.round_trips == archived["signals"] == 120
        and baseline["trades"] == 93
        and stress.net < 0,
        "Sample, trade count or cost-stress discrepancy",
    )
    print(
        f"{len(archived['artifacts'])} frozen artifacts match SHA-256. Mean entry ratio "
        f"{ten.entry_mean / rows[0][0]:.4f}×. README headline and table reconcile."
    )
    return execs, impact, curve, baseline, directional, volume


def private_check(root, public):
    from ai_hft.liquidity.analysis import POLICIES, audit_fills, blocks

    execs, impact, curve, baseline, directional, volume = public
    old = root / "results/institutional/private"
    folder = root / "results/liquidity/private"
    small = pd.read_csv(old / "baseline_trades.csv")
    costs = small[["spread_cost", "slippage", "fees", "borrow_cost"]].sum().sum()
    np.testing.assert_allclose(
        [len(small), (small.price * small.shares).mean(), small.net_pnl.sum(), costs],
        [
            baseline["trades"],
            baseline["mean_entry_notional"],
            baseline["net_pnl"],
            baseline["total_modeled_cost"],
        ],
        rtol=0,
        atol=1e-7,
    )
    for name, frame, size in [
        ("frozen_ioc", "ioc_trades", 1000),
        ("front300_childfees_decisionbound", "visibility_daily", 1000),
    ]:
        g = pd.read_csv(old / f"{frame}.csv").query("method == @name and scale == @size")
        saved = curve.loc[(name, size)]
        active = g[g.entry_notional > 0]
        np.testing.assert_allclose(
            [active.entry_notional.mean(), g.net_pnl.sum(), len(active)],
            [saved.mean_entry_notional, saved.net_pnl, saved.trades],
        )
    d = pd.read_parquet(folder / "daily_analysis.parquet")
    ledger = d.set_index(["date", "name"])
    ensure(ledger.index.is_unique, "Duplicate session-policy rows")
    dates = sorted(d.date.unique())
    ensure(len(dates) == 163 and set(d.name) == set(execs.index), "Missing dates or policies")
    count = 0
    bridges = []
    for day in dates:
        book = pd.read_parquet(folder / "replay" / f"{day}.parquet")
        checkpoint = json.loads((folder / "replay" / f"{day}.json").read_text())
        if checkpoint["legacy"]:
            bridges.append(checkpoint["legacy"])
        for name, fills in book.groupby("policy"):
            row = ledger.loc[(day, name)]
            audit_fills(fills, row, POLICIES[name])
            entry = fills.signed_entry_qty > 0
            np.testing.assert_allclose(
                fills.loc[entry, "price"] @ fills.loc[entry, "signed_entry_qty"],
                row.entry,
                rtol=0,
                atol=1e-6,
            )
        ensure(len(book) == ledger.loc[day].children.sum(), f"Fill count mismatch on {day}")
        count += len(book)
    ensure(count == 2_143_041, "Archive fill count mismatch")
    bridge = pd.DataFrame(bridges)
    np.testing.assert_allclose(
        [bridge.entry_notional.mean(), bridge.net_pnl.sum()],
        [directional["entry_notional"], directional["net_pnl"]],
        rtol=1e-8,
    )
    w = pd.read_parquet(folder / "order_vs_volume.parquet").query(
        "phase == 'entry' and seconds == 300 and target_usd == 2000000"
    )
    np.testing.assert_allclose(w.participation_pct.median(), volume.median_pct)
    for name, g in d.sort_values("date").groupby("name"):
        a = g[g.shares > 0]
        saved = execs.loc[name]
        ref = g.net.to_numpy()
        lo, hi = np.quantile(ref[blocks(len(g))].mean(1), [0.025, 0.975])
        np.testing.assert_allclose(
            [
                len(g),
                len(a),
                a.entry.mean(),
                ref.sum(),
                g.gross.sum(),
                g.fees.sum(),
                g.borrow.sum(),
                g.spread.sum(),
                g.slippage.sum(),
                ref.sum() / g.entry.sum() * 1e4,
                lo,
                hi,
            ],
            [
                saved.sessions,
                saved.round_trips,
                saved.entry_mean,
                saved.net,
                saved.gross_mid,
                saved.fees,
                saved.borrow,
                saved.spread,
                saved.slippage,
                saved.break_even_rt_bps,
                saved.hurdle_daily_ci_low,
                saved.hurdle_daily_ci_high,
            ],
            rtol=1e-8,
            atol=1e-6,
        )
        valid = g.dropna(subset=["impact_unit"])
        unit = (
            a.entry * np.sqrt(a.shares / a.entry_volume) + a.exit * np.sqrt(a.sold / a.exit_volume)
        ).sum() / 1e4
        for (model, coef), result in impact.loc[name].iterrows():
            if model == "daily_sqrt":
                n, net = len(valid), (valid.net - coef * valid.impact_unit).sum()
            else:
                ensure(model == "window_participation", f"Unknown model {model}")
                n, net = len(g), ref.sum() - coef * unit
            np.testing.assert_allclose(
                [n, net], [result.sessions, result.net], rtol=1e-8, atol=1e-6
            )
    print(
        f"Reconciled {count:,} simulated child fills, {len(execs)} policies, {len(impact)} impact scenarios."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--private-root", type=Path, help="Read-only original checkout with ledgers"
    )
    parser.add_argument(
        "--execute-notebooks", action="store_true", help="Run all notebooks in temporary copies"
    )
    args = parser.parse_args()
    check_tree()
    public = read_public()
    if args.execute_notebooks:
        for p in sorted(Path("notebooks").rglob("*.ipynb")):
            with tempfile.TemporaryDirectory() as folder:
                temp = Path(folder) / p.name
                shutil.copyfile(p, temp)
                subprocess.run(
                    [sys.executable, "scripts/execute_final_notebooks.py", "--one", str(temp)],
                    check=True,
                )
    if args.private_root:
        private_check(args.private_root, public)


if __name__ == "__main__":
    main()
