"""Generate only aggregate release artifacts. All daily panels stay in the private tree."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.alpha import audit, inference, mechanisms, performance, timing, transport
from ai_hft.alpha.evaluation import ADAPTIVE, EST, MODELS
from ai_hft.alpha.execution import BASE, STRESS
from ai_hft.alpha.features import CFG, OUT, PRIVATE
from ai_hft.alpha.sample import TICKET, load_study, private_exports
from ai_hft.alpha.supplement import SPEC
from ai_hft.liquidity.tape import file_signature

TABLES = OUT / "tables"
FIGURES = OUT / "figures"


def write_changed(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == content:
        return
    temp = path.with_suffix(".pending")
    temp.write_bytes(content)
    temp.replace(path)


def serialize(obj):
    return (json.dumps(obj, indent=2, allow_nan=False, default=lambda v: v.item()) + "\n").encode()


def grouped_path(study):
    """Report five-session checkpoints rather than placing daily ledgers under version control."""
    rows = []
    days = study.periods()["late"]
    names = [
        "orb",
        "ten_minute",
        "ridge_gross",
        "ridge_net",
        "tree_net",
        "queue_against",
        "less_pressure",
    ]
    for field in ("net", "y05", "k25"):
        daily = performance.panel_days(study, days, field, names)
        cumulative = daily.cumsum()
        dd = cumulative - cumulative.cummax().clip(lower=0)
        for i in range(0, len(days), 5):
            j = min(i + 5, len(days))
            for n in names:
                rows.append(
                    {
                        "strategy": n,
                        "scenario": field,
                        "through_session": j,
                        "month_end_block": days[j - 1][:7],
                        "sessions": j - i,
                        "cumulative": cumulative[n].iloc[j - 1],
                        "drawdown": dd[n].iloc[j - 1],
                        "worst_daily_drawdown_to_date": dd[n].iloc[:j].min(),
                    }
                )
    return pd.DataFrame(rows)


def aggregate(study):
    out = {}
    perf = performance.overall(study)
    out["benchmarks"] = audit.check_summaries(study, perf)
    out["performance"] = perf
    out["execution_sensitivity"] = performance.sensitivity(study, perf)
    out["months"], out["directions"] = performance.months_and_sides(study)
    out["shortfall"] = performance.accounting(study)
    out["allocation"] = performance.allocations(study)
    out["archive_policies"], out["archive_contrasts"] = transport.compare(study)
    out["portfolio"] = performance.portfolio(study)
    out["regimes"] = performance.allocation_regimes(study)
    out["equity_blocks"] = grouped_path(study)
    out["paired"], out["promotion"] = inference.comparisons(study, perf)
    out["paired_bp"] = inference.bp_vs_reference(study)
    out["matched_selection"] = inference.stratified_reference(study)
    out["prediction_errors"], out["calibration"] = inference.forecasts(study)
    out["model_fits"] = study.model_audit
    out["concentration"] = inference.concentration(study)
    out["signing"] = mechanisms.signing_table(study)
    out["markouts"] = mechanisms.curves(study)
    out["queue_controls"] = mechanisms.queue_controls(study)
    out["feature_screen"] = mechanisms.feature_relations(study)
    out["conditional_regression"] = mechanisms.controls(study)
    out["conditional_paths"] = mechanisms.distribution(study)
    data, x = timing.paired_windows(study)
    out["queue_falsifications"] = timing.timing_screen(study, data, x)
    out["queue_stability"] = timing.influence(x)
    out["queue_attribution"] = timing.attribution(study, x)
    out["queue_forecasts"], out["forecast_family"] = timing.continuous_forecasts(study, x)
    return out


def release_tables(frames):
    """Keep thin cross-tab detail available locally, with no single-order reports in Git."""
    work = {}
    for name, g in frames.items():
        if g.empty or np.isinf(g.select_dtypes("number").to_numpy(dtype=float)).any():
            raise ValueError(f"Invalid or empty aggregate {name}")
        if {"date", "decision_ns", "trigger_ns", "signal_ns", "price", "mid"}.intersection(g):
            raise ValueError(f"Session data in {name}")
        public = g.copy()
        if name in {
            "months",
            "performance",
            "directions",
            "regimes",
            "conditional_paths",
            "shortfall",
            "portfolio",
        }:
            thin = public.trades.between(1, 2)
            if thin.any():
                path = PRIVATE / "derived" / (name + ".csv")
                write_changed(path, g.to_csv(index=False).encode())
                preserve = {
                    "trades",
                    "signals",
                    "y05_n",
                    "impact_sessions",
                    "sessions",
                    "direction",
                    "side",
                }
                hidden = [col for col in public.select_dtypes("number") if col not in preserve]
                public[hidden] = public[hidden].astype(float)
                public.loc[thin, hidden] = np.nan
            public["thin"] = thin
        if name == "promotion":
            for period in ("aug_sep", "oct_nov"):
                g = frames["performance"]
                limited = g.loc[g.period.eq(period) & g.trades.between(1, 2), "strategy"]
                public.loc[public.strategy.isin(limited), [period + "_y05", period + "_k25"]] = (
                    np.nan
                )
        work[name] = public
        csv = public.to_csv(index=False, float_format="%.12g", lineterminator="\n")
        write_changed(TABLES / (name + ".csv"), csv.encode())
    return work


def sources():
    return {
        str(p): file_signature(p)
        for p in sorted(
            [
                *Path("src/ai_hft/alpha").glob("*.py"),
                *Path("configs/alpha").glob("*.json"),
                Path("scripts/run_alpha_discovery.py"),
                Path("src/ai_hft/liquidity/router.py"),
                Path("src/ai_hft/liquidity/tape.py"),
                Path("src/ai_hft/liquidity/analysis.py"),
                Path("src/ai_hft/strategy/opening_range.py"),
                Path("src/ai_hft/institutional/execution.py"),
                Path("src/ai_hft/institutional/data.py"),
                Path("configs/institutional/research.json"),
                Path("requirements-final.txt"),
            ]
        )
    }


def records(frames, digest):
    motivation = {
        **CFG["hypotheses"],
        **SPEC["rules"],
        "risk_budget": EST["allocation"],
        "no_flow": "Ablate OFI, additions, trade pressure and displacement in the net ridge.",
        "cash": "No orders and zero interest on unused capital.",
        "ten_minute": "Archived longer schedule for the identical accepted opportunities.",
        "small_ioc": "Archived small full-order IOC, with no added impact overlay.",
    }
    decision = frames["promotion"].set_index("strategy").reason.to_dict()
    common = {
        "data": "XNAS.ITCH NVDA, CRWV for features only",
        "design": CFG["anchor"],
        "fingerprint": digest,
        "seed": CFG["boot_seed"],
        "historical_only": True,
        "calendar": [CFG["start"], CFG["end"]],
    }
    registry = []
    for i, row in enumerate(frames["benchmarks"].to_dict("records")):
        registry.append(
            {
                **common,
                "id": f"reference-{i + 1}",
                "type": "frozen benchmark",
                "policy": row["policy"],
                "result": row,
                "decision": "reconciled with archived ledgers, never retuned",
            }
        )
    controls = frames["performance"].query(
        "strategy in ['ten_minute','cash'] and period in ['full','late']"
    )
    for row in [*frames["execution_sensitivity"].to_dict("records"), *controls.to_dict("records")]:
        name = row["strategy"]
        size = row.get("request", 0 if name == "cash" else TICKET)
        contract = row.get("contract", "base")
        key = f"{name}/{row['period']}/{contract}/{size}"
        policy = BASE.record()
        policy.update({"target": size, "name": contract})
        if contract in STRESS:
            policy.update(STRESS[contract][1])
        if contract == "half_depth":
            policy.update(displayed_fraction_multiplier=0.5)
        if name == "ten_minute":
            policy.update(duration=600)
        if name == "risk_budget":
            policy.update(conditional_lower_ticket=1_000_000)
        methods = {"fit": "none", "signal": name}
        if name in MODELS:
            keys = [
                v
                for v in EST["features"]
                if name != "no_flow" or v not in {"ofi", "pressure", "refill", "microprice"}
            ]
            methods.update(
                fit="monthly expanding, one-session embargo",
                first_training=CFG["start"],
                predictors=[] if name == "cost_mean" else keys,
                target="signed 30m bp" if name == "ridge_gross" else "net Y0.5 bp",
                risk_gate=CFG["gate_risk_penalty"],
                ridge=CFG["ridge_alpha"],
                depth=CFG["tree_depth"],
                min_leaf=CFG["tree_leaf"],
            )
        family = (
            "adaptive"
            if name in ADAPTIVE
            else "allocation"
            if name == "risk_budget"
            else ("benchmark" if name in {"orb", "ten_minute", "cash"} else "initial")
        )
        registry.append(
            {
                **common,
                "id": key,
                "type": family,
                "hypothesis": motivation[name],
                "evaluation_start": EST["evaluation_start"]
                if row["period"] == "late"
                else CFG["start"],
                "evaluation_end": CFG["end"],
                "parameters": methods,
                "policy": policy if name != "cash" else {},
                "costs": "child fee max(0.35,0.008q), 1bp/side, spread, 10% annual short borrow. Y and K are alternatives.",
                "decision": decision.get(name, "comparison only"),
                "limitations": "Same selected history. Alternative contracts keep ticket selection fixed. NA denotes unsupported.",
                "result": row,
            }
        )
    for item in frames["archive_contrasts"].to_dict("records"):
        registry.append(
            {
                **common,
                "id": "/".join(["execution", item["strategy"], item["base"], item["alternative"]]),
                "type": "archived fixed-mask comparison",
                "hypothesis": transport.PLAN["motivation"],
                "evaluation_start": EST["evaluation_start"],
                "evaluation_end": CFG["end"],
                "parameters": "configs/alpha/router_controls.json",
                "table": "tables/archive_policies.csv",
                "decision": "diagnostic only",
                "result": item,
            }
        )
    for name in (
        "feature_screen",
        "forecast_family",
        "queue_falsifications",
        "paired_bp",
        "matched_selection",
        "portfolio",
        "conditional_regression",
    ):
        registry.append(
            {
                **common,
                "id": "diagnostic/" + name,
                "type": "mechanism diagnostic",
                "table": f"tables/{name}.csv",
                "rows": len(frames[name]),
                "decision": "descriptive or retrospective only. No additional order rule.",
            }
        )
    if len({r["id"] for r in registry}) != len(registry):
        raise ValueError("Registry identifiers must be unique")
    return registry


def scrub(value):
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    return None if isinstance(value, float) and not np.isfinite(value) else value


def publish():
    from ai_hft.alpha.charts import from_public_tables

    s = load_study()
    report = audit.audit_sample(s)
    private_exports(s)
    print(
        f"Reconciled {len(s.tape)} contract rows including archived ten-minute reference",
        flush=True,
    )
    frames = release_tables(aggregate(s))
    source = sources()
    digest = hashlib.sha256(serialize(source)).hexdigest()
    registry = records(frames, digest)
    data = "".join(
        json.dumps(scrub(row), allow_nan=False, separators=(",", ":")) + "\n" for row in registry
    )
    write_changed(OUT / "experiment_registry.jsonl", data.encode())
    figs = from_public_tables()
    write_changed(OUT / "figure_manifest.json", serialize(figs))
    files = [
        OUT / "experiment_registry.jsonl",
        OUT / "figure_manifest.json",
        *[TABLES / (name + ".csv") for name in frames],
        *map(Path, figs),
    ]
    report.update(
        {
            "source_sha256": source,
            "research_fingerprint": digest,
            "artifacts": {str(p): file_signature(p) for p in files},
            "registry_entries": len(registry),
            "tables": len(frames),
            "figures": len(figs),
            "promotion_count": int(frames["promotion"].promoted.sum()),
        }
    )
    write_changed(OUT / "validation.json", serialize(report))
    print(
        f"Saved {len(frames)} tables, {len(figs)} figures and {len(registry)} records", flush=True
    )
