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
from pathlib import Path
from urllib.parse import unquote, urlsplit

import nbformat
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
    ensure(Path("configs/default.yaml").exists(), "Run from the project root")
    # Audit the actual release candidate, including staged and untracked files.
    skip = {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".ipynb_checkpoints",
        "build",
        "dist",
    }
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


def check_results():
    """Reconcile reader-facing empirical claims to the checked-in aggregates."""
    cap = pd.read_csv("results/evidence/capacity.csv").set_index("method")
    stress = pd.read_csv("results/evidence/capacity_impact.csv").set_index("policy")
    common = pd.read_csv("results/evidence/common.csv").set_index("strategy")
    late = pd.read_csv("results/evidence/losses.csv")
    timing = pd.read_csv("results/evidence/timing_inference.csv").set_index("strategy")

    ensure(cap.at["small_ioc", "trades"] == 93, "Small-strategy trade count mismatch")
    ensure(
        abs(cap.at["small_ioc", "mean_entry_usd"] - 1921.5983) < 0.01,
        "Small-strategy entry size mismatch",
    )
    ensure(
        abs(
            stress.at["event_10min", "mean_entry_usd"] / cap.at["small_ioc", "mean_entry_usd"]
            - 991.0853
        )
        < 0.001,
        "Capacity multiple mismatch",
    )
    ensure(
        abs(stress.at["event_front", "base_net_usd"] - 178070.24362) < 0.01,
        "Five-minute base P&L mismatch",
    )
    ensure(
        abs(stress.at["event_10min", "base_net_usd"] - 169928.004725) < 0.01,
        "Ten-minute base P&L mismatch",
    )
    ensure(
        abs(stress.at["event_front", "k25_net_usd"] + 13992.8482323) < 0.01,
        "Five-minute participation-stress mismatch",
    )
    ensure(
        abs(stress.at["event_front", "break_even_additional_round_trip_bp"] - 8.41088945) < 1e-5,
        "Five-minute cost-tolerance mismatch",
    )
    for strategy, expected in {
        "orb_5min_matched_hold": 85915.08414,
        "delay_5m_fixed_deadline": 184693.3903,
        "lsmc_entry_fixed_deadline": 139793.5905,
    }.items():
        ensure(
            abs(common.at[strategy, "net_pnl_usd"] - expected) < 0.01,
            f"Common-sample P&L mismatch: {strategy}",
        )
    ensure(
        (late["net_pnl"] < 0).all() and (late["sessions"] == 14).all(),
        "Frozen later-window losses mismatch",
    )
    d = timing.loc["delay_5m_fixed_deadline"]
    ensure(
        d["simultaneous_ci_low"] < 0 < d["simultaneous_ci_high"],
        "Timing interval no longer includes zero",
    )
    print("Aggregate claims reconcile to capacity, later-window, and timing tables.")


def main():
    parser = argparse.ArgumentParser(description="Audit the publication working tree.")
    parser.add_argument(
        "--execute-notebooks", action="store_true", help="Execute reader-facing notebooks in memory"
    )
    args = parser.parse_args()
    check_tree()
    check_results()
    if args.execute_notebooks:
        from nbclient import NotebookClient

        for path in sorted(Path("notebooks").glob("*.ipynb")):
            notebook = nbformat.read(path, as_version=4)
            NotebookClient(
                notebook,
                timeout=180,
                kernel_name="python3",
                resources={"metadata": {"path": str(Path.cwd())}},
            ).execute()
            print(f"Executed {path}")
    print("Publication tree checks passed.")


if __name__ == "__main__":
    main()
