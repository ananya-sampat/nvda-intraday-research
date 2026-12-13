"""Capacity accounting, causal impact overlays, dependence-aware uncertainty and registry."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_hft.backtest.metrics import block_interval
from ai_hft.institutional.data import CONFIG, ROOT, digest, load_config, paths_for
from ai_hft.institutional.impact import impact_cost


def load_ioc() -> pd.DataFrame:
    daily = pd.read_csv(ROOT / "private/ioc_daily.csv")
    trades = pd.read_csv(ROOT / "private/ioc_trades.csv")
    measures = [
        "gross_pnl",
        "fill_gross_pnl",
        "fees",
        "spread_cost",
        "slippage",
        "borrow_cost",
        "entry_notional",
        "turnover",
        "holding_seconds",
        "side",
    ]
    daily = daily.merge(
        trades[["date", "scale", *measures]],
        on=["date", "scale"],
        how="left",
        validate="one_to_one",
    )
    daily[measures] = daily[measures].fillna(0.0)
    daily["direction"] = daily["side"]
    daily["peak_notional"] = daily.entry_notional
    daily["mean_deployed_notional"] = 0.0
    daily["intraday_mark_drawdown"] = np.nan
    daily["minimum_mark_pnl"] = np.nan
    daily["entry_duration_seconds"] = daily["exit_duration_seconds"] = 0.0
    daily["entry_children"] = daily["exit_children"] = daily.completed_trades
    daily["unique_submitted_shares"] = daily.submitted_shares
    daily["entry_rejections"] = daily.entry_order_rejected
    daily["exit_rejections"] = daily.exit_order_rejected
    daily["impact_cost"] = 0.0
    # Mark observed intraday inventory using actual cached quote marks; no fills are changed.
    paths = paths_for(load_config())
    for day, indices in daily.groupby("date").groups.items():
        f = pd.read_parquet(paths[day], columns=["nvda_mid", "nvda_bid", "nvda_ask"])
        ns = f.index.as_unit("ns").asi8
        daytrades = trades[trades.date.eq(day)].set_index("scale")
        for index in indices:
            scale = daily.loc[index, "scale"]
            capital = daily.loc[index, "allocated_capital"]
            if scale not in daytrades.index:
                continue
            t = daytrades.loc[scale]
            holding = (ns >= t.fill_ns) & (ns < t.exit_fill_ns)
            mid = f.nvda_mid.to_numpy()[holding]
            daily.loc[index, "mean_deployed_notional"] = np.nansum(mid) * t.shares / len(f)
            daily.loc[index, "peak_notional"] = max(
                t.shares * np.nanmax(mid) if len(mid) else 0, t.shares * t.price
            )
            liquidation = f["nvda_bid" if t.side > 0 else "nvda_ask"].to_numpy()[holding]
            mark = t.side * t.shares * (liquidation - t.price) - t.fee
            if t.side < 0:
                mark -= (
                    t.shares * t.price * 0.1 * ((ns[holding] - t.fill_ns) / 1e9) / (365.25 * 86400)
                )
            mark = np.r_[0, mark[np.isfinite(mark)], t.net_pnl]
            eq = capital + mark
            daily.loc[index, "intraday_mark_drawdown"] = (eq / np.maximum.accumulate(eq) - 1).min()
            daily.loc[index, "minimum_mark_pnl"] = mark.min()
    return daily


def summarize(rows: pd.DataFrame) -> dict:
    pnl = rows.net_pnl.to_numpy(float)
    complete = np.isfinite(pnl).all() and rows.unresolved_shares.eq(0).all()
    active = rows[rows.executed_shares.gt(0)]
    closed = rows[rows.completed_trades.gt(0)]
    capital = float(rows.allocated_capital.iloc[0])
    net = float(pnl.sum()) if complete else np.nan
    eq = capital + np.r_[0, pnl.cumsum()] if complete else np.array([np.nan])
    std = np.std(pnl, ddof=1)
    wins = closed.loc[closed.net_pnl.gt(0), "net_pnl"]
    losses = closed.loc[closed.net_pnl.lt(0), "net_pnl"]
    quantity = active.executed_shares
    desired = float(rows.desired_shares.sum())
    exe = float(rows.executed_shares.sum())
    lo, hi = block_interval(pnl, seed=20261211)
    mean_notional = float(active.entry_notional.mean()) if len(active) else 0.0
    result = {
        "sessions": len(rows),
        "trades": int(rows.completed_trades.sum()),
        "no_trade_sessions": int(rows.executed_shares.eq(0).sum()),
        "unresolved_sessions": int(rows.unresolved_shares.ne(0).sum()),
        "allocated_capital": capital,
        "net_pnl": net,
        "net_return": net / capital,
        "daily_sharpe": np.sqrt(252) * np.mean(pnl) / std if complete and std > 0 else np.nan,
        "daily_max_drawdown": float(np.min(eq / np.maximum.accumulate(eq) - 1))
        if complete
        else np.nan,
        "intraday_max_drawdown": rows.intraday_mark_drawdown.min(),
        "minimum_intraday_mark_pnl": rows.minimum_mark_pnl.min(),
        "mean_daily_ci_low": lo,
        "mean_daily_ci_high": hi,
        "average_net_per_trade": net / len(closed) if len(closed) and complete else np.nan,
        "win_rate": len(wins) / len(closed) if len(closed) else np.nan,
        "profit_factor": wins.sum() / abs(losses.sum()) if len(losses) else np.nan,
        "desired_shares": desired,
        "submitted_share_attempts": rows.submitted_shares.sum(),
        "unique_submitted_shares": rows.unique_submitted_shares.sum(),
        "executed_entry_shares": exe,
        "unfilled_target_shares": rows.unfilled_target_shares.sum(),
        "quantity_completion": exe / desired if desired else np.nan,
        "target_completion_sessions": int(
            ((rows.executed_shares == rows.desired_shares) & rows.desired_shares.gt(0)).sum()
        ),
        "liquidation_completion": 1 - rows.unresolved_shares.abs().sum() / exe if exe else np.nan,
        "mean_shares": quantity.mean(),
        "median_shares": quantity.median(),
        "p90_shares": quantity.quantile(0.9),
        "max_shares": quantity.max(),
        "mean_entry_notional": mean_notional,
        "median_entry_notional": active.entry_notional.median(),
        "peak_notional": rows.peak_notional.max(),
        "mean_deployed_notional": rows.mean_deployed_notional.mean(),
        "capital_utilization": rows.mean_deployed_notional.mean() / capital,
        "return_on_mean_entry_notional": net / mean_notional
        if mean_notional and complete
        else np.nan,
        "entry_rejections": rows.entry_rejections.sum(),
        "exit_rejections": rows.exit_rejections.sum(),
        "mean_entry_span_seconds": active.entry_duration_seconds.mean(),
        "mean_exit_span_seconds": active.exit_duration_seconds.mean(),
        "mean_holding_seconds": active.holding_seconds.mean(),
        "entry_children": rows.entry_children.sum(),
        "exit_children": rows.exit_children.sum(),
    }
    for name in [
        "gross_pnl",
        "fill_gross_pnl",
        "spread_cost",
        "slippage",
        "fees",
        "borrow_cost",
        "impact_cost",
        "turnover",
        "opportunity_cost",
        "delay_path_shortfall",
        "implementation_shortfall",
    ]:
        result[name] = rows[name].sum(min_count=1) if name in rows else np.nan
    result["impact_adjusted_fill_gross_pnl"] = result["fill_gross_pnl"] - result["impact_cost"]
    result["total_modeled_cost"] = sum(
        result[n] for n in ["spread_cost", "slippage", "fees", "borrow_cost", "impact_cost"]
    )
    result["cost_bps_roundtrip_turnover"] = (
        result["total_modeled_cost"] / result["turnover"] * 10000 if result["turnover"] else np.nan
    )
    result["cost_bps_entry_notional"] = (
        result["total_modeled_cost"] / active.entry_notional.sum() * 10000
        if len(active)
        else np.nan
    )
    return result


def periods(frame: pd.DataFrame):
    yield "all", frame
    yield "apr_sep", frame[frame.date < "2026-10-01"]
    yield "oct_nov", frame[frame.date >= "2026-10-01"]


def scenario_metrics(daily: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for key, group in daily.groupby(
        ["method", "scale", "impact_model", "impact_y", "sample"], dropna=False
    ):
        for period, part in periods(group.sort_values("date")):
            if part.empty:
                continue
            rows.append(
                dict(
                    zip(
                        ["method", "scale", "impact_model", "impact_y", "sample"], key, strict=True
                    ),
                    period=period,
                    **summarize(part),
                )
            )
    return pd.DataFrame(rows)


def build():
    config = load_config()
    tables = ROOT / "tables"
    tables.mkdir(exist_ok=True)
    ioc = load_ioc()
    parents = pd.read_csv(ROOT / "private/parent_daily.csv")
    if (ROOT / "private/followup_daily.csv").exists():
        parents = pd.concat(
            [parents, pd.read_csv(ROOT / "private/followup_daily.csv")], ignore_index=True
        )
    if (ROOT / "private/visibility_daily.csv").exists():
        parents = pd.concat(
            [parents, pd.read_csv(ROOT / "private/visibility_daily.csv")], ignore_index=True
        )
    parents["impact_cost"] = 0.0
    base = pd.concat([ioc, parents], ignore_index=True, sort=False).sort_values(
        ["method", "scale", "date"]
    )
    base["impact_model"] = "none"
    base["impact_y"] = 0.0
    base["sample"] = "all_sessions"
    noimpact_metrics = scenario_metrics(base)
    noimpact_metrics.to_csv(tables / "capacity_no_additional_impact.csv", index=False)
    base.to_csv(ROOT / "private/noimpact_daily.csv", index=False)
    forecast = pd.read_csv(ROOT / "private/lagged_forecasts.csv")
    observed = base.merge(forecast, on="date", how="left", validate="many_to_one")
    variants = []
    variant_rows = []
    # Zero impact on the SAME common-date subset is necessary for valid cost comparisons.
    common = observed[
        observed.venue_volume_forecast.notna() & observed.daily_rv_forecast.notna()
    ].copy()
    ref = common.copy()
    ref["impact_model"] = "common_zero"
    ref["sample"] = "lagged_history_common"
    variants.append(ref)
    all_ioc_trades = pd.read_csv(ROOT / "private/ioc_trades.csv")
    for day, group in common.groupby("date"):
        parent_fills = pd.read_parquet(ROOT / "private/parent_checkpoints" / f"{day}.parquet")
        extra = ROOT / "private/followup_checkpoints" / f"{day}.parquet"
        if extra.exists():
            parent_fills = pd.concat([parent_fills, pd.read_parquet(extra)], ignore_index=True)
        strict = ROOT / "private/visibility_checkpoints" / f"{day}.parquet"
        if strict.exists():
            parent_fills = pd.concat([parent_fills, pd.read_parquet(strict)], ignore_index=True)
        day_ioc = all_ioc_trades[all_ioc_trades.date.eq(day)]
        for row in group.itertuples(index=False):
            if row.method == "frozen_ioc":
                t = day_ioc[day_ioc.scale.eq(row.scale)]
                fills = []
                if len(t):
                    t = t.iloc[0]
                    exitmid = t.quote_mid + t.gross_pnl / (t.side * t.shares)
                    fills = [
                        {
                            "leg": "entry",
                            "fill_ns": t.fill_ns,
                            "shares": t.shares,
                            "mid": t.quote_mid,
                        },
                        {
                            "leg": "exit",
                            "fill_ns": t.exit_fill_ns,
                            "shares": t.shares,
                            "mid": exitmid,
                        },
                    ]
                fills = pd.DataFrame(fills, columns=["leg", "fill_ns", "shares", "mid"])
            else:
                fills = parent_fills[
                    parent_fills.method.eq(row.method) & parent_fills.scale.eq(row.scale)
                ]
            for model in config["impact_models"]:
                for y in config["impact_coefficients"]:
                    if y == 0:
                        continue
                    charge = (
                        impact_cost(
                            fills, row.daily_rv_forecast, row.venue_volume_forecast, y, model
                        )
                        if len(fills)
                        else 0.0
                    )
                    changed = dict(row._asdict())
                    changed["impact_cost"] = charge
                    changed["net_pnl"] = row.net_pnl - charge
                    if "implementation_shortfall" in changed and np.isfinite(
                        changed["implementation_shortfall"]
                    ):
                        changed["implementation_shortfall"] += charge
                    changed.update(impact_model=model, impact_y=y, sample="lagged_history_common")
                    changed["intraday_mark_drawdown"] = np.nan
                    changed["minimum_mark_pnl"] = np.nan
                    variant_rows.append(changed)
    stressed = pd.concat([*variants, pd.DataFrame(variant_rows)], ignore_index=True)
    stressed.to_csv(ROOT / "private/impact_daily.csv", index=False)
    impacted = scenario_metrics(stressed)
    impacted.to_csv(tables / "impact_sensitivity.csv", index=False)
    monthly = (
        base.assign(month=base.date.str[:7])
        .groupby(["method", "scale", "month"])
        .agg(
            sessions=("date", "size"),
            net_pnl=("net_pnl", lambda x: x.sum(min_count=len(x))),
            trades=("completed_trades", "sum"),
            desired_shares=("desired_shares", "sum"),
            executed_shares=("executed_shares", "sum"),
        )
        .reset_index()
    )
    monthly.to_csv(tables / "monthly.csv", index=False)
    base.groupby(["method", "scale", "direction"]).agg(
        trades=("completed_trades", "sum"),
        net_pnl=("net_pnl", "sum"),
        entry_shares=("executed_shares", "sum"),
    ).reset_index().to_csv(tables / "direction.csv", index=False)
    thresholds = forecast[forecast.date < "2026-08-01"][
        ["venue_volume_forecast", "daily_rv_forecast"]
    ].median()
    regime = observed.copy()
    regime["volume_regime"] = np.where(
        regime.venue_volume_forecast >= thresholds.venue_volume_forecast, "high", "low"
    )
    regime["volatility_regime"] = np.where(
        regime.daily_rv_forecast >= thresholds.daily_rv_forecast, "high", "low"
    )
    regime = regime[regime.venue_volume_forecast.notna()]
    regime.groupby(["method", "scale", "volume_regime", "volatility_regime"]).agg(
        sessions=("date", "size"), net_pnl=("net_pnl", "sum"), trades=("completed_trades", "sum")
    ).reset_index().to_csv(tables / "regimes.csv", index=False)
    allocation = []
    original = noimpact_metrics[
        noimpact_metrics.method.eq("frozen_ioc")
        & noimpact_metrics.scale.eq(1)
        & noimpact_metrics.period.eq("all")
    ].iloc[0]
    for scale in config["scales"]:
        allocation.append(
            {
                "scale": scale,
                "allocated_capital": 25000 * scale,
                "unchanged_trade_net_pnl": original.net_pnl,
                "return_on_allocated": original.net_pnl / (25000 * scale),
                "mean_entry_notional": original.mean_entry_notional,
            }
        )
    pd.DataFrame(allocation).to_csv(tables / "allocation_only.csv", index=False)
    hurdle = []
    for row in noimpact_metrics.query("period == 'all'").itertuples():
        for rate in [0.0, 0.03, 0.05]:
            hurdle.append(
                {
                    "method": row.method,
                    "scale": row.scale,
                    "capital_hurdle_annual": rate,
                    "net_before_hurdle": row.net_pnl,
                    "allocated_capital": row.allocated_capital,
                    "hurdle_dollars": row.allocated_capital * rate * row.sessions / 252,
                    "surplus_after_hurdle": row.net_pnl
                    - row.allocated_capital * rate * row.sessions / 252,
                }
            )
    pd.DataFrame(hurdle).to_csv(tables / "capital_hurdles.csv", index=False)
    from ai_hft.institutional.followup import SPECS

    policy_definitions = {p["name"]: p for p in [*config["entry_policies"], *SPECS]}
    policy_definitions.update(
        {
            "front300_childfees_decisionbound": {
                "schedule": "frontloaded",
                "entry_seconds": 300,
                "fee_mode": "child",
                "decision_depth_bound": True,
            },
            "pov180_parentfees_decisionbound": {
                "schedule": "pov",
                "entry_seconds": 180,
                "fee_mode": "parent",
                "decision_depth_bound": True,
            },
            "frozen_ioc": {
                "schedule": "single_full_order_ioc",
                "depth_fraction": 0.25,
                "partial_fills": False,
            },
        }
    )
    registry = []
    for table, stage in [
        (noimpact_metrics, "execution_no_added_impact"),
        (impacted, "impact_scenario"),
    ]:
        for key, g in table.groupby(["method", "scale", "impact_model", "impact_y", "sample"]):
            allrow = g[g.period.eq("all")].iloc[0]
            registry.append(
                {
                    "experiment_id": "/".join(map(str, key)),
                    "hypothesis": "Visible liquidity, fragmentation costs and delay limit institutional scaling; impact is uncalibrated scenario risk.",
                    "stage": stage,
                    "method": key[0],
                    "parameters": {"scale": key[1], "impact_model": key[2], "impact_y": key[3]},
                    "signal_configuration": config["original"]["strategy"],
                    "risk_configuration_at_scale_one": config["original"]["risk"],
                    "execution_configuration": config["original"]["execution"],
                    "execution_policy": policy_definitions[key[0]],
                    "participation_of_observed_venue_volume": config["venue_volume_pov"],
                    "provenance": {
                        "research_config_sha256": digest(CONFIG),
                        "parent_engine_sha256": digest(
                            Path("src/ai_hft/institutional/execution.py")
                        ),
                    },
                    "sample": key[4],
                    "date_range": [config["start"], config["end"]],
                    "periods": g.replace({np.nan: None}).to_dict("records"),
                    "inference_status": "exploratory_all_history_reused",
                    "execution": "500ms IOC children, no repeated unchanged liquidity; frozen IOC separately exact",
                    "decision": "invalid_unresolved"
                    if allrow.unresolved_sessions
                    else "no_independent_positive_expectancy"
                    if not (allrow.mean_daily_ci_low > 0)
                    else "positive_conditional_interval_not_independently_validated",
                    "seed": config["seed"],
                }
            )
    (ROOT / "experiment_registry.jsonl").write_text(
        "\n".join(
            json.dumps(
                r,
                default=lambda v: v.item() if isinstance(v, np.generic) else str(v),
                allow_nan=False,
            )
            for r in registry
        )
        + "\n"
    )
    print(
        "Built no-impact and common-sample impact curves:",
        len(registry),
        "execution/scenario configurations; no alpha search.",
        flush=True,
    )


if __name__ == "__main__":
    build()
