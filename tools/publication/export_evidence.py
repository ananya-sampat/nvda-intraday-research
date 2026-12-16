"""Maintainer-only reconciliation of historical aggregates.

Read an authorized archive through the last examined day. Never enroll, query a
vendor, condition trades on outcomes, or emit a session, fitted parameter or fill.
Run from the repository root with --archive and an empty --out directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

RESULTS = Path("results")


def checksum(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def require(test, reason):
    if not test:
        raise ValueError(reason)


def equal(a, b):
    np.testing.assert_allclose(a, b, rtol=0, atol=0.0002)


def bridge(root):
    """Hold the order tape fixed and change only the volatility input, one day at a time."""
    from ai_hft.liquidity.analysis import impact_unit

    root = root / "results"
    forecasts = pd.concat(
        [
            pd.read_csv(root / "institutional/private/lagged_forecasts.csv"),
            pd.read_csv(root / "forward-validation/lagged_cost_forecasts.csv"),
        ]
    ).set_index("date")
    old = pd.read_csv(root / "regime-conditioned/private_daily_pnl.csv").set_index("date")
    hist = root / "optimal-stopping/private"
    files = sorted(
        p for p in (hist / "session_paths").glob("*.json") if "2026-04-01" <= p.stem <= "2026-12-11"
    )
    daily = pd.DataFrame([json.loads(p.read_bytes())["daily"] for p in files]).set_index("date")
    require(len(daily) == 177 and daily.index.is_monotonic_increasing, "Missing training history")
    lag = daily[["venue_volume", "daily_rv"]].shift().rolling(20, min_periods=5).mean()
    paths = {"orb_5min_matched_hold": "orb", "orb_10min_matched_hold": "ten_minute"}
    filters = [("strategy", "in", list(paths))]
    fills = pd.read_parquet(hist / "child_fills.parquet", filters=filters)
    orders = pd.read_parquet(hist / "session_replays.parquet", filters=filters).set_index(
        ["strategy", "date"]
    )
    require(
        all(t.index.is_unique for t in (forecasts, old, daily, orders)),
        "Duplicate session or policy",
    )
    require(
        len(old) == 93 and set(old.index) == set(daily.index[-93:]), "Different comparison dates"
    )
    rows = []
    for policy, name in paths.items():
        events = fills.loc[fills.strategy.eq(policy)]
        require(set(events.date) <= set(old.index), "Outside comparison dates")
        ledger = []
        for day, g in events.groupby("date"):
            order = orders.loc[(policy, day)]
            require(
                g.arrival.is_monotonic_increasing and order.unresolved == 0,
                "Invalid fill chronology",
            )
            a, b = forecasts.loc[day], lag.loc[day]
            equal(a.venue_volume_forecast, b.venue_volume)
            original = order.net - 0.5 * impact_unit(
                g, a.venue_volume_forecast, a.daily_rv_forecast
            )
            revised = order.net - 0.5 * impact_unit(g, b.venue_volume, b.daily_rv)
            equal(revised, order.y05)
            if name == "orb":
                equal(original, old.at[day, "orb_5min_y05"])
                equal(order.net, old.at[day, "orb_5min_net"])
            ledger.append(
                {
                    "early": day <= "2026-11-20",
                    "base": order.net,
                    "y05_second": original,
                    "y05_minute": revised,
                    "k25": order.k25,
                }
            )
        data = pd.DataFrame(ledger)
        for period, group, n in [
            ("earlier", data[data.early], 79),
            ("forward", data[~data.early], 14),
            ("combined", data, 93),
        ]:
            sums = group.drop(columns="early").sum()
            rows.append(
                dict(
                    policy=name,
                    period=period,
                    sessions=n,
                    trades=len(group),
                    **sums,
                    minute_minus_second=sums.y05_minute - sums.y05_second,
                )
            )
    return pd.DataFrame(rows)


def export(root, out):
    require(not out.exists(), "Use a fresh output directory")
    out.mkdir(parents=True)
    source = {}

    def source_file(f):
        p = root / f
        source[f] = checksum(p)
        return p

    def read(f):
        return pd.read_csv(source_file("results/" + f + ".csv"))

    def metadata(f):
        return json.loads(source_file("results/" + f + ".json").read_bytes())

    def save(name, table):
        if table.empty or set(table.columns) & {
            "session",
            "date",
            "shares",
            "side",
            "price",
            "ticker",
            "decision_ns",
            "ts_event",
            "ts_recv",
            "intercept",
            "weight",
        }:
            raise ValueError("Expected aggregates only")
        table.to_csv(out / (name + ".csv"), index=False, float_format="%.10f")

    original = metadata("alpha/validation")
    for f, h in original["artifacts"].items():
        require(checksum(root / f) == h, "Unmatched alpha evidence")
    for f in [
        p
        for area in ["institutional", "liquidity", "alpha"]
        for p in (RESULTS / area).rglob("*")
        if "private" not in p.parts
    ]:
        if (
            f.is_file()
            and f.suffix in (".csv", ".jsonl")
            and f.parts[1] in {"alpha", "institutional", "liquidity"}
        ):
            require(
                checksum(source_file(f.as_posix())) == checksum(f), "Historical aggregate drift"
            )
    forward = metadata("forward-validation/validation_manifest")
    require(forward["status"] == "passed", "Missing original forward audit")
    for f, h in forward["outputs_sha256"].items():
        if f.endswith(".csv"):
            require(checksum(root / f) == h, "Historical forward output changed")
    dm = metadata("regime-diagnostics/diagnostics_manifest")
    hmm = metadata("regime-conditioned/study_manifest")
    opt = metadata("optimal-stopping/validation_manifest")
    require(
        dm["forward_orb_signals"] == 11 and dm["historical_orb_signals"] == 120, "Diagnostic count"
    )
    require(
        hmm["monthly_hmm_fits"] == hmm["converged_fits"] == 5
        and not hmm["hmm_smoothed_probabilities_used_for_decisions"],
        "HMM fit",
    )
    require(
        opt["frozen_5m_reproduction"]["matched_within_one_cent"]
        and opt["pnl_accounting_reconciled"],
        "Timing ledger",
    )
    sh = metadata("shadow/reconciliation")
    require(sh["primary_differences"] == 0 and not sh["independent_evidence"], "Rehearsal")
    sha = metadata("shadow/freeze")["sha256"]
    require(
        sha == json.loads((RESULTS / "shadow/freeze.json").read_bytes())["sha256"], "Wrong archive"
    )
    for f in [
        "results/shadow/rehearsal_summary.csv",
        "results/prospective-timing/historical_reproduction.csv",
    ]:
        require(checksum(source_file(f)) == checksum(Path(f)), "Timing aggregate drift")

    for src, dst in [
        ("forward-validation/historical_comparison", "windows"),
        ("forward-validation/prediction_accuracy", "forecasts"),
        ("forward-validation/paired_block_bootstrap", "forward_inference"),
        ("regime-diagnostics/signed_markouts", "markouts"),
        ("regime-conditioned/common_sample_performance", "regimes"),
        ("regime-conditioned/regime_predictive_associations", "state_associations"),
        ("optimal-stopping/paired_bootstrap", "timing_inference"),
    ]:
        save(dst, read(src))
    f = read("forward-validation/metrics")
    save(
        "losses",
        f[
            [
                "strategy",
                "sessions",
                "trades",
                "gross_pnl",
                "modeled_costs_usd",
                "net_pnl",
                "impact_y05_pnl",
                "impact_k25_pnl",
                "mean_daily_net_ci_low",
                "mean_daily_net_ci_high",
                "net_return_on_reserve",
            ]
        ],
    )
    split = read("regime-diagnostics/orb_5min_loss_decomposition")
    save(
        "attribution",
        split[split.decomposition.isin(["side", "exit_reason"])][
            ["decomposition", "group", "trades", "gross_pnl_usd", "net_pnl_usd"]
        ],
    )
    m = read("regime-diagnostics/market_regime_comparison")
    save(
        "conditions",
        m[m.metric.isin(["rv_1s_bp", "rv_open_30m_bp", "mean_spread_bp", "absolute_gap_bp"])][
            [
                "metric",
                "training_sessions",
                "forward_sessions",
                "training_mean",
                "forward_mean",
                "forward_minus_training_mean",
                "block_ci_low",
                "block_ci_high",
            ]
        ],
    )
    fs = read("regime-diagnostics/ridge_feature_shift")
    save(
        "feature_shift",
        fs[
            [
                "feature",
                "training_n",
                "forward_n",
                "standardized_mean_difference",
                "forward_outside_training_5_95_n",
                "forward_outside_training_range_n",
            ]
        ],
    )
    pairs = read("regime-conditioned/paired_block_differences")
    save("regime_pairs", pairs.loc[pairs.period == "all_scored"])
    fits = read("alpha/tables/model_fits")
    require((fits.train_end < fits.embargo_day).all(), "Chronology")
    save(
        "training_counts",
        fits[["month", "train_n", "train_end", "embargo_day", "scored"]].drop_duplicates(),
    )
    a = read("optimal-stopping/strategy_performance")
    # The archived rows are from the separate one-second risk calculation.
    timing = a.loc[~a.strategy.isin(["orb_5min_archived", "ridge_net", "ridge_gross"])]
    save(
        "timing",
        timing[
            [
                "strategy",
                "sessions",
                "trades",
                "gross_pnl_usd",
                "modeled_costs_usd",
                "net_pnl_usd",
                "y05_net_pnl_usd",
                "k25_net_pnl_usd",
                "daily_sharpe",
                "max_drawdown_usd",
                "mean_entry_delay_minutes",
                "mean_holding_minutes",
                "execution_completion",
                "top_5_positive_day_share_of_positive_pnl",
                "continuation_exit_trades",
            ]
        ],
    )
    save("impact_bridge", bridge(root))
    from verify_archive import verify_timing

    sensitivity = []
    verify_timing(root / "results", sensitivity=sensitivity)
    save("precision_check", pd.DataFrame(sensitivity))
    # Agreement counts only. The emission and transition parameters remain private.
    votes = pd.read_csv(root / "results/regime-conditioned/private_signal_regimes.csv")
    simple = votes.simple_trade_allowed
    latent = votes.hmm_trade_allowed
    require(
        len(votes) == 66 and votes.date.is_unique and simple.dtype == bool and latent.dtype == bool,
        "Regime votes",
    )
    save(
        "filter_agreement",
        pd.DataFrame(
            [
                {
                    "signals": len(votes),
                    "both_accept": (simple & latent).sum(),
                    "observable_only": (simple & ~latent).sum(),
                    "hmm_only": (~simple & latent).sum(),
                    "both_abstain": (~simple & ~latent).sum(),
                }
            ]
        ),
    )
    common = []
    r = read("regime-conditioned/common_sample_performance").set_index("strategy")
    t = timing.set_index("strategy")
    for k in [
        "orb_5min_matched_hold",
        "orb_10min_matched_hold",
        "ridge_gross",
        "ridge_net",
        "simple_q75_orb",
        "hmm_orb",
        "orb_5min_fixed_deadline",
        "delay_5m_fixed_deadline",
        "lsmc_entry_fixed_deadline",
        "exit_only_fixed_deadline",
        "lsmc_combined_fixed_deadline",
        "cash",
    ]:
        z = (t if k in t.index else r).loc[k]
        common.append(
            dict(
                strategy=k,
                **{
                    c: z[c]
                    for c in [
                        "sessions",
                        "trades",
                        "gross_pnl_usd",
                        "net_pnl_usd",
                        "daily_sharpe",
                        "max_drawdown_usd",
                    ]
                },
            )
        )
    save("common", pd.DataFrame(common))
    # A bridge from the first one-shot execution to the two accumulation periods.
    by = read("alpha/tables/benchmarks").set_index("policy")
    cap = (
        read("institutional/tables/capacity_no_additional_impact")
        .query("period=='all' and scale==1000")
        .set_index("method")
    )
    side = read("liquidity/tables/legacy_directional_bridge").set_index("metric").value
    first = by.loc["small_ioc"]
    rows = [["small_ioc", first.trades, first.mean_entry, first.net]]
    for k in ["frozen_ioc", "front300_childfees_decisionbound"]:
        u = cap.loc[k]
        rows.append([k, u.trades, u.mean_entry_notional, u.net_pnl])
    rows.append(["consumed_side", side.completed_trades, side.entry_notional, side.net_pnl])
    for k in ["event_front", "event_10min"]:
        u = by.loc[k]
        rows.append([k, u.trades, u.mean_entry, u.net])
    cap = pd.DataFrame(rows, columns=["method", "trades", "mean_entry_usd", "base_net_usd"])
    cap["trades"] = cap.trades.astype(int)
    cap["entry_multiple"] = cap.mean_entry_usd / first.mean_entry
    save("capacity", cap)

    # Coefficient material, local metadata and private receipts stay in the archive.
    # Keep digests so missing release files cannot silently pass the regression suite.
    withheld = {}
    for record in [
        original["artifacts"],
        metadata("alpha/review/prefix_audit")["source_sha256"],
        metadata("alpha/review/precision")["source_sha256"],
    ]:
        for name, h in record.items():
            require(checksum(root / name) == h, "Original manifest mismatch")
            if not Path(name).exists():
                withheld[name] = h
    out.joinpath("sources.json").write_text(
        json.dumps(
            {
                "archive_sha256": source,
                "archived_omissions_sha256": withheld,
                "implementation": sha,
                "historical_only": True,
                "monthly_hmm_converged": hmm["converged_fits"],
                "scope": "Aggregates or selected fields. Checksums refer to original archival inputs, not publication copies.",
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not (Path.cwd() / "tools/publication/export_evidence.py").exists():
        parser.error("Run in the publication root")
    export(args.archive.resolve(), args.out)
