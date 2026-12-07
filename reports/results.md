# Early CRWV order-flow and lead–lag evaluation

This report documents an earlier experiment, before the research shifted to NVDA opening-range confirmation. Its results should not be confused with the current NVDA strategy.

The 60-second CRWV order-flow Ridge with NVDA features lost **$13.24 net** on 10
completed trades across 37 sessions that were held back for this particular early experiment. Gross midpoint P&L was
**−$4.31** and the modeled spread, slippage and commission totaled **$8.93**.
All base-case trades were in November. The strategy also lost money under
the optimistic zero-latency benchmark.

All P&L is in USD. Signals were evaluated on Nasdaq CRWV displayed liquidity.

## Walk-forward validation

The rule candidates were Nvidia lead-lag momentum, CRWV order-flow momentum and CRWV reversion after a liquidity shock. Ridge extensions used the same order-flow gate with and without Nvidia features. The table reports August–September net P&L.

| recipe | double_cost | latency_100 | latency_500 |
| --- | --- | --- | --- |
| lead_lag_120_rule_nvda | 0 | 0 | 0 |
| lead_lag_300_rule_nvda | 0 | 0 | 0 |
| lead_lag_30_rule_nvda | 0 | 0 | 0 |
| lead_lag_60_rule_nvda | 0 | 0 | 0 |
| liquidity_reversion_120_rule_local | 0 | 0 | 0 |
| liquidity_reversion_300_rule_local | 0 | 0 | 0 |
| liquidity_reversion_30_rule_local | 0 | 0 | 0 |
| liquidity_reversion_60_rule_local | 0 | 0 | 0 |
| order_flow_120_rule_local | 0 | 0 | 0 |
| order_flow_300_rule_local | 0 | 0 | 0 |
| order_flow_30_rule_local | 0 | 0 | 0 |
| order_flow_60_ridge_local | 0 | 0 | 0 |
| order_flow_60_ridge_nvda | 0 | -0.6741 | 0 |
| order_flow_60_rule_local | 0 | 0 | 0 |

### Why activity was sparse

In the 42 validation sessions, the order-flow rule produced 77,928 eligible
directional scores. The NVDA Ridge forecast agreed with the rule direction
35,095 times. Four of those predictions cleared the current spread, fee
and slippage estimate and volatility-adaptive safety margin. The CRWV-only
Ridge cleared those conditions twice. The median estimated round-trip cost
before the safety margin was **7.76 basis points** across seconds with a
usable CRWV quote. These thresholds explain why positive conditional
midpoint movements rarely led to executable trades.

On 28,665 common labeled validation forecasts, both Ridge variants had
49.13% direction accuracy on nonzero moves, as the entry gate fixes their
common direction. Against a zero-return forecast, the CRWV-only Ridge had
R² of −0.00100. The NVDA variant had R² of −0.00176 on the same observations.
The paired error comparison provided no evidence of incremental forecasting
value from adding NVDA in this setup.

### Candidate-search adjustment

One-sided max-statistic bootstrap p-values use joint five-session blocks in the base execution case. Candidate ranking uses the trading gate.

| recipe | max_t_pvalue |
| --- | --- |
| lead_lag_120_rule_nvda | 1 |
| lead_lag_300_rule_nvda | 1 |
| lead_lag_30_rule_nvda | 1 |
| lead_lag_60_rule_nvda | 1 |
| liquidity_reversion_120_rule_local | 1 |
| liquidity_reversion_300_rule_local | 1 |
| liquidity_reversion_30_rule_local | 1 |
| liquidity_reversion_60_rule_local | 1 |
| order_flow_120_rule_local | 1 |
| order_flow_300_rule_local | 1 |
| order_flow_30_rule_local | 1 |
| order_flow_60_ridge_local | 1 |
| order_flow_60_ridge_nvda | 1 |
| order_flow_60_rule_local | 1 |

## Frozen strategy

Recipe **order_flow_60_ridge_nvda** was selected from 14 variants. No candidate passed the prespecified validation gate. This recipe was carried forward for diagnostic evaluation.

The gate required both months and both stress cases to be profitable, at
least 30 base-case trades, and full liquidation. The fallback ranked active
candidates with full liquidation ahead of inactive candidates. This was the
only one with a completed validation trade and it lost $0.67.

## Historical evaluation of the frozen CRWV model

October 1 through November 20, 2026. These dates were subsequently part of the broader research history and are not an independent holdout for the later NVDA strategy. The evidence did not establish credible after-cost profitability.

| scenario | sessions | trades | net_pnl | net_return | sharpe | sortino | max_drawdown | profit_factor | win_rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| double_cost | 37 | 1 | 0.3844 | 1.538e-05 | 2.61 | — | 0 | — | 1 |
| large_size | 37 | 10 | -11.8 | -0.0004721 | -3.509 | -3.5 | -0.0004967 | 0.1337 | 0.3 |
| latency_0 | 37 | 12 | -11.49 | -0.0004595 | -5.412 | -5.203 | -0.0004785 | 0.4248 | 0.3333 |
| latency_100 | 37 | 10 | -13.24 | -0.0005296 | -3.797 | -3.77 | -0.0005543 | 0.1209 | 0.3 |
| latency_1000 | 37 | 9 | -7.988 | -0.0003195 | -2.784 | -2.896 | -0.0004039 | 0.2958 | 0.2222 |
| latency_500 | 37 | 9 | -9.98 | -0.0003992 | -4.319 | -4.318 | -0.0004511 | 0.1673 | 0.2222 |
| long_only | 37 | 7 | -8.681 | -0.0003473 | -3.492 | -3.493 | -0.0003473 | 0.09903 | 0.2857 |
| small_size | 37 | 12 | -8.196 | -0.0003278 | -3.529 | -3.492 | -0.0003335 | 0.1217 | 0.25 |

### Base-case economics

The 95% moving-block interval for mean daily P&L was −$1.05 to $0.00. The flat cash benchmark earned $0 in this simulator.

| Metric | Value |
| --- | --- |
| sessions | 37 |
| unresolved_sessions | 0 |
| rejected_orders | 6 |
| trades | 10 |
| net_pnl | -13.24 |
| net_return | -0.0005296 |
| sharpe | -3.797 |
| sortino | -3.77 |
| max_drawdown | -0.0005543 |
| gross_pnl | -4.305 |
| fees | 2.31 |
| spread_cost | 4.315 |
| slippage | 2.31 |
| turnover | 2.31e+04 |
| win_rate | 0.3 |
| profit_factor | 0.1209 |
| average_win | 0.6071 |
| average_loss | -2.152 |
| holding_seconds | 10.1 |

### Conditional midpoint forecasting

| recipe | forecast_count | directional_accuracy | precision_up | recall_up | true_positive | false_positive | false_negative | true_negative | zero_returns | r2_vs_zero |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| order_flow_60_ridge_nvda | 110779 | 0.5002 | 0.4953 | 0.7339 | 39345 | 40094 | 14264 | 15046 | 2030 | 1.92e-05 |

### Month, volatility and time-of-day slices

| period | sessions | trades | net_pnl |
| --- | --- | --- | --- |
| 2026-10 | 22 | 0 | 0 |
| 2026-11 | 15 | 10 | -13.24 |

| group | sessions | net_pnl | trades |
| --- | --- | --- | --- |
| Highest NVDA volatility in November | 3 | -7.391 | — |
| Excluding those sessions | 34 | -5.848 | — |
| regime · High | — | -2.378 | 3 |
| regime · Low | — | -5.312 | 5 |
| regime · Middle | — | -5.549 | 2 |
| time · 14–close | — | -2.378 | 3 |
| time · Open–11 | — | -10.86 | 7 |

The three largest realized NVDA volatility sessions in November define the extraordinary-session sensitivity. This ex-post slice did not affect selection.

## Interpretation

The double-cost case raised the entry gate and completed one trade, for
$0.38 net. It utilized a different set of orders from the base case. The
0, 100, 500 and 1,000 ms cases all lost money. Excluding the three largest
November NVDA volatility sessions still left a base-case loss of $5.85.
With ten base-case trades, annualized ratios and subgroup estimates are
sensitive to individual trades. Final conditional midpoint direction
accuracy was 50.02% and R² against zero was approximately 0.00002.

The simulator conditions on observed Nasdaq top-of-book prices and sizes, with capture-clock timing, finite order timeout, displayed-depth limits, commissions and modeled slippage. Short availability, borrow economics, hidden liquidity, other venues and actual order routing require separate evidence. The moving-block interval is descriptive and does not adjust for the candidate search. Sharpe and Sortino use daily fixed-capital P&L and 252-session annualization.
