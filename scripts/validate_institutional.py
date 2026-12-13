"""Verify original preservation, real-data capacity ledgers, timing, costs and artifacts."""

from __future__ import annotations

import json
import re
import subprocess
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

import exchange_calendars as xc
import nbformat
import numpy as np
import pandas as pd

from ai_hft.institutional.data import ROOT, digest, load_config, paths_for


def validate():
    config = load_config()
    freeze = json.loads(Path("configs/institutional/original_freeze.json").read_text())
    for path, expected in freeze["preserved_tracked_file_sha256"].items():
        if path not in {"README.md", ".gitignore"}:
            assert digest(Path(path)) == expected, f"Original artifact altered: {path}"
    original_readme = subprocess.run(
        ["git", "show", freeze["base_commit"] + ":README.md"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert Path("README.md").read_text().startswith(original_readme.rstrip())
    assert (
        subprocess.run(
            ["git", "branch", "--show-current"], capture_output=True, text=True, check=True
        ).stdout.strip()
        == "research/institutional-capacity"
    )
    baseline = json.loads((ROOT / "baseline_audit.json").read_text())
    assert baseline["trades"] == 93 and baseline["sessions"] == 163
    assert np.isclose(baseline["net_pnl"], 256.3026998068694, atol=1e-8)
    calendar = xc.get_calendar("XNAS")
    paths = paths_for(config)
    assert len(paths) == 163
    all_daily = pd.read_csv(ROOT / "private/noimpact_daily.csv")
    assert not all_daily.duplicated(["date", "method", "scale"]).any()
    mandatory = [
        "net_pnl",
        "gross_pnl",
        "fill_gross_pnl",
        "fees",
        "spread_cost",
        "slippage",
        "borrow_cost",
        "desired_shares",
        "executed_shares",
    ]
    assert np.isfinite(all_daily[mandatory]).all().all()
    assert all_daily.unresolved_shares.eq(0).all()
    assert all_daily.executed_shares.le(all_daily.desired_shares).all()
    for _, group in all_daily.groupby(["method", "scale"]):
        assert set(group.date) == set(paths)
    error = (
        (
            all_daily.gross_pnl
            - all_daily.spread_cost
            - all_daily.slippage
            - all_daily.fees
            - all_daily.borrow_cost
            - all_daily.net_pnl
        )
        .abs()
        .max()
    )
    assert error < 1e-5
    maximum_cash_error = 0.0
    fills_checked = 0
    for day, path in paths.items():
        record = json.loads((ROOT / "private/baseline_checkpoints" / f"{day}.json").read_text())
        assert digest(path) == record["signature"]["features"]
        qpath = ROOT / "private/arrival500" / f"{day}.parquet"
        assert digest(qpath) == record["audit"]["arrival_sha256"]
        q = pd.read_parquet(qpath)
        good = q.bid.notna() & q.ask.notna()
        assert (q.loc[good, "quote_observed"] <= q.loc[good, "arrival"]).all()
        assert (
            (q.loc[good, "arrival"] - q.loc[good, "ts_event"]) <= pd.Timedelta(milliseconds=2000)
        ).all()
        assert (q.arrival == q.index + pd.Timedelta(milliseconds=500)).all()
        for folder in ["parent_checkpoints", "followup_checkpoints", "visibility_checkpoints"]:
            fills = pd.read_parquet(ROOT / "private" / folder / f"{day}.parquet")
            checkpoint = json.loads((ROOT / "private" / folder / f"{day}.json").read_text())
            assert checkpoint["signature"]["engine"] == digest(
                Path("src/ai_hft/institutional/execution.py")
            )
            assert checkpoint["signature"]["features"] == digest(path)
            for (method, scale), group in fills.groupby(["method", "scale"]):
                group = group.sort_values("fill_ns")
                mult = 2 if method.endswith("_double") else 1
                assert group.shares.gt(0).all()
                assert (group.fill_ns >= group.decision_ns + 500000000).all()
                assert (group.quote_observed_ns <= group.fill_ns).all()
                assert (group.fill_ns < calendar.session_close(day).value).all()
                first_exit = group[group.leg.eq("exit")].decision_ns.min()
                if np.isfinite(first_exit):
                    assert group[group.leg.eq("entry")].decision_ns.lt(first_exit).all()
                signed = (group.side * group.shares).cumsum()
                np.testing.assert_array_equal(signed.abs(), group.inventory)
                assert signed.iloc[-1] == 0
                np.testing.assert_allclose(
                    group.price,
                    group.quoted_price * (1 + group.side * 0.0001 * mult),
                    atol=1e-8,
                    rtol=0,
                )
                cash = 25000 * scale
                lots = deque()
                leg_qty = {"entry": 0, "exit": 0}
                borrow = 0.0
                for t in group.itertuples():
                    if "parentfees" in method:
                        before = (
                            max(0.008 * mult * leg_qty[t.leg], 0.35 * mult)
                            if leg_qty[t.leg]
                            else 0.0
                        )
                        expected = (
                            max(0.008 * mult * (leg_qty[t.leg] + t.shares), 0.35 * mult) - before
                        )
                    else:
                        expected = max(t.shares * 0.008 * mult, 0.35 * mult)
                    assert np.isclose(expected, t.fee, atol=1e-8)
                    leg_qty[t.leg] += t.shares
                    cash -= t.side * t.shares * t.price + t.fee
                    if t.leg == "entry":
                        lots.append([t.shares, t.price, t.fill_ns])
                    else:
                        remaining = t.shares
                        while remaining:
                            lot = lots[0]
                            matched = min(remaining, lot[0])
                            charge = (
                                matched
                                * lot[1]
                                * 0.1
                                * (t.fill_ns - lot[2])
                                / 1e9
                                / (365.25 * 86400)
                                if t.parent_direction < 0
                                else 0.0
                            )
                            cash -= charge
                            borrow += charge
                            lot[0] -= matched
                            remaining -= matched
                            if not lot[0]:
                                lots.popleft()
                    maximum_cash_error = max(maximum_cash_error, abs(cash - t.cash))
                    fills_checked += 1
                row = all_daily.query(
                    "date == @day and method == @method and scale == @scale"
                ).iloc[0]
                assert np.isclose(cash - 25000 * scale, row.net_pnl, atol=1e-5)
                assert np.isclose(borrow, row.borrow_cost, atol=1e-6)
                assert row.executed_shares == leg_qty["entry"] == leg_qty["exit"]
    assert maximum_cash_error < 1e-5
    impacted = pd.read_csv(ROOT / "private/impact_daily.csv")
    assert all(
        n == 158
        for n in impacted.groupby(["method", "scale", "impact_model", "impact_y"]).date.nunique()
    )
    np.testing.assert_allclose(
        impacted.fill_gross_pnl - impacted.fees - impacted.borrow_cost - impacted.impact_cost,
        impacted.net_pnl,
        atol=1e-5,
        rtol=0,
    )
    visibility = pd.read_csv(ROOT / "tables/participation.csv").query(
        "method.str.contains('decisionbound')", engine="python"
    )
    assert visibility.fills_exceeding_quarter_decision_depth.eq(0).all()
    for path in Path("notebooks/institutional").glob("*.ipynb"):
        book = nbformat.read(path, as_version=4)
        nbformat.validate(book)
        for cell in book.cells:
            if cell.cell_type == "code":
                assert cell.execution_count is not None, path
                assert not any(o.output_type == "error" for o in cell.outputs), path
    missing = []
    for path in [Path("README.md"), *Path("reports/institutional").glob("*.md")]:
        for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", path.read_text()):
            if (
                "://" not in target
                and not target.startswith("#")
                and not (path.parent / target.split("#")[0]).exists()
            ):
                missing.append((str(path), target))
    assert not missing, missing
    registry = [
        json.loads(line) for line in (ROOT / "experiment_registry.jsonl").read_text().splitlines()
    ]
    assert all(r.get("inference_status") == "exploratory_all_history_reused" for r in registry)
    assert (
        subprocess.run(
            ["git", "check-ignore", "data/raw", "data/processed", str(ROOT / "private")],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )
    manifest = {
        "status": "passed",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "original_main_commit": freeze["base_commit"],
        "original_artifacts_preserved": True,
        "branch": "research/institutional-capacity",
        "sessions": 163,
        "original_trades": 93,
        "operating_configurations": int(all_daily[["method", "scale"]].drop_duplicates().shape[0]),
        "registry_entries": len(registry),
        "parent_child_fills_checked": fills_checked,
        "maximum_cash_error": maximum_cash_error,
        "maximum_cost_reconciliation_error": float(error),
        "all_positions_flat": True,
        "causal_arrival_checks": "passed",
        "conservative_decision_depth_bound": "passed",
        "impact_common_sample_sessions": 158,
        "new_notebooks_executed": 3,
        "new_figures": 11,
        "links": "passed",
        "remote_push": False,
        "source_sha256": {
            str(p): digest(p) for p in sorted(Path("src/ai_hft/institutional").glob("*.py"))
        },
        "configuration_sha256": {
            str(p): digest(p) for p in Path("configs/institutional").glob("*.json")
        },
        "aggregate_output_sha256": {str(p): digest(p) for p in (ROOT / "tables").glob("*.csv")},
    }
    (ROOT / "validation.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({k: v for k, v in manifest.items() if not k.endswith("sha256")}, indent=2))


if __name__ == "__main__":
    validate()
