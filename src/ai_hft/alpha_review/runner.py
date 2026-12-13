"""Audit prior-only feature choice using the immutable replay panel and archived scores."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ai_hft.alpha.evaluation import EST, conditional_cash
from ai_hft.alpha.features import CFG, OUT, PRIVATE
from ai_hft.alpha.publication import TABLES, serialize, write_changed
from ai_hft.alpha.sample import panel, validate_inputs
from ai_hft.alpha.timing import paired_windows
from ai_hft.alpha_review import choices, refits
from ai_hft.liquidity.tape import file_signature

FOLDER = OUT / "review"
NAMES = ("screen_choices", "joint_errors", "month_influence", "weight_sensitivity", "repricing")


def reference():
    manifest = OUT / "validation.json"
    ref = json.loads(manifest.read_text())
    if (ref["sessions"], ref["breakouts"], ref["prediction_opportunities"]) != (163, 120, 55):
        raise ValueError("Different historical research sample")
    for group in ["artifacts", "source_sha256"]:
        for path, signature in ref[group].items():
            if file_signature(path) != signature:
                raise ValueError(f"Unexpected historical change in {path}")
    return ref


def research_inputs():
    calendar = validate_inputs()
    features = panel("features_v2", calendar)
    signs = panel("signing", calendar)
    keys = ["date", "symbol", "kind"]
    raw = features.merge(signs, on=keys, validate="1:1")
    morning = raw.query("symbol=='NVDA' and kind=='orb'").copy()
    known = panel("execution", calendar).query(
        "family=='orb' and contract=='base' and size==2000000"
    )
    known = conditional_cash(known)
    cash = ["date", "signal_ns", "side", "net_target", "entry", *choices.PLAN["repricing"]]
    orb = morning.merge(known[cash], on=["date", "side"], validate="1:1")
    if len(orb) != 120 or not orb.decision_ns.eq(orb.signal_ns).all():
        raise ValueError("Unmatched reference contract")
    timing, frame = paired_windows(
        SimpleNamespace(orb=orb, features=features, grid=panel("clock", calendar))
    )
    source = timing[(timing.source == "orb") & (timing.symbol == "NVDA")]
    if len(source) != 120 or not source.pre_n.eq(240).all():
        raise ValueError("Missing original queue observation")
    for window, key in choices.SUBSTITUTE.items():
        np.testing.assert_allclose(frame[window], frame[key], atol=1e-12)
    support = frame.dropna(subset=choices.LABELS).sort_values("date").reset_index(drop=True)
    if len(support) != 117 or (support.event_max_ns > support.decision_ns).any():
        raise ValueError("Ineligible training observations")
    prior = pd.read_parquet(PRIVATE / "derived/predictions.parquet")
    if len(prior) != 55:
        raise ValueError("Restore the original chronological prediction panel")
    return support, calendar, prior


def compute(data, calendar, prior):
    forecast, decisions = choices.monthly(data, calendar)
    late = [d for d in calendar if d >= EST["evaluation_start"]]
    original = pd.read_csv(TABLES / "forecast_family.csv")
    joint = choices.simultaneous(forecast, prior, late, original)
    influence = refits.month_influence(data, calendar, forecast)
    weight = refits.stress(data, calendar)
    pricing = refits.repricing(data, forecast)
    results = dict(zip(NAMES, [decisions, joint, influence, weight, pricing], strict=True))
    for name, frame in results.items():
        if frame.isna().any().any() or not np.isfinite(frame.select_dtypes("number")).all().all():
            raise ValueError(f"Nonfinite result in {name}")
        if set(frame).intersection({"date", "mid", "price", "actual", "signal_ns", "decision_ns"}):
            raise ValueError("Daily or price-level output is private")
    return results


def sources():
    files = [
        *sorted(Path("src/ai_hft/alpha_review").glob("*.py")),
        choices.SPEC,
        OUT / "validation.json",
        Path("scripts/review_alpha_uncertainty.py"),
    ]
    return {str(p): file_signature(p) for p in files}


def run():
    base = reference()
    data, calendar, prior = research_inputs()
    result = compute(data, calendar, prior)
    code = sources()
    digest = hashlib.sha256(serialize(code)).hexdigest()
    audit = []
    for name, df in result.items():
        path = FOLDER / f"{name}.csv"
        content = df.to_csv(index=False, float_format="%.12g", lineterminator="\n").encode()
        write_changed(path, content)
        audit.append(
            {
                "id": "alpha_review/" + name,
                "config": str(choices.SPEC),
                "source": digest,
                "hypothesis": choices.PLAN[
                    {
                        "joint_errors": "family",
                        "screen_choices": "selection",
                        "month_influence": "influence",
                        "weight_sensitivity": "refit_stress",
                        "repricing": "repricing_design",
                    }[name]
                ],
                "period": [calendar[0], calendar[-1]],
                "first_scoring_month": EST["evaluation_start"][:7],
                "retrospective": True,
                "executed_orders": 0,
                "seed": CFG["boot_seed"],
                "result": str(path),
                "rows": len(df),
                "decision": choices.PLAN["decision"],
                "limitations": "Historical feature search and market impact assumptions remain unresolved.",
            }
        )
    log = FOLDER / "registry.jsonl"
    write_changed(log, "".join(json.dumps(v, allow_nan=False) + "\n" for v in audit).encode())
    files = [FOLDER / f"{name}.csv" for name in result] + [log]
    evidence = {
        "source_sha256": code,
        "historical_fingerprint": base["research_fingerprint"],
        "study_start": calendar[0],
        "study_end": calendar[-1],
        "support": len(data),
        "scores": len(prior),
        "replicated_original_comparisons": 16,
        "expanded_comparisons": 82,
        "trading_decisions_added": 0,
        "artifacts": {str(p): file_signature(p) for p in files},
    }
    write_changed(FOLDER / "validation.json", serialize(evidence))
    print("Original 16 comparisons reconciled. Evaluated 82 fixed forecast comparisons.")
    print(
        result["joint_errors"]
        .query("test in ['queue_early','screen_then_fit'] and block==5")
        .to_string(index=False)
    )
    print(result["weight_sensitivity"].to_string(index=False))
