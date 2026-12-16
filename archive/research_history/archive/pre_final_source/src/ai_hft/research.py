"""Run chronological research, explicitly freeze a recipe, and evaluate untouched sessions."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
from dataclasses import asdict, replace
from datetime import date
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution, quote_grid
from ai_hft.backtest.metrics import block_interval, selection_adjusted_probability, summary
from ai_hft.data.pipeline import session_hours
from ai_hft.models.baseline import CalibratedRule
from ai_hft.models.linear import COLUMNS, NVDA, RidgeForecast
from ai_hft.reporting.predictions import diagnostic_rows, summarize_predictions
from ai_hft.strategy.risk import Risk
from ai_hft.strategy.signals import CANDIDATES, SignalRules
from ai_hft.strategy.trading_strategy import Recipe, fit_forecast, predict

LOG = logging.getLogger(__name__)
DEV = ("2026-04-01", "2026-07-31")
VALID = ("2026-08-01", "2026-09-30")
FINAL_START = "2026-10-01"
HOLDINGS = (30, 60, 120, 300)
LATENCIES = (0, 100, 500, 1000)
RISK = Risk()
EXECUTION = Execution()


def provenance() -> dict:
    """Identify exact executable code and software used in this research."""
    source_root = Path(__file__).resolve().parent
    sources = sorted(source_root.rglob("*.py"))
    digest = hashlib.sha256()
    for path in sources:
        digest.update(str(path.relative_to(source_root)).encode())
        digest.update(path.read_bytes())
    git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return {
        "source_sha256": digest.hexdigest(),
        "git_commit": git.stdout.strip() if git.returncode == 0 else None,
        "dependencies": {
            name: version(name)
            for name in (
                "numpy",
                "pandas",
                "scikit-learn",
                "pyarrow",
                "databento",
                "exchange-calendars",
            )
        },
    }


def partitions(root: Path, start: str, end: str) -> dict[str, Path]:
    """Select complete daily feature partitions and verify expected session coverage."""
    expected = session_hours(start, end)
    found = {}
    for path in sorted(root.glob("**/features/*.parquet")):
        if path.stem not in expected or any(
            part.startswith(".") for part in path.relative_to(root).parts
        ):
            continue
        if path.stem in found:
            raise ValueError(
                f"Multiple prepared partitions for {path.stem}; isolate the data root."
            )
        found[path.stem] = path
    missing = sorted(set(expected) - set(found))
    if missing:
        raise ValueError(
            f"{len(missing)} sessions missing in {root}, beginning with {missing[:5]}."
        )
    if not found:
        raise ValueError(f"No market sessions in {root} between {start} and {end}.")
    return dict(sorted(found.items()))


def data_provenance(paths: dict[str, Path]) -> dict:
    """Record session lists and per-preparation manifest fingerprints."""
    manifests = sorted({path.parents[1] / "manifest.json" for path in paths.values()})
    return {
        "sessions": list(paths),
        "feature_sha256": {
            day: hashlib.sha256(path.read_bytes()).hexdigest() for day, path in paths.items()
        },
        "manifests": {
            str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in manifests
        },
    }


def scenarios(
    execution: Execution = EXECUTION, risk: Risk = RISK
) -> dict[str, tuple[Execution, Risk]]:
    """Prespecified execution sensitivities and size stress."""
    settings = {f"latency_{ms}": (replace(execution, latency_ms=ms), risk) for ms in LATENCIES}
    primary = settings["latency_100"][0]
    settings["double_cost"] = (
        replace(
            primary,
            fee_per_share=2 * execution.fee_per_share,
            slippage_bps=2 * execution.slippage_bps,
        ),
        risk,
    )
    settings["small_size"] = (primary, replace(risk, max_shares=10))
    settings["large_size"] = (primary, replace(risk, max_shares=150, risk_per_trade=20))
    settings["long_only"] = (replace(primary, short_allowed=False), risk)
    return settings


def label(recipe: Recipe) -> str:
    context = "nvda" if recipe.use_nvda or recipe.candidate == "lead_lag" else "local"
    return f"{recipe.candidate}_{recipe.horizon}_{recipe.model}_{context}"


def training_frames(training: dict[str, Path]) -> list[pd.DataFrame]:
    """Load the bounded numeric training feature subset."""
    columns = set(COLUMNS + NVDA) | {
        "crwv_mid",
        "crwv_ret_5s",
        "crwv_rv_60s",
        "crwv_bid_size",
        "crwv_ask_size",
        "crwv_imbalance",
        "crwv_ofi_5s",
        "crwv_ofi",
        "nvda_return_shock_5s",
        "nvda_ret_5s",
        "crwv_return_shock_5s",
    }
    return [pd.read_parquet(path, columns=sorted(columns)) for path in training.values()]


def execute_window(
    training: dict[str, Path],
    testing: dict[str, Path],
    recipes: list[Recipe],
    settings: dict[str, tuple[Execution, Risk]],
    frozen_models: dict[Recipe, CalibratedRule | RidgeForecast] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict]]:
    """Train only on earlier sessions and share each event read across scenarios."""
    if not training or not testing or max(training) >= min(testing):
        raise ValueError("Every training session must precede every evaluated session.")
    if frozen_models is None:
        frames = training_frames(training)
        models = {recipe: fit_forecast(frames, recipe) for recipe in recipes}
        del frames
    else:
        if set(frozen_models) != set(recipes):
            raise ValueError("Frozen model and evaluation recipe must match.")
        models = frozen_models
    parameters = [
        {"recipe": label(recipe), "train_end": max(training), **asdict(fitted)}
        for recipe, fitted in models.items()
    ]
    LOG.info("event=trained end=%s candidates=%d", max(training), len(models))
    trades, daily, forecasts = [], [], []
    for day, path in testing.items():
        frame = pd.read_parquet(path)
        events = pd.read_parquet(
            path.parents[1] / "events" / day / "CRWV.parquet",
            columns=[
                "ts_event",
                "ts_recv",
                "action",
                "quote_valid",
                "bid",
                "ask",
                "bid_size",
                "ask_size",
            ],
        )
        close = frame.index[-1] + pd.Timedelta(seconds=1)
        timing = {(e.latency_ms, e.max_wait_ms, e.max_age_ms): e for e, _ in settings.values()}
        grids = {key: quote_grid(events, frame.index, close, e) for key, e in timing.items()}
        del events
        for recipe, fitted in models.items():
            edge, target = predict(frame, recipe, fitted)
            prediction_rows = diagnostic_rows(edge, target)
            forecasts.append(prediction_rows.assign(date=day, recipe=label(recipe)))
            for scenario, (execution, risk) in settings.items():
                fills, session = simulate(
                    frame,
                    grids[(execution.latency_ms, execution.max_wait_ms, execution.max_age_ms)],
                    edge,
                    day,
                    recipe.horizon,
                    execution,
                    risk,
                )
                tags = {"recipe": label(recipe), "scenario": scenario}
                trades.extend({**tags, **trade} for trade in fills)
                daily.append({**tags, **session})
        LOG.info("event=session_evaluated date=%s recipes=%d", day, len(models))
    return (
        pd.DataFrame(daily),
        pd.DataFrame(trades),
        pd.concat(forecasts, ignore_index=True),
        parameters,
    )


def summarize(daily: pd.DataFrame, trades: pd.DataFrame, capital: float) -> pd.DataFrame:
    """Summarize each candidate, scenario and calendar-month validation block."""
    rows = []
    for (recipe, scenario), days in daily.groupby(["recipe", "scenario"]):
        subset = (
            trades.loc[trades["recipe"].eq(recipe) & trades["scenario"].eq(scenario)]
            if len(trades)
            else trades
        )
        periods = {"all": days}
        periods.update(dict(tuple(days.groupby(days["date"].str[:7]))))
        for period, sample in periods.items():
            sample = sample.sort_values("date")
            selected = subset.loc[subset["date"].isin(sample["date"])] if len(subset) else subset
            lower, upper = block_interval(sample["net_pnl"].to_numpy())
            rows.append(
                {
                    "recipe": recipe,
                    "scenario": scenario,
                    "period": period,
                    **summary(sample, selected, capital),
                    "mean_daily_ci_low": lower,
                    "mean_daily_ci_high": upper,
                }
            )
    return pd.DataFrame(rows)


def write_outputs(destination: Path, bundles: list[tuple], metadata: dict) -> pd.DataFrame:
    """Write audit tables, prediction diagnostics and exact run settings."""
    destination.mkdir(parents=True, exist_ok=False)
    daily, trades, forecasts = (
        pd.concat([bundle[index] for bundle in bundles], ignore_index=True) for index in range(3)
    )
    capital = metadata["settings"]["latency_100"][1]["capital"]
    metrics = summarize(daily, trades, capital)
    if metadata["mode"] in {"baseline", "compare"}:
        probabilities = selection_adjusted_probability(
            daily.loc[daily["scenario"].eq("latency_100")]
        )
        probabilities.to_csv(destination / "selection_adjusted.csv")
    for name, table in (("daily", daily), ("trades", trades), ("metrics", metrics)):
        table.to_csv(destination / f"{name}.csv", index=False)
    forecasts.to_parquet(destination / "forecasts.parquet", index=False)
    prediction_metrics = [
        {"recipe": recipe, **summarize_predictions(rows)}
        for recipe, rows in forecasts.groupby("recipe")
    ]
    prediction_table = pd.DataFrame(prediction_metrics)
    if prediction_table.empty:
        prediction_table = pd.DataFrame(
            {"recipe": sorted(daily["recipe"].unique()), "forecast_count": 0}
        )
    prediction_table.to_csv(destination / "prediction_metrics.csv", index=False)
    metadata["models"] = [item for bundle in bundles for item in bundle[3]]
    (destination / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return metrics


def development_pilot(
    root: Path, output: Path, execution: Execution, risk: Risk, rules: SignalRules
) -> None:
    """Train on the first five development sessions and simulate the next two."""
    initial = partitions(root, "2026-04-01", "2026-04-10")
    training = dict(list(initial.items())[:5])
    testing = dict(list(initial.items())[5:])
    recipes = [Recipe(candidate, 60, signal_rules=rules) for candidate in CANDIDATES]
    selected = {"latency_100": (replace(execution, latency_ms=100), risk)}
    bundle = execute_window(training, testing, recipes, selected)
    write_outputs(
        output,
        [bundle],
        {
            "mode": "development_pilot",
            "provenance": provenance(),
            "training": data_provenance(training),
            "evaluation": data_provenance(testing),
            "recipes": [asdict(recipe) for recipe in recipes],
            "settings": {key: [asdict(e), asdict(r)] for key, (e, r) in selected.items()},
        },
    )


def validation(
    root: Path, output: Path, mode: str, execution: Execution, risk: Risk, rules: SignalRules
) -> None:
    """Evaluate two walk-forward months with a fixed finite candidate library."""
    development = partitions(root, *DEV)
    validation_paths = partitions(root, *VALID)
    recipes = [
        Recipe(candidate, horizon, signal_rules=rules)
        for candidate in CANDIDATES
        for horizon in HOLDINGS
    ]
    if mode == "compare":
        recipes += [
            Recipe("order_flow", 60, "ridge", use_nvda, rules) for use_nvda in (False, True)
        ]
    elif mode != "baseline":
        raise ValueError(f"Unknown validation mode: {mode}")
    settings = scenarios(execution, risk)
    # Simulate the intended live conditions and two prespecified stress conditions for selection.
    selection_scenarios = {
        key: settings[key] for key in ("latency_100", "latency_500", "double_cost")
    }
    bundles = []
    for month in ("2026-08", "2026-09"):
        earlier = {day: path for day, path in validation_paths.items() if day[:7] < month}
        current = {day: path for day, path in validation_paths.items() if day.startswith(month)}
        bundles.append(
            execute_window({**development, **earlier}, current, recipes, selection_scenarios)
        )
    write_outputs(
        output,
        bundles,
        {
            "mode": mode,
            "provenance": provenance(),
            "recipes": [asdict(recipe) for recipe in recipes],
            "development": data_provenance(development),
            "validation": data_provenance(validation_paths),
            "settings": {
                key: [asdict(e), asdict(r)] for key, (e, r) in selection_scenarios.items()
            },
        },
    )


def freeze(validation_run: Path, output: Path, root: Path) -> None:
    """Freeze the highest-ranked candidate using only walk-forward evidence."""
    manifest = json.loads((validation_run / "run.json").read_text())
    if manifest["provenance"] != provenance():
        raise ValueError("Code or dependencies differ from those used for validation.")
    dev, val = partitions(root, *DEV), partitions(root, *VALID)
    training_inputs = {"development": data_provenance(dev), "validation": data_provenance(val)}
    if any(training_inputs[period] != manifest[period] for period in training_inputs):
        raise ValueError("Prepared training inputs differ from the validation record.")
    metrics = pd.read_csv(validation_run / "metrics.csv")
    eligibility = []
    for recipe, rows in metrics.groupby("recipe"):
        net = rows.pivot(index="scenario", columns="period", values="net_pnl")
        base = net.loc["latency_100"]
        stress = net.loc[["latency_500", "double_cost"], "all"]
        unresolved = rows["unresolved_sessions"].sum() > 0
        both_positive = bool((base[["2026-08", "2026-09"]] > 0).all())
        robust = bool((stress > 0).all())
        activity = int(
            rows.loc[rows["scenario"].eq("latency_100") & rows["period"].eq("all"), "trades"].iloc[
                0
            ]
        )
        score = min(base["2026-08"], base["2026-09"])
        eligible = both_positive and robust and activity >= 30 and not unresolved
        eligibility.append((recipe, eligible, not unresolved, activity > 0, score, base["all"]))
    ranked = sorted(
        eligibility,
        key=lambda row: tuple(
            -np.inf if isinstance(value, float) and np.isnan(value) else value for value in row[1:]
        ),
        reverse=True,
    )
    winner = ranked[0]
    recipe = next(
        item for item in manifest["recipes"] if label(Recipe.from_dict(item)) == winner[0]
    )
    recipe_object = Recipe.from_dict(recipe)
    model = fit_forecast(training_frames({**dev, **val}), recipe_object)
    payload = {
        "recipe": recipe,
        "model_parameters": asdict(model),
        "passed_validation_gate": winner[1],
        "selection_rule": "Gate: both months profitable, both stresses profitable and >=30 trades. "
        "Rank by worst monthly then total base-case P&L; unresolved sessions rank last "
        "and active candidates outrank inactive candidates within the same gate.",
        "validation_source": str(validation_run),
        "candidate_count": len(ranked),
        "validation_metrics_sha256": hashlib.sha256(
            (validation_run / "metrics.csv").read_bytes()
        ).hexdigest(),
        "training_inputs": training_inputs,
        "risk": manifest["settings"]["latency_100"][1],
        "execution": manifest["settings"]["latency_100"][0],
        "provenance": provenance(),
        "holdout": "2026-10-01 onward through explicit primary test end",
    }
    with output.open("x") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")


def final(root: Path, freeze_file: Path, end: str, output: Path, start: str = FINAL_START) -> None:
    """Apply the frozen recipe once, without recalibrating on evaluation data."""
    frozen = json.loads(freeze_file.read_text())
    if frozen["provenance"] != provenance():
        raise ValueError("Code or dependencies differ from the frozen environment.")
    if date.fromisoformat(start) < date.fromisoformat(FINAL_START):
        raise ValueError("The final/forward period must start on or after 2026-10-01.")
    dev, val = partitions(root, *DEV), partitions(root, *VALID)
    if {"development": data_provenance(dev), "validation": data_provenance(val)} != frozen[
        "training_inputs"
    ]:
        raise ValueError("Prepared training manifests differ from those frozen at validation.")
    testing = partitions(root, start, end)
    recipe = Recipe.from_dict(frozen["recipe"])
    model_type = RidgeForecast if recipe.model == "ridge" else CalibratedRule
    model = model_type(**frozen["model_parameters"])
    settings = scenarios(Execution(**frozen["execution"]), Risk(**frozen["risk"]))
    bundle = execute_window({**dev, **val}, testing, [recipe], settings, {recipe: model})
    write_outputs(
        output,
        [bundle],
        {
            "mode": "final" if start == FINAL_START else "forward",
            "frozen": frozen,
            "held_out": data_provenance(testing),
            "provenance": provenance(),
            "settings": {key: [asdict(e), asdict(r)] for key, (e, r) in settings.items()},
        },
    )


def main(default: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    if default is None:
        parser.add_argument("command", choices=["pilot", "baseline", "compare", "freeze", "final"])
    parser.add_argument("--config", type=Path, default=Path("configs/experiments.yaml"))
    parser.add_argument("--data", type=Path, default=Path("data/processed/research"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--validation", type=Path)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--start", default=FINAL_START)
    parser.add_argument("--end")
    args = parser.parse_args()
    command = default or args.command
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    if args.output.exists():
        parser.error(f"Output exists: {args.output}. Use a new path to preserve the run.")
    if command in {"pilot", "baseline", "compare"}:
        configuration = yaml.safe_load(args.config.read_text())
        execution = Execution(**configuration.get("execution", {}))
        risk = Risk(**configuration.get("risk", {}))
        rules = SignalRules(**configuration.get("signals", {}))
        if command == "pilot":
            development_pilot(args.data, args.output, execution, risk, rules)
        else:
            validation(args.data, args.output, command, execution, risk, rules)
    elif command == "freeze" and args.validation:
        freeze(args.validation, args.output, args.data)
    elif command == "final" and args.freeze and args.end:
        final(args.data, args.freeze, args.end, args.output, args.start)
    else:
        parser.error("freeze requires --validation; final requires --freeze and --end.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
