"""Bind the research calendar, checkpoint dependencies, opportunities and audit trail."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ai_hft.alpha import execution, features, micro_audit, supplement
from ai_hft.alpha.evaluation import (
    EST,
    MODELS,
    UNIVERSE,
    chronological_predictions,
    conditional_cash,
    rulebook,
)
from ai_hft.alpha.features import CFG, PRIVATE, stage_cache
from ai_hft.liquidity.tape import NS, file_signature, inputs, tasks

STAGES = ("features_v2", "signing", "execution", "clock", "extra_execution")
KEYS = ["date", "family", "contract", "size"]
TICKET = 2_000_000
STRESSES = ["base", *EST["stress_names"], "half_depth"]


def validate_inputs():
    """Check even when analysis is run alone. No stage is allowed to repair a signed cache."""
    jobs = execution.jobs_for_replay()
    calendar = [j[0] for j in jobs]
    if (
        len(calendar) != 163
        or calendar != sorted(set(calendar))
        or calendar[0] != CFG["start"]
        or calendar[-1] != CFG["end"]
    ):
        raise ValueError("The study requires exactly the original 163 sessions")
    for job, ctx in zip(jobs, features.contexts(), strict=True):
        day, path, _, _, sig = job
        if ctx[:2] != job[:2]:
            raise ValueError("Different feature and execution calendars")
        ep = inputs(day, path)[0]
        fp = PRIVATE / "features_v2" / f"{day}.parquet"
        archive = [sig, file_signature(fp, path), ep.stat().st_size, ep.stat().st_mtime_ns]
        signed = supplement.signature(job)
        stamps = [
            features.signature_for(ctx),
            micro_audit.stamp_for((day, path)),
            archive,
            signed,
            signed,
        ]
        for name, stamp in zip(STAGES, stamps, strict=True):
            checkpoint, found = stage_cache(name, day, stamp)
            if not found:
                raise FileNotFoundError(f"Missing signed checkpoint {checkpoint}")
    return calendar


def panel(name, calendar):
    frames = []
    for day in calendar:
        path = PRIVATE / name / f"{day}.parquet"
        t = pq.ParquetFile(path).read(use_threads=False)
        if not len(t):
            continue
        frame = t.to_pandas(use_threads=False)
        if not frame.date.eq(day).all():
            raise ValueError(f"Date disagreement at {path}")
        for c in ["signal_ns", "trigger_ns", "decision_ns", "event_max_ns", "max_available"]:
            if c in frame and frame[c].notna().all():
                frame[c] = frame[c].astype("int64")
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def align_benchmarks(session, frame):
    """Same completed shares, two decision benchmarks. Positive shortfall is a cost."""
    d = session.copy()
    marks = frame.index.as_unit("ns").asi8
    t = d.signal_ns.to_numpy(dtype=np.int64)
    trigger = d.trigger_ns.to_numpy(dtype=np.int64)
    if (d.shares <= 0).any() or (trigger <= t).any():
        raise ValueError("No completed parent, or trigger precedes decision")
    if not np.isin(t, marks).all() or not np.isin(trigger, marks).all():
        raise ValueError("Reference timestamp not on one-second grid")

    def at(time, col="nvda_mid"):
        return pd.Series(frame[col].to_numpy(), index=marks).reindex(time).to_numpy()

    d["mid"] = at(t)
    d["mid_trigger"] = at(trigger)
    d["mid_30"] = at(t + 1800 * NS)
    d["mid_30_post_entry"] = at(t + (np.ceil(d.entry_seconds).astype("int64") + 1800) * NS)
    d["mid_30_post_vwap_time"] = at(
        t + (np.ceil(d.weighted_entry_delay).astype("int64") + 1800) * NS
    )
    d["stop_penalty"] = np.where(
        d.reason.eq("stop"), d.exit * at(trigger, "nvda_spread_bps") / 1e4, 0.0
    )
    if not np.isfinite(d[["mid", "mid_trigger", "stop_penalty"]].to_numpy()).all():
        raise ValueError("Missing implementation benchmark")
    np.testing.assert_allclose(d.mid * d.desired, d.desired_dollars, rtol=1e-10, atol=0.005)
    signed = d.shares * d.side
    d["decision_gross"] = signed * (d.mid_trigger - d.mid)
    d["fixed_gross"] = signed * (d.mid_30 - d.mid)
    d["entry_shortfall"] = d.side * (d.entry - d.shares * d.mid)
    d["exit_shortfall"] = d.side * (d.shares * d.mid_trigger - d.exit)
    d["timing_cost"] = d.decision_gross - d.gross
    d["exit_path"] = d.decision_gross - d.fixed_gross
    d["unfilled_mark"] = d.side * (d.desired - d.shares) * (d.mid_trigger - d.mid)
    d["net_shortfall"] = d.decision_gross - d.net
    d["post_last_bp"] = 1e4 * d.side * (d.mid_30_post_entry / (d.entry / d.shares) - 1)
    d["post_weighted_bp"] = 1e4 * d.side * (d.mid_30_post_vwap_time / (d.entry / d.shares) - 1)
    d["fixed_bp"] = 1e4 * d.side * (d.mid_30 / (d.entry / d.shares) - 1)
    np.testing.assert_allclose(
        d.net_shortfall, d.entry_shortfall + d.exit_shortfall + d.fees + d.borrow, rtol=0, atol=2e-5
    )
    return d


def execution_panel(calendar):
    current = pd.concat(
        [panel(k, calendar) for k in ("execution", "extra_execution")], ignore_index=True
    )
    legacy = pd.read_parquet(execution.ARCHIVE)
    ten = legacy.query("name=='event_10min' and signal==1").copy()
    ten = ten.assign(family="ten_minute", origin="legacy", contract="base", size=TICKET)
    d = conditional_cash(pd.concat([current, ten[current.columns]], ignore_index=True))
    if d.duplicated(KEYS).any() or not d.date.isin(calendar).all():
        raise ValueError("Duplicate or foreign execution")
    for c in ["trigger_ns", "signal_ns"]:
        d[c] = d[c].astype("int64")
    groups = d.groupby("date")
    pieces = []
    for day, path in tasks():
        if day in groups.groups:
            marks = pd.read_parquet(path, columns=["nvda_mid", "nvda_spread_bps"])
            pieces.append(align_benchmarks(groups.get_group(day), marks))
    return pd.concat(pieces, ignore_index=True)


def materialize(orders, tape, size=TICKET, contract="base"):
    """Scale a fixed decision set. The volatility budget has no untested fractional tickets."""
    if contract not in STRESSES or size not in CFG["sizes"]:
        raise ValueError("Unsupported contract")
    x = orders.copy()
    if size != TICKET:
        x = x[~x.strategy.isin(["risk_budget", "ten_minute"])].copy()
    if contract != "base":
        x = x[~x.strategy.eq("ten_minute")].copy()
    x["size"] = (size * x.fraction).astype(int)
    x["contract"] = contract
    data = x.merge(tape, on=KEYS, how="left", validate="m:1", indicator=True)
    if not data._merge.eq("both").all() or data.duplicated(["date", "strategy"]).any():
        raise ValueError("Missing execution or more than one parent")
    return data.drop(columns="_merge").sort_values(["strategy", "date"]).reset_index(drop=True)


@dataclass
class Study:
    days: list
    impact_days: list
    features: pd.DataFrame
    grid: pd.DataFrame
    tape: pd.DataFrame
    orb: pd.DataFrame
    predictions: pd.DataFrame
    orders: pd.DataFrame
    fills: pd.DataFrame
    model_audit: pd.DataFrame

    def periods(self):
        return {
            "full": self.days,
            "dev": [d for d in self.days if d <= CFG["dev_end"]],
            "aug_sep": [d for d in self.days if CFG["dev_end"] < d <= CFG["validation_end"]],
            "oct_nov": [d for d in self.days if d > CFG["validation_end"]],
            "late": [d for d in self.days if d >= EST["evaluation_start"]],
        }

    def sample(self, dates):
        return [d for d in dates if d in self.impact_days]


def load_study():
    dates = validate_inputs()
    fc = pd.read_csv(execution.FORECAST)
    if fc.date.tolist() != dates:
        raise ValueError("Lagged forecasts use a different calendar")
    valid = fc.loc[fc.venue_volume_forecast.gt(0) & fc.daily_rv_forecast.gt(0), "date"].tolist()
    if valid != dates[5:]:
        raise ValueError("Unexpected impact coverage")
    feat = panel("features_v2", dates)
    signing = panel("signing", dates)
    f = feat.merge(
        signing, on=["date", "symbol", "kind"], how="outer", validate="1:1", indicator=True
    )
    if (
        not f._merge.eq("both").all()
        or (f.event_max_ns > f.decision_ns).any()
        or (f.max_available > f.decision_ns).any()
    ):
        raise ValueError("Unmatched or late feature")
    f = f.drop(columns="_merge")
    bounded = f[
        [
            "ofi",
            "ofi_60",
            "refill",
            "pressure",
            "native_pressure",
            "inferred_coverage",
            "direct_coverage",
            "queue_mean",
        ]
    ]
    if (bounded.abs() > 1 + 1e-12).any().any() or not np.isfinite(bounded).all().all():
        raise ValueError("Outside support for signed or ratio feature")
    grid = panel("clock", dates)
    tape = execution_panel(dates)
    if not np.array_equal(tape.impact_unit.notna(), tape.date.isin(valid)):
        raise ValueError("Impact support disagreement")
    ref = tape.query("family=='orb' and contract=='base' and size==2000000").copy()
    x = f.query("symbol=='NVDA' and kind=='orb'")
    orb = x.merge(
        ref.drop(columns=["mid", "side"]).rename(columns={"spread": "spread_cost"}),
        on="date",
        how="inner",
        validate="1:1",
    )
    if len(orb) != len(ref) or len(x) != len(ref) or not (orb.decision_ns == orb.signal_ns).all():
        raise ValueError("Institutional signal drift")
    np.testing.assert_array_equal(orb.side, ref.sort_values("date").side)
    np.testing.assert_allclose(
        orb.ret_1800, 1e4 * orb.fixed_gross / (orb.mid * orb.shares), atol=1e-8
    )
    audit = []
    predictions = chronological_predictions(orb, dates, audit)
    target_dates = orb[orb.date.ge(EST["evaluation_start"])].date
    if predictions.date.tolist() != target_dates.tolist():
        raise ValueError("Walk-forward coverage is incomplete")
    intents = rulebook(f, predictions, grid)
    extra = intents[intents.strategy.eq("orb")].assign(strategy="ten_minute", family="ten_minute")
    orders = pd.concat([intents, extra], ignore_index=True)
    fills = materialize(orders, tape)
    if (
        not set(fills.strategy) <= set(UNIVERSE)
        or (fills.strategy.isin(MODELS) & fills.date.lt(EST["evaluation_start"])).any()
    ):
        raise ValueError("Unknown strategy or pretraining signal")
    return Study(dates, valid, f, grid, tape, orb, predictions, orders, fills, pd.DataFrame(audit))


def private_exports(study):
    """Aggregate the signed local checkpoints for interactive study. Never publish these rows."""
    for name in (
        "features",
        "grid",
        "tape",
        "orb",
        "predictions",
        "orders",
        "fills",
        "model_audit",
    ):
        path = Path(PRIVATE) / "derived" / f"{name}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".pending")
        getattr(study, name).to_parquet(tmp, index=False)
        tmp.replace(path)
