# Historical Evaluation of NVDA Opening-Range Breakouts

## 1. Abstract and research objective

The initial April–September evaluation of NVDA's opening-range acceptance strategy produced positive net P&L, but its monthly performance and sensitivity to trading costs raised questions about the stability of the result. This follow-up investigates whether the unchanged rule exhibits similar behavior over the subsequent period from October 1 to November 20, 2026. The evaluation includes all 37 eligible trading sessions, with no changes to the entry, exit, sizing or base execution parameters.

The strategy completed 20 trades and earned \$124.78 net, or 0.499% of the original \$25,000 capital base. Executable gross P&L was \$138.91; fees and borrow totaled \$14.13, while total costs relative to the midpoint accounting reference were \$26.37. Average net P&L per trade was \$6.24, with 17 idle sessions. The annualized daily Sharpe ratio was 4.18 and maximum daily-close drawdown was 0.103%.

Although pooled profitability persisted under doubled fees and slippage, the five-session moving-block bootstrap interval for mean daily P&L was [−\$1.14, \$6.26]. The sample was also previously examined for other trading hypotheses. Thus, the follow-up provides evidence about the behavior of a fixed strategy across historical periods, rather than independent confirmation of a positive expected return.

## 2. Experimental design and strategy freeze

The original configuration and all trading-related source hashes were recorded at **2026-11-23T22:36:52.819005+00:00**, before accessing later-period results. At the time of the freeze, the local research workspace had no committed Git HEAD; content hashes therefore identify the exact implementation used in the original experiment. `frozen_configuration.json` records all strategy, risk, execution and bootstrap settings. There are no fitted model weights: volatility and the range are deterministic within-session historical calculations, not parameters refit across evaluation days.

A fresh replay of all 126 April–September sessions reconciled to the original archive across five cases, with exactly 73 base trades and \$131.5208581783 net. Integer clocks, sides and sizes match exactly; numerical tolerance is 1e-8 dollars (observed discrepancy below 3e-14). The later base result was then saved and hashed at **2026-11-23T22:44:04.618142+00:00**, before running the three diagnostics. The original base outputs remain unchanged. No algorithm or execution bug correction was needed. The new preflight auditor initially treated a DBN `partial` symbology flag as missing market records and stopped before any later trades were simulated. That failed log is preserved at `private/base_preflight_rejection.log`. The auditor was corrected to retain the warning and verify day-effective NVDA mappings plus observed regular-session boundaries instead; no P&L output or trading rule was changed.

## 3. Data coverage and eligibility

Requested dates are October 1–November 20, 2026, inclusive. The XNAS calendar has **37** expected sessions; the purchased source files and prepared caches provide **37**, with missing sessions **[]**. October has 22 sessions and November through the 20th has 15. No session is removed for a loss or exceptional event. Weekends and exchange holidays are not missing market observations.

The workflow verifies source-file existence and byte size against saved preparation metadata, date-effective NVDA symbology, normalized quote validity, exact regular-session one-second grids, and capture/exchange availability clocks. Feature, event and preparation-manifest SHA-256 fingerprints are saved. November source metadata carry `partial` symbol-resolution flags. These are disclosed, not equated with truncated prices: all evaluated dates have full-day NVDA mappings and observed regular-session boundary records, and the per-second quote audit is retained. The exact reason the vendor set the broader flag is not inferred. See [Databento symbology conventions](https://databento.com/docs/conventions/symbology), which define `partial` as partially resolved symbols. Raw DBNs are not re-decoded or altered. These are Nasdaq venue MBP-1 quotes, not consolidated NBBO or broker fills. Licensed detailed outputs remain local and ignored by Git. No additional paid data were requested.

## 4. Methodology

The range is the high–low of fifteen minute-end midpoint observations at 09:31–09:45 New York. It is not the high–low of all trades or quotes during the first 15 minutes. The first eligible fresh breakout after that range and by minute 120 must remain outside the same boundary at the next minute. Failed first confirmation abandons the session; no replacement signal is sought. One entry intent per session, long or short.

Sizing retains the \$25 nominal risk budget, 75-share/\$10,000 limits, historical RMS-minute volatility, and 25% displayed-depth cap. Stop and target remain 80/160bp from the entry-arrival midpoint; holding horizon is 1,800 seconds from fill. The inherited liquidation cutoff is 91 seconds before exchange close. It is preserved, not corrected to a new convention. All sessions must end flat. The budget is not a guaranteed maximum loss.

Base execution uses the last eligible book observable at arrival, a backward as-of join after 500ms. No waiting for future quotes or midpoint fills. Buys cross asks; sells cross bids; maximum quote age is two seconds. Entry liquidity restrictions, risk limits and persistent exit intent are unchanged. Fee is max(\$0.008/share,\$0.35/order), slippage 1bp adverse per leg, and annual short borrow 10% over actual elapsed time. Shorts assume locate availability. The doubled-cost diagnostic doubles fee rate, fee minimum and slippage; it leaves spreads, borrow and strategy unchanged.

## 5. Empirical results

Percentage return is net P&L divided by fixed \$25,000 capital. Sharpe is $\sqrt{252}$ times daily mean divided by daily sample standard deviation, with idle days retained. Drawdown uses daily-close capital plus cumulative P&L, including initial capital. Profit factor divides aggregate positive net trade P&L by absolute aggregate negative trade P&L; undefined ratios are labeled not estimable.

| period | sessions | trades | net_pnl | executable_gross_pnl | total_modeled_costs | net_return | sharpe | max_drawdown | win_rate | profit_factor | average_pnl_per_trade | no_trade_sessions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 37 | 20 | 124.7818 | 138.9128 | 26.3732 | 0.0050 | 4.1817 | -0.0010 | 0.6500 | 2.3509 | 6.2391 | 17 |
| 2026-10 | 22 | 12 | -2.1267 | 6.3632 | 16.6617 | -0.0001 | -0.1407 | -0.0010 | 0.5833 | 0.9719 | -0.1772 | 10 |
| 2026-11 | 15 | 8 | 126.9085 | 132.5496 | 9.7115 | 0.0051 | 9.5848 | -0.0007 | 0.7500 | 8.5748 | 15.8636 | 7 |

![Cumulative net](../results/final_holdout/figures/01_later_equity.png)

*All eligible later sessions, including idle days.*

![Daily outcomes](../results/final_holdout/figures/02_monthly_daily_pnl.png)

*October and November are shown separately; November ends on the requested 20th.*

As in the original period, short trades account for most of the net gain. They contribute \$106.371 across 14 trades, compared with \$18.411 across six long trades. This is a descriptive directional asymmetry rather than evidence that a short-only variant would generalize; no such variant is selected here.

| side | trades | net_pnl | executable_gross_pnl | win_rate | average_pnl | mean_holding_seconds |
| --- | --- | --- | --- | --- | --- | --- |
| -1 | 14 | 106.3710 | 116.3020 | 0.7143 | 7.5979 | 1,388.8571 |
| 1 | 6 | 18.4108 | 22.6108 | 0.5000 | 3.0685 | 1,333.3333 |

![Gross versus net](../results/final_holdout/figures/04_gross_net.png)

*Spread and adverse slippage are already in executable gross; only fees and borrow separate these curves.*

## 6. Execution sensitivity

The follow-up also examines whether profitability survives less favorable execution assumptions. Three prespecified diagnostics vary either explicit costs or arrival latency while holding the trading rule fixed. The results distinguish sensitivity to execution from changes in the underlying signal.

| scenario | sessions | trades | executable_gross_pnl | net_pnl | fees | slippage | sharpe | max_drawdown | mean_ci_low | mean_ci_high |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| double_cost | 37 | 20 | 131.0855 | 102.9546 | 28.0000 | 15.6545 | 3.4839 | -0.0012 | -1.7625 | 5.6756 |
| ioc_1000ms | 37 | 22 | 86.6891 | 71.1509 | 15.4000 | 9.0709 | 2.3408 | -0.0017 | -1.8109 | 4.5151 |
| ioc_100ms | 37 | 22 | 101.1556 | 85.6285 | 15.4000 | 8.7644 | 2.7506 | -0.0017 | -1.8882 | 5.2211 |
| ioc_500ms | 37 | 20 | 138.9128 | 124.7818 | 14.0000 | 7.8272 | 4.1817 | -0.0010 | -1.1403 | 6.2631 |

![Execution sensitivity](../results/final_holdout/figures/05_execution_sensitivity.png)

*All four cases use unchanged strategy parameters. Changing arrival latency can change eligible depth, trade membership and stop/exit paths.*

| scenario | common_trades | base_only_trades | diagnostic_only_trades | common_net_delta | membership_net_delta |
| --- | --- | --- | --- | --- | --- |
| double_cost | 20 | 0 | 0 | -21.8272 | 0.0000 |
| ioc_1000ms | 19 | 1 | 3 | 0.9599 | -54.5908 |
| ioc_100ms | 19 | 1 | 3 | -0.9001 | -38.2532 |

The decomposition reports diagnostic-minus-base P&L for common trades separately from changes in trade membership. This prevents attributing the entire non-monotone latency response to price improvement: different arrival books can admit additional losing trades or change quantities and exits. No quote-wait behavior is introduced.

Doubled fees/slippage net is \$102.95. These diagnostics assess fragility; the best execution scenario is not chosen as a revised strategy. Multiple comparisons and prior research selection prohibit treating the most favorable diagnostic as confirmation.

## 7. Profit concentration and representative trades

The later sample's high Sharpe ratio warrants closer examination because only twenty trades contribute to the result. To assess whether aggregate profitability depends on a small number of unusually favorable outcomes, the following diagnostic recomputes net P&L after removing the largest positive trades. These deletions are diagnostic only; every trade remains in the reported base case.

| top_positive_trades | positive_pnl_removed | net_excluding_top | share_of_gross_winning_pnl |
| --- | --- | --- | --- |
| 1 | 34.6844 | 90.0974 | 0.1597 |
| 3 | 85.9873 | 38.7945 | 0.3960 |
| 5 | 132.5705 | -7.7887 | 0.6105 |

The three largest positive trades contribute **39.6%** of gross winning-trade P&L. Removing them leaves **\$38.79** net. Removing the five largest positive trades leaves **\$-7.79** net; they contribute **61.0%** of all winning-trade P&L. This is a fragility diagnostic rather than an ex-post exclusion rule. One intent per day means trade and active-session concentration coincide. Full idle sessions remain in the daily ledger.

![Concentration](../results/final_holdout/figures/08_profit_concentration.png)

*All trades remain in reported performance; deletion is diagnostic only.*

| date | side | shares | price | exit_price | exit_reason | holding_seconds | net_pnl |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-10-08 | -1 | 13 | 233.9466 | 235.8736 | stop | 834.0000 | -25.7588 |
| 2026-10-13 | 1 | 5 | 226.1826 | 225.1375 | time | 1,801.0000 | -5.9257 |

![Representative sessions](../results/final_holdout/figures/07_representative_trades.png)

*Earliest completed long and short, chosen chronologically. Midpoints are signal marks; plotted entry/exit markers are executable-side prices with modeled slippage. A successful/failed range break alone does not establish an economic cause.*

![Drawdown and trade outcomes](../results/final_holdout/figures/06_drawdown_trades.png)

*Daily-close drawdown understates intraday marked risk. No trade is omitted.*

## 8. Comparison with previously explored April–September

| sample | sessions | trades | trade_sessions_fraction | net_pnl | net_return | sharpe | max_drawdown | daily_pnl_volatility | annualized_fixed_capital_volatility | total_modeled_costs | average_pnl_per_trade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| April–September (examined) | 126 | 73 | 0.5794 | 131.5209 | 0.0053 | 1.5526 | -0.0030 | 10.6726 | 0.0068 | 94.1841 | 1.8017 |
| October–November (frozen historical) | 37 | 20 | 0.5405 | 124.7818 | 0.0050 | 4.1817 | -0.0010 | 12.8024 | 0.0081 | 26.3732 | 6.2391 |

![Period comparison](../results/final_holdout/figures/03_period_comparison.png)

*The same frozen rule across periods of unequal length. A shorter period has greater Sharpe uncertainty; cumulative dollars alone are not a fair measure of expected performance.*

Realized aggregate net profitability carries into the later sample, and all four prespecified pooled execution cases remain positive. It does **not** generalize uniformly by month: October is slightly negative, while November generates more than the entire pooled gain. Average net per trade rises from \$1.80 to \$6.24; active-session frequency changes from 57.9% to 54.1%. The observed Sharpe improves, but 37 later sessions are insufficient to establish a stable expected-return improvement. Higher later daily P&L volatility and the best-trade deletion diagnostic reinforce that caution.

Differences in realized volatility, accepted trade frequency, direction outcomes, displayed capacity and cost burden can change realized P&L without any algorithm change. These are descriptive associations; no post-hoc market-regime story is used to reinterpret losses or retune parameters. April–September already contains losing months and an examined-validation doubled-cost failure.

## 9. Statistical uncertainty and research limitations

A prespecified 10,000-replicate non-circular moving-block bootstrap resamples contiguous daily P&L, including idle days. Primary block length is five sessions; three and ten sessions are sensitivity checks. The total-P&L interval multiplies the bootstrapped daily mean by the observed session count; it is not a forecast guarantee. The interval is conditional on this selected rule and does not correct the overall adaptive strategy search.

| block_sessions | replicates | mean_daily_pnl | mean_ci_low | mean_ci_high | total_ci_low | total_ci_high |
| --- | --- | --- | --- | --- | --- | --- |
| 3 | 10000 | 3.3725 | -1.0428 | 6.8679 | -38.5827 | 254.1118 |
| 5 | 10000 | 3.3725 | -1.1403 | 6.2631 | -42.1911 | 231.7352 |
| 10 | 10000 | 3.3725 | -0.6697 | 5.3696 | -24.7806 | 198.6737 |

Only 37 sessions are available, with relatively few independent blocks. Nonstationarity, clustered large outcomes and asymmetric cost effects limit inference. The bootstrap does not create unseen market regimes. All three prescribed block lengths produce mean-P&L intervals spanning zero. November-only intervals are descriptive, unadjusted month-level results, not an independently selected confirmation. Non-circular blocks also have finite-sample endpoint weighting; large gains near the end emphasize sensitivity to short-sample resampling. No test is optimized for the lowest p-value, no execution case is selected post hoc, and no independently new forward sample is supplied. October–November was previously examined for other hypotheses; the directory name `final_holdout` does not make it pristine for the research program.

## 10. Discussion, conclusion and reproducibility

The later evaluation suggests that the original positive aggregate result was not confined to April–September. However, the apparent improvement in Sharpe is accompanied by substantial concentration: November accounts for more than the entire pooled gain, and removing the five largest winners reverses profitability. The persistence of positive net P&L under the prespecified execution stresses is encouraging, but it addresses only one dimension of robustness. Monthly variation, limited sample size and confidence intervals spanning zero constrain the inference that can be drawn.

Taken together, the results motivate further evaluation of the unchanged strategy rather than another round of optimization on the observed sample. A genuinely unseen forward period would provide a more informative test of whether the apparent continuation effect survives changing market conditions. The present evidence establishes reproducible historical accounting under a specified execution model, not a deployable trading edge.

Reproduction commands and environment are in [REPRODUCIBILITY.md](../REPRODUCIBILITY.md). Use `python scripts/reproduce_holdout.py` for guarded end-to-end reruns; it verifies and preserves the original base-result record instead of resetting its timestamp. The low-level base phase is a fresh-result writer, not an idempotent publication command. `python -m ai_hft.holdout_evaluation --phase base` records the base result; `--phase diagnostics` requires that saved record and cannot change it. `python -m ai_hft.holdout_publication` regenerates this report, comparison tables and figures. The original code/configuration hashes are checked before and after replay. `validation_manifest.json` records run/output fingerprints and checks. Detailed daily/trade ledgers, checkpoints and raw data are not published.

## References and provenance

- [Original final report](FINAL_REPORT.md), unchanged strategy Sections 4–12 and original research-selection discussion.
- [Databento MBP-1 schema](https://databento.com/docs/schemas/mbp-1) and [timestamp conventions](https://databento.com/docs/conventions/common-fields-enums-types).
- Original local Nasdaq ITCH DBN exports and preparation manifests, identified in `coverage.json`. Public reproduction requires an appropriate independent data license.
