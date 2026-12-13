"""Matched trades, realized venue participation, fees, binding thresholds and capital frontier."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ai_hft.final_project import read_frame
from ai_hft.institutional.data import ROOT, load_config, paths_for
from ai_hft.strategy.opening_range import OpeningRangeAcceptance, OpeningRangeConfig


def matched_ioc():
    trades = pd.read_csv(ROOT / "private/ioc_trades.csv")
    base = trades[trades.scale.eq(1)]
    rows = []
    for scale, t in trades.groupby("scale"):
        p = base.merge(
            t,
            on=["date", "decision_ns", "side"],
            how="outer",
            suffixes=("_base", "_new"),
            indicator=True,
        )
        both = p["_merge"].eq("both")
        common = p.loc[both]
        reference = (
            common.fill_gross_pnl_base / common.shares_base * common.shares_new
            - 2 * np.maximum(common.shares_new * 0.008, 0.35)
            - common.borrow_cost_base / common.shares_base * common.shares_new
        )
        size = float((reference - common.net_pnl_base).sum())
        path = float((common.net_pnl_new - reference).sum())
        missing = float(p.loc[p["_merge"].eq("left_only"), "net_pnl_base"].sum())
        added = float(p.loc[p["_merge"].eq("right_only"), "net_pnl_new"].sum())
        delta = float(t.net_pnl.sum() - base.net_pnl.sum())
        assert np.isclose(delta, size + path + added - missing, atol=1e-6)
        rows.append(
            {
                "scale": scale,
                "matched_trades": int(both.sum()),
                "base_only_trades": int(p["_merge"].eq("left_only").sum()),
                "new_only_trades": int(p["_merge"].eq("right_only").sum()),
                "size_fee_effect": size,
                "exit_path_effect": path,
                "new_only_net": added,
                "lost_base_net": missing,
                "net_difference": delta,
            }
        )
    pd.DataFrame(rows).to_csv(ROOT / "tables/ioc_decomposition.csv", index=False)


def execution_diagnostics():
    config = load_config()
    paths = paths_for(config)
    rows = []
    thresholds = []
    markouts = []
    fee_rows = []
    for day, path in paths.items():
        frame = read_frame(path)
        strategy = OpeningRangeAcceptance(OpeningRangeConfig(**config["original"]["strategy"]))
        signal, _ = strategy.generate(frame, config["original"]["risk"]["liquidation_seconds"])
        s = signal.dropna()
        if s.empty:
            continue
        position = frame.index.get_loc(s.index[0])
        direction = int(s.iloc[0])
        sigma = float(strategy.minute_features(frame).sizing_volatility.loc[s.index[0]])
        m = frame.nvda_mid.iloc[position]
        depth = min(frame.nvda_bid_size.iloc[position], frame.nvda_ask_size.iloc[position]) * 0.25
        uncapped = min(75, 10000 / m, 25 / (m * max(0.008, sigma * np.sqrt(30))))
        thresholds.append(
            {
                "date": day,
                "decision_depth_cap_shares": depth,
                "unit_scale_risk_quantity": uncapped,
                "decision_saturation_scale": depth / uncapped,
            }
        )
        for horizon in [1, 30, 60, 180, 300, 1800]:
            target = min(position + horizon, len(frame) - 1)
            markouts.append(
                {
                    "date": day,
                    "horizon_seconds": horizon,
                    "signed_midpoint_markout_bps": direction
                    * (frame.nvda_mid.iloc[target] / m - 1)
                    * 10000,
                }
            )
        parts = [pd.read_parquet(ROOT / "private/parent_checkpoints" / f"{day}.parquet")]
        extra = ROOT / "private/followup_checkpoints" / f"{day}.parquet"
        if extra.exists():
            parts.append(pd.read_parquet(extra))
        strict = ROOT / "private/visibility_checkpoints" / f"{day}.parquet"
        if strict.exists():
            parts.append(pd.read_parquet(strict))
        fills = pd.concat(parts, ignore_index=True)
        cumulative = frame.nvda_volume.cumsum().to_numpy(float)
        for (method, scale), group in fills.groupby(["method", "scale"]):
            entry = group[group.leg.eq("entry")].sort_values("decision_ns")
            exitfills = group[group.leg.eq("exit")]
            if entry.empty:
                continue
            last = frame.index.searchsorted(
                pd.Timestamp(entry.decision_ns.iloc[-1], unit="ns", tz="UTC")
            )
            known = max(0, cumulative[last] - cumulative[position])
            q = entry.shares.sum()
            exit_known = np.nan
            if len(exitfills):
                first = frame.index.searchsorted(
                    pd.Timestamp(exitfills.decision_ns.min(), unit="ns", tz="UTC")
                )
                final = frame.index.searchsorted(
                    pd.Timestamp(exitfills.decision_ns.max(), unit="ns", tz="UTC")
                )
                exit_known = cumulative[final] - (cumulative[first - 1] if first > 0 else 0)
            decision_positions = frame.index.get_indexer(
                pd.to_datetime(group.decision_ns, unit="ns", utc=True)
            )
            decision_capacity = (
                np.where(
                    group.side.to_numpy() > 0,
                    frame.nvda_ask_size.to_numpy()[decision_positions],
                    frame.nvda_bid_size.to_numpy()[decision_positions],
                )
                * 0.25
            )
            exceed = int((group.shares.to_numpy() > decision_capacity + 1e-8).sum())
            rows.append(
                {
                    "date": day,
                    "method": method,
                    "scale": scale,
                    "executed_entry_shares": q,
                    "known_entry_venue_volume": known,
                    "entry_shares_over_known_venue_volume": q / known if known > 0 else np.nan,
                    "entry_participation_including_own_shares": q / (known + q)
                    if known + q > 0
                    else np.nan,
                    "exit_shares_over_known_venue_volume": exitfills.shares.sum() / exit_known
                    if exit_known > 0
                    else np.nan,
                    "child_fills_exceeding_quarter_decision_side_depth": exceed,
                    "total_child_fills": len(group),
                }
            )
            if method.startswith("pov"):
                assert q <= 0.01 * known + 1e-8, "POV look-ahead or participation violation"
            original_rate_cost = sum(np.maximum(group.shares.to_numpy() * 0.008, 0.35))
            for venue_fee in [0.0, 0.003]:
                repriced = (
                    sum(np.maximum(group.shares.to_numpy() * 0.0035, 0.35))
                    + venue_fee * group.shares.sum()
                )
                fee_rows.append(
                    {
                        "date": day,
                        "method": method,
                        "scale": scale,
                        "rate_per_share": 0.0035,
                        "minimum_per_child": 0.35,
                        "additional_venue_fee_per_share": venue_fee,
                        "original_child_fee_cost": original_rate_cost,
                        "repriced_fee_cost": repriced,
                        "note": "Public tier-1 commission illustration; external charges excluded unless scenario-added; fixed observed fills.",
                    }
                )
    pd.DataFrame(rows).to_csv(ROOT / "private/participation_by_parent.csv", index=False)
    summary = (
        pd.DataFrame(rows)
        .groupby(["method", "scale"])
        .agg(
            mean_entry_participation=("entry_shares_over_known_venue_volume", "mean"),
            p90_entry_participation=(
                "entry_shares_over_known_venue_volume",
                lambda s: s.quantile(0.9),
            ),
            max_entry_participation=("entry_shares_over_known_venue_volume", "max"),
            mean_exit_participation=("exit_shares_over_known_venue_volume", "mean"),
            fills_exceeding_quarter_decision_depth=(
                "child_fills_exceeding_quarter_decision_side_depth",
                "sum",
            ),
            total_child_fills=("total_child_fills", "sum"),
        )
        .reset_index()
    )
    summary.to_csv(ROOT / "tables/participation.csv", index=False)
    pd.DataFrame(thresholds).to_csv(ROOT / "private/binding_scales.csv", index=False)
    pd.DataFrame(thresholds)[["decision_saturation_scale"]].describe(
        percentiles=[0.1, 0.5, 0.9, 0.95, 0.99]
    ).to_csv(ROOT / "tables/binding_thresholds.csv")
    pd.DataFrame(markouts).groupby("horizon_seconds").signed_midpoint_markout_bps.agg(
        ["size", "mean", "median", "std"]
    ).reset_index().to_csv(ROOT / "tables/signal_markouts.csv", index=False)
    pd.DataFrame(fee_rows).groupby(["method", "scale", "additional_venue_fee_per_share"]).agg(
        original_child_fee_cost=("original_child_fee_cost", "sum"),
        repriced_fee_cost=("repriced_fee_cost", "sum"),
    ).reset_index().to_csv(ROOT / "tables/fee_schedule_sensitivity.csv", index=False)


def capital_frontier():
    no = pd.read_csv(ROOT / "tables/capacity_no_additional_impact.csv").query("period == 'all'")
    impact = pd.read_csv(ROOT / "tables/impact_sensitivity.csv").query(
        "period == 'all' and impact_model == 'square_root' and impact_y == 0.5"
    )
    rows = []
    marginal = []
    for label, frame in [("no_added_impact", no), ("sqrt_y_0.5_common", impact)]:
        for method, g in frame.groupby("method"):
            g = g.sort_values("scale")
            valid = g[g.unresolved_sessions.eq(0) & g.net_pnl.notna()]
            if valid.empty:
                continue
            profitable = valid[valid.net_pnl > 0]
            operational = valid[
                (valid.quantity_completion >= 0.9) & (valid.liquidation_completion >= 0.999999)
            ]
            maxnet = valid.loc[valid.net_pnl.idxmax()]
            maxsharpe = valid.loc[valid.daily_sharpe.idxmax()]
            rows.append(
                {
                    "method": method,
                    "scenario": label,
                    "largest_tested_profitable_scale": profitable.scale.max()
                    if len(profitable)
                    else np.nan,
                    "largest_tested_90pct_completion_scale": operational.scale.max()
                    if len(operational)
                    else np.nan,
                    "exploratory_max_net_scale": maxnet.scale,
                    "exploratory_max_net": maxnet.net_pnl,
                    "exploratory_max_sharpe_scale": maxsharpe.scale,
                    "conditional_positive_lower_ci_exists": bool(
                        (valid.mean_daily_ci_low > 0).any()
                    ),
                    "independently_justified_allocation": 0.0,
                    "reason": "No unseen evaluation; no independently confirmed positive expectancy; model maxima are not capacity estimates.",
                }
            )
            for prior, current in zip(g.iloc[:-1].itertuples(), g.iloc[1:].itertuples()):
                marginal.append(
                    {
                        "method": method,
                        "scenario": label,
                        "from_scale": prior.scale,
                        "to_scale": current.scale,
                        "additional_allocated_capital": current.allocated_capital
                        - prior.allocated_capital,
                        "additional_net_pnl": current.net_pnl - prior.net_pnl,
                        "marginal_net_per_added_dollar": (current.net_pnl - prior.net_pnl)
                        / (current.allocated_capital - prior.allocated_capital),
                    }
                )
    pd.DataFrame(rows).to_csv(ROOT / "tables/capital_frontier.csv", index=False)
    pd.DataFrame(marginal).to_csv(ROOT / "tables/marginal_capacity.csv", index=False)
    all_daily = pd.read_csv(ROOT / "private/noimpact_daily.csv")
    concentration = []
    for (method, scale), g in all_daily.groupby(["method", "scale"]):
        positive = g.loc[g.net_pnl > 0, "net_pnl"].sort_values(ascending=False)
        concentration.append(
            {
                "method": method,
                "scale": scale,
                "net_pnl": g.net_pnl.sum(),
                "top_one_positive": positive.head(1).sum(),
                "top_five_positive": positive.head(5).sum(),
                "net_excluding_best_five": g.net_pnl.sum() - positive.head(5).sum(),
                "top_five_share_of_winning_pnl": positive.head(5).sum() / positive.sum()
                if positive.sum() > 0
                else np.nan,
            }
        )
    pd.DataFrame(concentration).to_csv(ROOT / "tables/concentration.csv", index=False)


def main():
    matched_ioc()
    execution_diagnostics()
    capital_frontier()
    print(
        "Matched accounting, participation, fees, binding constraints and capital frontiers complete."
    )


if __name__ == "__main__":
    main()
