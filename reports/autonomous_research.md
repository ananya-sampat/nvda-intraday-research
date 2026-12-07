# From cross-stock signals to opening-range confirmation

## Research question and outcome
The earlier CRWV studies raised a question: could a longer intraday horizon allow a price signal to survive the spread and other execution costs? I explored opening price discovery, momentum, reversal and liquidity-based hypotheses in both equities. The strongest selected pooled candidate was **NVDA_orb15_acceptance_risk25**, a one-minute acceptance filter on a 15-minute NVDA opening-range breakout, with $25 position-risk budget. It earned **$131.52 net** on **73 trades** over all 126 reused April–September 2026 sessions at 500 ms IOC, daily-close Sharpe **1.55**, maximum daily-close drawdown **-0.299%**, on a fixed $25,000 capital denominator. These are exploratory, adaptively selected results, not a profitable-strategy discovery.

The 95% five-session block-bootstrap interval for its mean daily net is **[$-0.44, $2.57]**, including zero. Its pooled positive net hides a negative June and August. Reused August–September net is positive in base IOC cases but becomes negative under doubled explicit costs. These results motivate further evaluation of the fixed rule rather than live deployment. The subsequent historical replay is described in the [later evaluation](FINAL_HOLDOUT_EVALUATION.md).

## Experimental design and data
The experiments use the existing licensed Nasdaq MBP-1 cache for both equities. Earlier source code, data preparation records and negative MBO queue results were retained. The order-book data are venue-specific, and no passive-fill inference is made from MBP-1.

Three hypothesis waves screened **37 signal configurations (including two drift baselines)**. Four/six shortlisted diagnostics per wave were evaluated with event-level IOC replay. Six additional capacity configurations replayed three rules at $10/$25 risk across all 126 sessions. These six are sizing/confirmation replays, not six independent alpha families. Failed configurations and engineering errors remain archived. The experiment runner executes checkpointed stages with two workers and a 20-minute budget. This automated search procedure and its stage records are retained for reproducibility.

April–July 2026 are development; August–September are **reused exploratory validation**; October–November are **previously examined history** and were not used for new strategy selection/replay here. No period is called a pristine holdout. The actual parameter search history predates this exploratory stage, so new statistical adjustments cannot erase that snooping.

## Why earlier work failed
The inherited studies tested lead–lag/order-flow Ridge, short liquidity reversal, simulated-path selection, passive MBO entry, dislocation, cointegration and continuation. They lacked reliable net edge, adequate fills, stable equilibrium or robust execution. The previous +$37.83 continuation result failed arrival-state IOC; it depended on which trades received a quote within a waiting window. This continuation uses **backward-as-of arrival-state IOC exclusively** in full replay, never a favorable future quote-wait window. Inherited aggregate experiment records are imported separately, with source paths rather than invented missing parameters.

## How the hypotheses evolved
The first wave focused on whether opening price discovery persisted over a sufficiently long horizon to survive costs. It tested opening discovery/failure, first-half-hour versus closing momentum/reversal, compression breakouts and aggressive-flow absorption in each stock. Session-level horizons reduce dependence on recovering one tick after paying the spread. The second wave examined potential confirmation variables: relative opening volume, sector confirmation, opening aggressive flow and one-minute acceptance. The third wave broadened the comparison to opening continuation/pullbacks, midday inventory reversal, whole-day closing reversal, cross-stock opening catch-up and no-information long baselines. All thresholds were written to run configuration before that wave's computation; later waves were informed by earlier results and are explicitly adaptive.

Screening crosses sampled BBO at a fixed 1-second arrival, without future-update waiting. Screen results are screening estimates, not substitutes for exact event replay. Final diagnostics rebuild quotes from normalized MBP-1 events with the original IOC function. One position and at most one entry intent per day prevent overlapping outcome proliferation. $10/$25 risk variants retain the same exposure cap, stop/target and price/cost assumptions. No rule's gross directional token is represented as a calibrated expected return.

## Selected opening-range rule
1. Use exact minute endpoints with valid target quotes no older than 2 seconds. Observe 09:31 through 09:45 New York quotes for the opening range; incomplete opening anchors cause abstention.
2. Find the first minute-end close outside that range by 11:30, provided the range is at least 10bp. At the next minute endpoint, enter only if price remains outside the same boundary. No searching for a later favorable quote after an IOC reject.
3. Enter in breakout direction using the Nasdaq ask for buys/bid for sells at modeled arrival; one entry intent per session. Signal availability follows the inherited later-of-exchange/receive clock.
4. Use the minimum of 75 shares, $10,000 exposure, $25 volatility-adjusted risk and 25% displayed decision depth, then verify full-size arrival depth. Stop 80bp, target 160bp, maximum hold 1,800 seconds, liquidation cutoff 90 seconds before the final cached decision timestamp (91 seconds before exchange close), daily loss cutoff $125. Exits retry a persistent liquidation intention if necessary; unresolved inventory invalidates net results.
5. Base costs: $0.008/share/leg with $0.35 minimum/order, 1bp adverse slippage/leg, crossed venue spread, 10% annualized short borrow prorated by actual holding time. Doubled-cost stress doubles commission/minimum and adverse slippage. These are explicit modeled assumptions, not a claim about a known broker schedule or historical short locates. No midpoint fill or consolidated-liquidity assumption.

The $25 and $10 sizing variants share 73 completed trades; 11 additional trades appear only at $10 risk. Larger size changes depth rejection and exit paths, so pooled improvement is not solely fee amortization. The $25 experiment was adaptive and is not evidence of a newly confirmed edge.

## Comparative results across candidate rules
Development numbers from the first three waves are cheap screens; capacity development numbers are full event replay. All evaluation numbers below are event replay. No row is independently validated. Confidence intervals refer to mean daily validation net, including flat sessions; P&L columns are totals in USD.

| candidate | development_net | validation_net | validation_trades | double_cost_net | ci_daily_low | ci_daily_high |
| --- | --- | --- | --- | --- | --- | --- |
| NVDA_orb15_acceptance_risk25 | 113.856 | 17.665 | 27 | -11.828 | -1.456 | 3.230 |
| NVDA_opening_breakout_15_risk25 | 96.320 | -14.477 | 31 | -48.064 | -2.510 | 2.125 |
| NVDA_orb15_acceptance | 33.806 | -21.275 | 30 | -47.795 | -1.468 | 0.847 |
| NVDA_orb15_relative_volume | 31.899 | -4.339 | 17 | -19.071 | -0.804 | 0.419 |
| NVDA_compression_breakout | 29.254 | -53.383 | 38 | -88.151 | -2.659 | -0.129 |
| NVDA_orb15_acceptance_risk10 | 25.850 | -21.275 | 30 | -47.795 | -1.468 | 0.847 |
| CRWV_flow_absorption | 11.028 | -19.702 | 14 | -31.419 | -1.518 | 0.390 |
| NVDA_orb15_auction_pressure | 6.662 | 0.951 | 16 | -13.169 | -1.026 | 1.155 |
| NVDA_opening_breakout_15_risk10 | 4.132 | 5.843 | 36 | -25.904 | -1.154 | 1.612 |
| NVDA_opening_breakout_15 | 2.854 | 5.843 | 36 | -25.904 | -1.154 | 1.612 |
| NVDA_orb15_market_confirmation | -24.672 | -1.362 | 11 | -11.106 | -0.927 | 1.076 |
| NVDA_early_momentum_60 | -30.534 | -13.320 | 31 | -39.491 | -1.328 | 0.728 |
| CRWV_opening_pullback | -30.686 | 6.751 | 6 | 2.104 | -0.437 | 0.993 |
| CRWV_late_momentum | -34.229 | -29.302 | 12 | -40.016 | -1.446 | 0.021 |
| NVDA_early_momentum_30_risk25 | -34.750 | 78.794 | 27 | 48.275 | 0.443 | 3.182 |
| NVDA_early_momentum_30 | -46.492 | 19.694 | 31 | -7.897 | -0.448 | 1.316 |
| CRWV_baseline_long30 | -54.014 | -25.251 | 11 | -33.771 | -1.371 | -0.057 |
| NVDA_early_momentum_30_risk10 | -63.582 | 19.694 | 31 | -7.897 | -0.448 | 1.316 |
| CRWV_midday_reversal | -82.454 | -27.825 | 25 | -48.389 | -1.629 | 0.621 |
| NVDA_baseline_long30 | -97.336 | -56.812 | 36 | -88.854 | -3.083 | -0.112 |

The machine-readable registry retains every screen result, scenario, trade count, Sharpe/drawdown, cost model, parameters and rejection/advancement reason. `all_experiments_selection_adjustment.csv` uses a joint centered five-day max-statistic bootstrap over this continuation's 43 development portfolios; the tests are descriptive and cannot account for unrecorded historical search. Dependence is resampled jointly by date rather than treating trades as IID. No candidate is promoted based on a raw unadjusted best p-value.

## Execution sensitivity of the selected rule
Pooled April–September 2026:

| scenario | trades | gross_pnl | net_pnl | fees | spread_cost | slippage | sharpe | max_drawdown | ci_daily_low | ci_daily_high |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| double_cost | 73 | 225.705 | 52.528 | 102.200 | 14.835 | 55.785 | 0.622 | -0.003 | -1.068 | 1.921 |
| ioc_1000ms | 72 | 224.110 | 130.160 | 50.400 | 15.150 | 28.079 | 1.525 | -0.002 | -0.450 | 2.762 |
| ioc_100ms | 76 | 277.530 | 178.858 | 53.200 | 15.520 | 29.600 | 1.986 | -0.003 | -0.141 | 3.326 |
| ioc_500ms | 73 | 225.705 | 131.521 | 51.100 | 14.835 | 27.893 | 1.553 | -0.003 | -0.444 | 2.567 |

Development and reused validation kept separate:

| period | scenario | trades | net_pnl | ci_daily_low | ci_daily_high |
| --- | --- | --- | --- | --- | --- |
| development | ioc_100ms | 48 | 157.691 | -0.058 | 3.730 |
| development | ioc_500ms | 46 | 113.856 | -0.795 | 3.045 |
| development | ioc_1000ms | 48 | 116.449 | -0.385 | 2.998 |
| development | double_cost | 46 | 64.356 | -1.401 | 2.401 |
| reused_validation | ioc_100ms | 28 | 21.167 | -2.538 | 5.011 |
| reused_validation | ioc_500ms | 27 | 17.665 | -1.456 | 3.230 |
| reused_validation | ioc_1000ms | 24 | 13.711 | -2.761 | 4.572 |
| reused_validation | double_cost | 27 | -11.828 | -2.215 | 2.511 |

The pooled gross column is a midpoint-reference *accounting benchmark*, never a fill price. Net is from crossed executable quotes minus explicit costs. Fees and small displayed-depth-constrained positions materially reduce expectancy. The screened NVDA compression profit failed reused validation; relative-volume and cross-stock confirmation did not reliably improve the first breakout. Opening-acceptance sizing produced a positive pooled result, but instability across months and negative validation cost stress prevent advancement. Lower-latency or increased size alone is not an alpha explanation.

## Statistical and practical limitations
Confidence intervals include zero; all inference is exploratory. Stage selection, earlier extensive reuse, dependent variants and limited sessions create data-snooping risk. Sharpe is annualized from daily P&L over a short sample and daily-close drawdown understates potential intraday path risk. Independent forward evidence is absent. Nasdaq venue BBO is not NBBO; full-size displayed quotes do not prove a live router could capture liquidity. Impact, short locates, funding access and broker-specific fees remain unverified. Quotes/coverage were prepared by the existing pipeline; no new independent corporate-action feed was obtained. No new MBO queue-fill edge, option-market information or machine-learning improvement is claimed. Thin labels and weak net mechanism evidence do not justify adding a complex model.

## Figures and supporting evidence

The current publication includes [equity and drawdown](../results/figures/04_equity_drawdown.png), [latency sensitivity](../results/figures/09_latency.png), [cost attribution](../results/figures/08_cost_attribution.png) and the [research funnel](../results/figures/12_research_funnel.png). The [historical experiment registry](../results/autonomous-summary/) retains the machine-readable candidate comparisons; older private figures are not included in the public checkout.

## Reproduce the exploratory search
`PYTHONPATH=src python scripts/run_research_loop.py --budget-seconds 1200 --workers 2` runs bounded checkpointed stages and builds this report. See the [reproduction guide](../REPRODUCIBILITY.md) for the cached-data environment. Run exploratory search in a separate checkout; it can regenerate historical outputs. Use `scripts/run_paper_candidate.py` for the frozen candidate; it refuses date ranges at or before the prior-history frontier in forward mode. A diagnostic historical replay must be explicitly labeled. New sessions must be supplied through the existing licensed-data preparation workflow; no additional paid data are requested. There is no live order submission.

## Literature and interpretation
- [Cont, Kukanov & Stoikov: Price Impact of Order Book Events](https://arxiv.org/abs/1011.6402): motivates order-flow/depth mechanisms; explanatory impact is not executable profit.
- [Gould & Bonart: Queue Imbalance as a One-Tick-Ahead Predictor](https://arxiv.org/abs/1512.03492): short-horizon predictability need not pay crossing costs; MBP-1 cannot validate a passive queue.
- [Gao, Han, Li & Zhou: Market Intraday Momentum](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2440866): motivates closing momentum; this study's same-day opening-return adaptation is not an exact replication of their overnight-inclusive market return.
- [Holmberg, Lönnbark & Lundström: Assessing Intraday Opening Range Breakouts](https://doi.org/10.1016/j.frl.2012.09.001): motivates opening price discovery; findings do not transfer automatically to these stocks or this cost model.
- [Bailey & López de Prado: Deflated Sharpe Ratio](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) and [Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf): motivate accounting for the search rather than advertising the largest realized Sharpe. A deflated Sharpe/PBO estimate is not asserted here because the full earlier search count is unknown.

**Conclusion:** the opening-range confirmation rule is a candidate for further research. The data support positive *selected historical net P&L* for some configurations, but not a reliable profitable trading strategy. Preserve the freeze and obtain genuinely new forward outcomes before considering deployment.
