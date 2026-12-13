"""Reproduce a planning calculation from published aggregates. No session inputs."""

import json
from hashlib import sha256
from math import sqrt
from pathlib import Path

import pandas as pd

from ai_hft.alpha_precision import assess

PLAN = Path("configs/alpha_precision.json")
FOLDER = Path("results/alpha/review")
OUTPUT = FOLDER / "precision.csv"
MANIFEST = FOLDER / "precision.json"


def digest(name):
    return sha256(Path(name).read_bytes()).hexdigest()


def calculation():
    plan = json.loads(PLAN.read_text())
    spec = json.loads(Path(plan["forecast"]).read_text())
    base, prices = plan["inputs"]
    known = {
        **json.loads(Path("results/alpha/validation.json").read_text())["artifacts"],
        **json.loads((FOLDER / "validation.json").read_text())["artifacts"],
        **json.loads((FOLDER / "prefix_audit.json").read_text())["source_sha256"],
    }
    for key in [base, prices, plan["forecast"]]:
        if digest(key) != known[key]:
            raise ValueError(f"Different historical input {key}")
    sample = pd.read_csv(base).set_index("policy").loc["event_front"]
    error = pd.read_csv(prices).set_index("actual_cost_case").loc["y05"]
    n = spec["prospective_sessions"]
    counts = {
        "minimum": spec["minimum_paired_scores"],
        "historical_rate_rounded": round(n * sample.accepted / sample.sessions),
        "maximum": n,
    }
    if (
        error.scores != 55
        or sample.sessions != 163
        or sample.accepted != 120
        or min(counts.values()) < 2 * spec["minimum_half_scores"]
    ):
        raise ValueError("Wrong design anchors")
    rows = []
    for cohort in plan["paired_counts"]:
        for scenario in plan["scenarios"]:
            for kappa in plan["kappa"]:
                row = assess(
                    counts[cohort],
                    abs(spec["beta_bp_per_sd"]),
                    sqrt(error.forecast_mse * scenario["noise_variance_multiple"]),
                    kappa,
                    scenario["first_half_information"],
                    plan["one_sided_size"],
                    plan["reference_power"],
                )
                rows.append({"design": cohort, "scenario": scenario["name"], **row})
    data = (
        pd.DataFrame(rows).to_csv(index=False, float_format="%.10g", lineterminator="\n").encode()
    )
    inputs = [
        str(PLAN),
        plan["protocol"],
        plan["forecast"],
        base,
        prices,
        "src/ai_hft/alpha_precision.py",
        "scripts/assess_alpha_precision.py",
    ]
    record = {
        "id": plan["id"],
        "plan": str(PLAN),
        "hypothesis": plan["question"],
        "method": plan["calculation"],
        "classification": plan["scope"],
        "decision": plan["decision"],
        "limitation": plan["limitation"],
        "retrospective_error_count": int(error.scores),
        "prospective_records_accessed": 0,
        "executed_orders": 0,
        "seed": None,
        "source_sha256": {str(key): digest(key) for key in inputs},
        "artifacts": {str(OUTPUT): sha256(data).hexdigest()},
        "rows": len(rows),
    }
    return {OUTPUT: data, MANIFEST: (json.dumps(record, indent=2, allow_nan=False) + "\n").encode()}


if __name__ == "__main__":
    files = calculation()
    for path, data in files.items():
        if path.exists() and path.read_bytes() != data:
            raise ValueError(f"Changed precision input or output. Compare separately at {path}")
    for path, data in files.items():
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
    print("Analytical scenarios verified from public inputs only.")
