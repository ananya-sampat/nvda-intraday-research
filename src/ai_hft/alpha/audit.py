"""Independent bridge to archived aggregate reports without mutating their outputs."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ai_hft.alpha import shadow
from ai_hft.alpha.evaluation import block_indices
from ai_hft.alpha.execution import ARCHIVE
from ai_hft.alpha.features import CFG
from ai_hft.alpha.mechanisms import signed_intents
from ai_hft.alpha.sample import STAGES
from ai_hft.liquidity import analysis as archive
from ai_hft.liquidity.tape import file_signature, inputs, tasks

LIQUIDITY = Path("results/liquidity")
CAPACITY = Path("results/institutional")


def check_summaries(study, performance):
    saved = json.loads((LIQUIDITY / "validation.json").read_text())
    for path, expected in saved["artifacts"].items():
        if file_signature(path) != expected:
            raise ValueError(f"Prior liquidity artifact has changed: {path}")
    original = pd.read_csv(CAPACITY / "private/baseline_trades.csv")
    small = pd.read_csv(CAPACITY / "private/baseline_daily.csv")
    ref = json.loads((CAPACITY / "baseline_audit.json").read_text())
    np.testing.assert_allclose(original.shares * original.price, original.entry_notional, atol=1e-7)
    np.testing.assert_allclose(
        original.side * original.shares * (original.exit_price - original.price)
        - original.borrow_cost
        - original.fees,
        original.net_pnl,
        atol=1e-6,
    )
    np.testing.assert_allclose(
        original.groupby("date").net_pnl.sum().reindex(study.days, fill_value=0),
        small.net_pnl,
        atol=1e-5,
    )
    if small.date.tolist() != study.days or small.unresolved_shares.ne(0).any():
        raise ValueError("Small IOC calendar or inventory mismatch")
    np.testing.assert_allclose(
        [len(original), original.net_pnl.sum(), original.entry_notional.mean()],
        [ref["trades"], ref["net_pnl"], ref["mean_entry_notional"]],
        atol=1e-6,
    )
    summaries = pd.read_csv(LIQUIDITY / "tables/execution_comparison.csv").set_index("name")
    cost = pd.read_csv(LIQUIDITY / "tables/impact_break_even.csv")
    sides = pd.read_csv(LIQUIDITY / "tables/subgroups.csv")
    frozen = pd.read_parquet(ARCHIVE)
    rows = []
    for policy, n in [
        ("small_ioc", "small_ioc"),
        ("event_front", "orb"),
        ("event_10min", "ten_minute"),
    ]:
        if policy == "small_ioc":
            y = small.net_pnl.to_numpy()
            entry = original.entry_notional
            gross = original.gross_pnl.sum()
            np.testing.assert_allclose(gross - y.sum(), ref["total_modeled_cost"], atol=1e-6)
            sides_net = original.groupby("side").net_pnl.sum()
            impact = k = np.nan
        else:
            d = frozen[frozen.name.eq(policy)].sort_values("date")
            if d.date.tolist() != study.days or d.unresolved.ne(0).any() or d.signal.sum() != 120:
                raise ValueError("Frozen evaluation membership mismatch")
            y = d.net.to_numpy()
            entry = d.loc[d.shares.gt(0), "entry"]
            gross = d.gross.sum()
            sides_net = d.groupby("side").net.sum()
            q = sides[sides.name.eq(policy) & sides.dimension.eq("direction")].copy()
            for r in q.itertuples():
                np.testing.assert_allclose(sides_net[float(r.group)], r.net, atol=0.001)
            early = d[d.date.isin(study.impact_days)]
            impact = (early.net - 0.5 * early.impact_unit).sum()
            h = d[d.shares.gt(0)]
            k = (
                h.net
                - 0.0025
                * (
                    h.entry * np.sqrt(h.shares / h.entry_volume)
                    + h.exit * np.sqrt(h.sold / h.exit_volume)
                )
            ).sum()
            for model, coef, result in [
                ("daily_sqrt", 0.5, impact),
                ("window_participation", 25, k),
            ]:
                old = cost[cost.name.eq(policy) & cost.model.eq(model) & cost.coef.eq(coef)]
                np.testing.assert_allclose(result, old.net.item(), atol=0.001)
            p = performance[performance.strategy.eq(n) & performance.period.eq("full")].iloc[0]
            np.testing.assert_allclose(
                [p.trades, p.mean_entry, p.net, p.gross, p.y05, p.k25],
                [len(entry), entry.mean(), y.sum(), gross, impact, k],
                atol=1e-5,
            )
        bs = y[archive.blocks(len(y))].mean(1)
        lo, hi = np.quantile(bs, [0.025, 0.975])
        net = y.sum()
        sharpe = y.mean() / y.std(ddof=1) * np.sqrt(252)
        be = net / entry.sum() * 1e4
        if n != "small_ioc":
            old = summaries.loc[policy]
            np.testing.assert_allclose(
                [len(entry), entry.mean(), net, gross, sharpe, be, lo, hi],
                [
                    old.round_trips,
                    old.entry_mean,
                    old.net,
                    old.gross_mid,
                    old.daily_sharpe,
                    old.break_even_rt_bps,
                    old.hurdle_daily_ci_low,
                    old.hurdle_daily_ci_high,
                ],
                rtol=1e-8,
                atol=0.0001,
            )
        dd = np.r_[0, y.cumsum()]
        rows.append(
            {
                "policy": policy,
                "sessions": len(y),
                "accepted": int(study.orb.date.nunique()),
                "trades": len(entry),
                "mean_entry": entry.mean(),
                "median_entry": entry.median(),
                "gross": gross,
                "net": net,
                "direct": gross - net,
                "sharpe": sharpe,
                "drawdown": (np.maximum.accumulate(dd) - dd).max(),
                "breakeven_bp": be,
                "archive_method_daily_low": lo,
                "archive_method_daily_high": hi,
                "long_net": sides_net[1],
                "short_net": sides_net[-1],
                "y05": impact,
                "k25": k,
            }
        )
    return pd.DataFrame(rows)


def audit_sample(study):
    s = study.tape
    new = s[s.family.ne("ten_minute")]
    if s.shares.ne(s.sold).any() or s.unresolved.ne(0).any() or s.peak.max() > 10_000_000:
        raise ValueError("Risk or inventory failure")
    signal = signed_intents(study)
    cols = ["date", "family", "risk_qty", "side", "decision_ns"]
    distinct = new.merge(signal[cols], on=["date", "family"], how="left", validate="m:1")
    if (distinct.desired > distinct.risk_qty).any() or (
        distinct.desired_dollars > distinct["size"] + 0.01
    ).any():
        raise ValueError("Risk or request exceeded")
    if (
        not (distinct.side_x == distinct.side_y).all()
        or not (distinct.signal_ns == distinct.decision_ns).all()
    ):
        raise ValueError("Side or timestamp disagreement")
    eod = pd.to_datetime(
        s.trigger_ns + (s.exit_seconds * 1e9).round().astype("int64"), unit="ns", utc=True
    ).dt.tz_convert("America/New_York")
    if (eod.dt.hour >= 16).any() or not eod.dt.strftime("%Y-%m-%d").eq(s.date).all():
        raise ValueError("Late liquidation")
    if not (s.attempts == s.rejections + s.children).all():
        raise ValueError("Invalid child counts")
    if (s.loc[s.contract.eq("base") & s.family.ne("ten_minute"), "entry_seconds"] >= 300).any():
        raise ValueError("Late entry")
    for m, g in study.model_audit.groupby("month"):
        cutoff = [d for d in study.days if d[:7] < m][-CFG["embargo_sessions"]]
        if not (g.train_end < cutoff).all() or not g.embargo_day.eq(cutoff).all():
            raise ValueError("Contaminated model")
    spec = shadow.specification(study.orb)
    expected = shadow.frozen()
    for key, val in spec.items():
        if isinstance(val, float):
            np.testing.assert_allclose(val, expected[key], rtol=1e-11, atol=1e-11)
        elif val != expected[key]:
            raise ValueError(f"Shadow drift at {key}")
    event_rows = {"NVDA": 0, "CRWV": 0}
    for day, path in tasks():
        ep = inputs(day, path)[0]
        for symbol in event_rows:
            event_rows[symbol] += pq.ParquetFile(
                ep.with_name(symbol + ".parquet")
            ).metadata.num_rows
    ledger = study.tape
    max_cash = np.max(
        np.abs(
            ledger.side * (ledger.exit - ledger.entry) - ledger.fees - ledger.borrow - ledger.net
        )
    )
    max_bridge = np.max(
        np.abs(
            ledger.net_shortfall
            - ledger.entry_shortfall
            - ledger.exit_shortfall
            - ledger.fees
            - ledger.borrow
        )
    )
    fresh = new[new.origin.eq("replay")]
    return {
        "start": study.days[0],
        "end": study.days[-1],
        "sessions": len(study.days),
        "calendar": {k: len(v) for k, v in study.periods().items()},
        "forecast_eligible_dates": len(study.impact_days),
        "event_records": event_rows,
        "signed_daily_checkpoints": len(STAGES) * len(study.days),
        "initial_feature_rows": len(study.features),
        "hourly_rows": len(study.grid),
        "archived_artifacts_matched": len(
            json.loads((LIQUIDITY / "validation.json").read_text())["artifacts"]
        ),
        "breakouts": len(study.orb),
        "prediction_opportunities": len(study.predictions),
        "economic_contract_rows": len(new),
        "extra_ten_minute_reference_rows": len(s) - len(new),
        "contract_sources": new.origin.value_counts().to_dict(),
        "fresh_children_audited": int(fresh.children.sum()),
        "fresh_in_flight_post_trigger": int(fresh.inflight_after_stop.sum()),
        "fresh_missing_mark_seconds": float(fresh.missing_mark_seconds.sum()),
        "unsupported_participation_rows": int(new.no_k_support.sum()),
        "max_abs_cash_error": float(max_cash),
        "max_abs_shortfall_error": float(max_bridge),
        "all_flat_before_close": True,
        "embargo_verified": True,
        "signal_times_checked": len(signal),
        "signed_windows_verified": len(study.features),
        "shadow_coefficients_reconciled": True,
        "bootstrap_draws": len(block_indices(len(study.days))),
        "seed": CFG["boot_seed"],
        "impact_assumptions": "hypothetical incremental scenarios; no actual orders",
        "validation_scope": "previously examined history only",
    }
