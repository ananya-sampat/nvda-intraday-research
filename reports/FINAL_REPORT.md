# Opening-Range Acceptance in NVDA: An Execution-Aware Intraday Trading Study

**Ananya Sampat · Extended technical report · December 2026**

Companion to the [nine-page research paper](FINAL_REPORT.pdf). This extended report retains the detailed methodology and numerical results; both evaluation periods were previously examined.

## 1. Abstract

This study examines whether a breakout from NVDA's initial trading range contains information about subsequent intraday returns that remains useful after execution costs. The investigation grew out of an earlier study of NVIDIA and CoreWeave, in which cross-stock predictive relationships proved insufficiently robust for trading. The final strategy instead uses fifteen minute-end midpoint observations to define the opening range and requires confirmation at the following minute before submitting a directional order. Using Databento Nasdaq TotalView-ITCH records, the strategy was evaluated across 126 regular sessions between April and September 2026 under a causal, venue-specific execution model with 500 ms arrival latency.

The strategy completed 73 round trips and generated net P&L of \$131.52, corresponding to 0.526% of a fixed \$25,000 capital base. The annualized daily Sharpe ratio was 1.55 and maximum daily-close drawdown was 0.299%. However, the five-session moving-block bootstrap yielded a 95% confidence interval of [−\$0.44, \$2.57] for mean daily net P&L. Moreover, profitability in the previously examined August–September validation period reversed when explicit trading costs were doubled. These findings suggest that opening-range confirmation is worth investigating, but do not establish a stable positive expected return. The contribution of the study is an explicit, reproducible treatment of the relationship between signal construction, execution constraints and statistical uncertainty.

## 2. Introduction and motivation

The rapid expansion of AI infrastructure creates an interesting setting for studying information transmission between economically connected equities. NVIDIA supplies the hardware on which much of CoreWeave's computing infrastructure depends, yet the two companies face different financing conditions and firm-specific risks. This motivated the original question of the project: whether price movements in one equity could provide useful information about subsequent movements in the other.

Initial experiments considered cross-stock lead–lag relationships, reversal, factor-adjusted dislocation and cointegration. Although these approaches offered plausible economic motivations, the experiments did not establish sufficiently stable predictive relationships after execution costs. The research therefore shifted toward a more narrowly defined question concerning NVDA itself: whether the direction of a breakout from the opening range, conditional on confirmation one minute later, could support an executable intraday strategy.

The distinction between predicting a price change and profiting from that change is central to the analysis. A midpoint return may indicate a statistical relationship even when the corresponding spread-crossing trade is uneconomic. Accordingly, the study evaluates the signal jointly with latency, displayed liquidity, position sizing and trading costs. It also compares the confirmation rule with a simpler breakout rule, examines the sensitivity of performance to execution assumptions and quantifies uncertainty using a moving-block bootstrap. Because the selected rule emerged from exploratory research on the same historical observations, the results are interpreted as descriptive evidence rather than an independent test of alpha. No additional strategy search or parameter fitting was performed during finalization.

## 3. Related literature and economic rationale

The opening session combines overnight information assimilation, inventory adjustment and substantial trading activity. A break of the initial observed price range may indicate continued price discovery. Requiring the next minute-end price to remain outside the same boundary is intended to distinguish acceptance from a transient boundary crossing. The mechanism is plausible, not identified as causal by this sample. Both upward and downward breaks are traded using symmetric rules.

Opening-range research by [Holmberg, Lönnbark and Lundström](https://doi.org/10.1016/j.frl.2012.09.001) motivates investigating range expansion; it does not establish profitability for these equities, years or execution costs. [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402) connect short-horizon price changes to order-book events and depth, motivating explicit liquidity constraints. The selected rule itself does not fit an order-flow model. Queue-imbalance predictability is also distinct from a tradeable spread-crossing edge; no passive queue fill is inferred from MBP-1.

This is an individual-stock directional strategy. Its P&L can reflect market exposure, sample drift and selection. No factor-neutral or market-neutral alpha interpretation is warranted.

## 4. Data description and processing

The primary input is licensed **Databento XNAS.ITCH, schema MBP-1**, for NVDA and CRWV. MBP-1 contains top-of-book price/size information and event fields; it is not a consolidated NBBO or a full order-level queue. See the [Databento schema documentation](https://databento.com/docs/schemas/mbp-1) and [clock/type conventions](https://databento.com/docs/conventions/common-fields-enums-types). MBO files and earlier queue studies are preserved, but the final strategy uses marketable orders and does not require a new MBO replay.

There are **126 complete expected equity sessions: 84 April–July development sessions and 42 August–September examined-validation sessions**. The existing cache contains one-second feature grids plus normalized per-instrument events. The final workflow verifies exchange-calendar dates, grid monotonicity and duplicates, quote positivity and spread ordering, quote availability at decision time, and two-second quote-age limits. Source feature files and preparation manifests are fingerprinted. The relevant NVDA event partitions contain 383,170,336 records in total. Clock checks use the later of exchange and capture time; invalidations remain in the as-of stream, preventing look-through to an older valid book. No market observations are filled with synthetic prices.

| symbol | sessions | median_quote_coverage | median_daily_volume | median_spread_bps | median_intraday_rv_pct |
| --- | --- | --- | --- | --- | --- |
| CRWV | 126 | 0.931 | 4,847,083.000 | 5.443 | 3.940 |
| NVDA | 126 | 1.000 | 20,023,418.500 | 0.914 | 1.792 |

Coverage fractions refer to valid one-second quote observations. Venue volume is not total consolidated equity volume. Descriptive price indices use the last valid quote in the final session minute; they are **unadjusted quote-price indices, not total-return indices**. Within-session realized variation excludes missing one-second price changes, so incomplete CRWV coverage can understate its measured variation. No independent corporate-action history or consolidated feed is added. The selected strategy is intraday and never holds overnight.

![13_market_overview](../results/figures/13_market_overview.png)

*End-of-session quote indices and traded volume describe Nasdaq venue data, not adjusted total returns or consolidated volume.*

![14_opening_liquidity](../results/figures/14_opening_liquidity.png)

*Intraday profiles are descriptive across sessions; they are not fitted inputs to the frozen strategy.*

The active repository depends on read-only links to the preserved earlier project's licensed data. The raw DBN files are not modified, duplicated or redistributed. Users without the licensed files can read the report and summary outputs and run synthetic software tests; they cannot independently replay the empirical market history until they supply equivalent licensed inputs.

## 5. Methodology: mathematical formulation

Let $m_t=(b_t+a_t)/2$ denote the causally available midpoint at a completed minute endpoint. The frozen opening observation set is **09:31, 09:32, …, 09:45 New York time**. Define

$$
H = \max_{t\in O}m_t,\quad L=\min_{t\in O}m_t,\quad W=10^4\log(H/L).
$$

The rule requires all 15 opening midpoint anchors and $W\ge10$ basis points. **This is the high–low of minute-end midpoint samples, not the high–low of all prints or quotes in the first 15 minutes.** Finalization preserves that archived definition rather than silently replacing it with a conventional trade-OHLC range.

The first eligible completed minute after 09:45 and no later than 11:30 is the breakout time $\tau$. It must have a valid quote no older than two seconds, leave enough scheduled session time for the full hold and liquidation buffer, and satisfy either $m_\tau>H$ or $m_\tau<L$. Direction is $s=+1$ for an upward break and $s=-1$ for a downward break. Acceptance is evaluated once at $t=\tau+60$ seconds:

$$
A_t=\mathbf{1}_{\{s=1,\,m_t>H\}}+\mathbf{1}_{\{s=-1,\,m_t<L\}}.
$$

A valid current quote is again required. If acceptance fails, the day is abandoned: the algorithm does **not** search for a later breakout, repeatedly retry entry, or use the subsequent price path to select the better side. At most one entry intent exists in a session.

For sizing, let $r_j=\log(m_j/m_{j-1})$ on the exact minute grid. The trailing 30-slot estimator is an RMS log-return magnitude, not a demeaned standard deviation:

$$
\widehat\sigma_t=\sqrt{\frac{1}{n_t}\sum_{j\in V_t}r_j^2},\qquad n_t\ge10.
$$

$V_t$ contains the nonmissing returns in the trailing 30 completed minute slots. This estimate includes the current completed minute and is carried forward causally to the second grid. For a maximum holding horizon $h=1{,}800$ seconds, the sizing distance and integer quantity are

$$
d_t=\max(0.008,\widehat\sigma_t\sqrt{h/60}),
$$

$$
q_t=\left\lfloor\min\left(75,\frac{10{,}000}{m_t},\frac{25}{m_td_t},0.25\min(B_t,A_t^{\mathrm{size}})\right)\right\rfloor.
$$

Here $B_t$ and $A_t^{\mathrm{size}}$ are displayed bid/ask sizes, not the acceptance indicator. A zero quantity means abstention. Full-size displayed liquidity is checked again at order arrival; no partial fill is invented.

## 6. Methodology: signal construction and timing

The final module is `src/ai_hft/strategy/opening_range.py`, with a frozen configuration in `configs/final_strategy.json`. It has no notebook or mutable research-context dependency. Its minute features preserve missing endpoints rather than using a later valid sample inside a bucket. The first eligible breakout is fixed before confirmation. The acceptance decision is known only at the next completed minute, so no order is placed retrospectively at the breakout boundary.

Signal time, arrival time, quote-observation time and fill time are distinct. The model may use a midpoint as a signal or stop mark, but execution always crosses the appropriate quoted side. All final signal and timing outputs are reconciled against the archived research ledger; the simpler no-confirmation baseline is reconciled as well.

![01_opening_range_example](../results/figures/01_opening_range_example.png)

*Opening range uses minute-end midpoint observations; first breakout and next-minute acceptance are annotated.*

![02_intraday_trade](../results/figures/02_intraday_trade.png)

*A second real session illustrates the opposite trade direction; markers are crossed execution prices, not midpoint fills.*

The examples are the earliest completed long and short sessions in the verified ledger, a deterministic choice that does not select the most profitable or aesthetically favorable trade.

## 7. Methodology: position management and risk

The account denominator is **\$25,000**, with a **\$25 sizing-risk budget**, **75-share maximum**, **\$10,000 exposure cap**, **25% displayed-depth participation**, and **8bp decision-spread cap**. Stops are 80bp and profit targets 160bp, measured from the entry-arrival **quote midpoint**, exactly as in the archived engine. Stops/targets trigger exit intent; they are not guaranteed fill prices. A nominal \$25 sizing budget does not cap realized losses after fees, slippage, price gaps or delayed liquidation.

The strategy closes on the first stop, target, 1,800-second holding-time trigger or session cutoff. Once an exit intent exists, it persists through subsequent execution attempts. There are no signal-reversal or forecast-based exits. The inherited cutoff is the final cached decision timestamp minus 90 seconds; because that last decision precedes the exchange close by one second, the literal cutoff is 91 seconds before close. This small convention is preserved and documented. Entry is allowed only if the full configured holding period fits before that cutoff. The engine also enforces a \$125 daily realized-loss entry cutoff; with one intent per day it is seldom binding.

All replay sessions end flat. An unresolved liquidation causes the final pipeline to fail rather than silently exclude the date or assign a favorable closing price. Short trades assume borrow availability and pay modeled borrow cost; actual locates are not verified.

![15_exposure_holding](../results/figures/15_exposure_holding.png)

*Entry notional and realized holding durations show the effect of risk and displayed-depth constraints.*

## 8. Methodology: execution and accounting

For a decision at $t$, the base arrival is $t+500$ ms. The simulator uses the latest eligible Nasdaq book state **already observable at arrival**, via backward-as-of matching. Eligible updates are the inherited A/C/M/R book actions or an invalidation; valid trade-only records do not replace that book state. This exact observation convention is retained, not reinterpreted as a consolidated exchange simulation. The book must be valid, its exchange timestamp no older than two seconds at arrival, and the order no larger than 25% of the relevant displayed arrival-side depth. Otherwise the entry is rejected. There is no wait for a convenient subsequent quote update.

Long entries buy the ask and short entries sell the bid; exits cross the opposite side. Each execution receives 1bp adverse slippage. Fees are $f(q)=\max(0.008q,0.35)$ dollars per order. A short position pays 10% annualized borrow on entry notional, prorated by actual holding seconds over 365.25 calendar days. These are explicit modeled assumptions, not verified broker-specific historical commissions, funding terms or locates. Slippage is additional to the crossed spread. No maker rebates, midpoint fills or price improvement are assumed.

For signed direction $s$, quantity $q$, executed entry/exit prices $P_e,P_x$, and borrow cost $B$, net round-trip P&L is

$$
\Pi=sq(P_x-P_e)-f_e-f_x-B.
$$

Entry cash changes by $-sqP_e-f_e$; inventory becomes $sq$. Exit cash changes by $+sqP_x-f_x-B$; inventory returns to zero. Each session's P&L is computed from a fixed starting denominator; profits are not used to compound position sizes. The displayed cumulative equity adds the verified daily cash P&L to \$25,000.

Two gross concepts are distinguished. **Executed-price gross P&L** is $sq(P_x-P_e)$, already including spread and modeled slippage in the prices. **Midpoint-reference gross** uses entry/exit quote midpoints and is only an accounting benchmark. Subtracting crossed spreads, adverse slippage, fees and borrow from that reference reconciles to net. No trade is filled at the midpoint.

The reproducibility workflow reads cached normalized Parquet instead of re-decoding months of DBN data, verifies records, constructs minute features, generates signals, replays five fixed cases, exports cash/inventory and order audits, and reconciles against historical fills. All archived fill clocks, side and share counts must match exactly; numerical prices/costs use a tolerance of $10^{-8}$ dollars. Raw-data preparation remains available separately through the original pipeline.

## 9. Experimental design

The selected rule was not an ex-ante independent test. Earlier work had already examined April–July development, August–September exploratory validation and October–November historical evaluation. The autonomous continuation screened 37 signal configurations, including two drift baselines, and evaluated 14 event-replay arms before six explicit sizing/capacity replays. The chosen \$25-risk acceptance rule emerged adaptively. The finalization stage fixes it and reproduces its output without a new search.

The earlier NVDA–CRWV lead–lag and short-horizon order-flow models did not produce consistent after-cost prediction. Reversal/dislocation studies lacked adequate stable fills; cointegration did not establish a durable equilibrium. A positive continuation result depended on quote-wait trade membership and lost under arrival-state IOC. The existing studies and failed configurations remain archived rather than omitted from the narrative. They explain why this study emphasizes execution and uncertainty instead of fitting another complex forecasting model.

April–July results are called **development**; August–September results are **examined validation**. Neither is a pristine holdout for this selected strategy. October–November was not replayed during the initial study; the later fixed-rule evaluation is reported separately in Section 16. These dates were already examined for other hypotheses. Only genuinely new sessions could support a subsequent forward test.

The simple opening-range baseline is an ablation of the acceptance rule, using the same \$25 risk, horizon, stop/target, cost model and 500ms IOC. It is a requested comparison, not a newly optimized alternative. All other robustness cases change only prespecified execution assumptions.

![12_research_funnel](../results/figures/12_research_funnel.png)

*The counts describe recorded research stages, not independent hypothesis tests or untouched holdouts.*

## 10. Empirical results

| Metric | Verified value |
| --- | --- |
| Regular sessions | 126.000 |
| Completed round trips | 73.000 |
| Midpoint-reference gross P&L (USD) | 225.705 |
| Executed-price gross P&L (USD) | 182.977 |
| Net P&L (USD) | 131.521 |
| Net / fixed capital (%) | 0.526 |
| Daily-return Sharpe | 1.553 |
| Maximum daily-close drawdown (%) | -0.299 |
| Win rate (%) | 53.425 |
| Net profit factor | 1.419 |
| Mean holding duration (seconds) | 1,572.890 |
| Time in market (%) | 3.894 |
| Mean daily net: CI low (USD) | -0.444 |
| Mean daily net: CI high (USD) | 2.567 |

Sharpe is $\sqrt{252}$ times mean daily fixed-capital P&L divided by its sample standard deviation (ddof=1), including idle sessions. It is not a forecast or a long-run risk-adjusted alpha estimate. The maximum drawdown is computed from cumulative **daily-close** equity, not from intraday marked positions. Profit factor uses net winning versus losing trade sums. Net return is the actual sample P&L divided by fixed capital; it is not an annualized return.

![03_gross_net_pnl](../results/figures/03_gross_net_pnl.png)

*Executed-price gross P&L already includes crossed spreads and modeled adverse slippage; net additionally deducts commissions and short borrow.*

![04_equity_drawdown](../results/figures/04_equity_drawdown.png)

*Equity uses a fixed \$25,000 capital base; drawdown is measured at session closes and does not bound intraday losses.*

The pooled return conceals substantial variation across months. April and July contributed the largest monthly gains, whereas June and August were loss-making. Consequently, the cumulative equity curve should not be interpreted as evidence of uniform performance across the sample. The table below reports the monthly breakdown.

| period | trades | net_pnl | fees | win_rate |
| --- | --- | --- | --- | --- |
| 2026-04 | 12 | 62.041 | 8.400 | 0.583 |
| 2026-05 | 9 | 16.560 | 6.300 | 0.556 |
| 2026-06 | 12 | -24.941 | 8.400 | 0.417 |
| 2026-07 | 13 | 60.197 | 9.100 | 0.692 |
| 2026-08 | 15 | -9.315 | 10.500 | 0.400 |
| 2026-09 | 12 | 26.980 | 8.400 | 0.583 |

![05_monthly_pnl](../results/figures/05_monthly_pnl.png)

*June and August lose money; all six months are previously examined history.*

![06_trade_distribution](../results/figures/06_trade_distribution.png)

*Net dollar P&L distribution for all 73 base-case round trips; observations are not assumed IID.*

A particularly notable feature of the results is the asymmetry between long and short trades. Although the signal is symmetric by construction and the number of trades is similar in each direction, short positions account for \$129.375 of the \$131.521 total net P&L. Long positions contribute only \$2.146. This raises the question of whether the observed continuation effect is conditional on direction or market conditions, but the present experiment does not identify the mechanism. The directional breakdown is reported below.

| direction | trades | net_pnl | win_rate | mean_holding_seconds | mean_entry_notional |
| --- | --- | --- | --- | --- | --- |
| Short | 35 | 129.375 | 0.600 | 1,739.829 | 1,829.088 |
| Long | 38 | 2.146 | 0.474 | 1,419.132 | 1,987.042 |

![07_direction](../results/figures/07_direction.png)

*Long/short P&L and trade counts are descriptive attribution, not separately selected strategies.*

![08_cost_attribution](../results/figures/08_cost_attribution.png)

*Midpoint-reference gross is an accounting benchmark only; every simulated fill crosses a quoted bid or ask.*

These directional components are descriptive; no long-only or short-only strategy was selected using them in finalization. The largest three net trades contribute \$113.52, a concentration diagnostic rather than a reason to remove them. The model produces positive pooled net cash, but the modest dollar result and negative months limit an economic claim.

## 11. Execution sensitivity and robustness

To examine whether the observed profitability depends on favorable execution assumptions, the strategy is replayed under alternative arrival latencies and a higher explicit cost schedule. The confirmation-strategy variants retain the same signal and risk parameters; the simple breakout baseline removes confirmation while retaining the other settings. The doubled-cost case doubles per-share commission, minimum order fees and adverse slippage, while keeping spread, latency and depth mechanics unchanged.

| scenario | trades | net_pnl | fill_gross_pnl | fees | slippage |
| --- | --- | --- | --- | --- | --- |
| baseline_500ms | 101 | 81.843 | 152.963 | 70.700 | 38.457 |
| double_cost | 73 | 52.528 | 155.085 | 102.200 | 55.785 |
| ioc_1000ms | 72 | 130.160 | 180.881 | 50.400 | 28.079 |
| ioc_100ms | 76 | 178.858 | 232.410 | 53.200 | 29.600 |
| ioc_500ms | 73 | 131.521 | 182.977 | 51.100 | 27.893 |

![09_latency](../results/figures/09_latency.png)

*Frozen rules replayed at 100, 500 and 1,000 ms IOC arrival; changing depth availability changes trade membership.*

Changing latency alters which orders have sufficient observable depth and can affect exit paths; the differences are not merely deterministic repricing of identical trades. Increasing the risk budget during the original capacity study likewise changed trade membership. Finalization preserves the chosen risk level rather than attributing every improvement solely to fee amortization.

| period | scenario | trades | net_pnl | ci_daily_low | ci_daily_high |
| --- | --- | --- | --- | --- | --- |
| development | baseline_500ms | 70 | 96.320 | -1.088 | 3.015 |
| examined_validation | baseline_500ms | 31 | -14.477 | -2.510 | 2.125 |
| development | double_cost | 46 | 64.356 | -1.401 | 2.401 |
| examined_validation | double_cost | 27 | -11.828 | -2.215 | 2.511 |
| development | ioc_500ms | 46 | 113.856 | -0.795 | 3.045 |
| examined_validation | ioc_500ms | 27 | 17.665 | -1.456 | 3.230 |

![10_doubled_costs](../results/figures/10_doubled_costs.png)

*Doubling commission/minimum fees and slippage leaves pooled net positive but reverses examined-validation net.*

The pooled doubled-cost result is positive, yet examined-validation P&L is negative. A claim that the strategy is robust to costs based only on the pooled total would conceal this failure.

The central comparison for the signal itself is whether confirmation adds value relative to immediate entry. The confirmed strategy produces \$49.678 more net P&L than the simple breakout baseline while completing 28 fewer trades. This is consistent with the possibility that filtering signals reduces unproductive turnover, although changes in entry prices, quantities and trade membership prevent isolating that mechanism. The paired block-bootstrap interval for the mean daily difference includes zero in every reported period, so the observed improvement cannot establish a reliable advantage.

| period | acceptance_net | simple_breakout_net | net_difference | paired_mean_ci_low | paired_mean_ci_high |
| --- | --- | --- | --- | --- | --- |
| all | 131.521 | 81.843 | 49.678 | -0.847 | 1.750 |
| development | 113.856 | 96.320 | 17.536 | -1.445 | 2.055 |
| examined_validation | 17.665 | -14.477 | 32.142 | -0.617 | 2.908 |

![11_baseline](../results/figures/11_baseline.png)

*The simple first-breakout baseline uses the same \$25 risk budget, quotes, hold, exits and 500 ms costs, with no acceptance wait.*

Acceptance changes entry times, position sizes and which sessions trade, so the difference is not a causal estimate of the value of waiting one minute. The baseline and final strategy were both part of examined research history.

## 12. Statistical uncertainty and multiple-testing limitations

A moving-block bootstrap resamples consecutive **five-session blocks**, including flat days, with 2,000 replicates and seed 20261123. The primary 95% interval for mean daily net is [\$-0.444, \$2.567], which includes zero. This is a marginal, descriptive interval conditional on a selected strategy; it does not undo selection. Within each strategy there is at most one trade per day and no overnight position, limiting mechanical overlapping-trade outcomes. Serial dependence across sessions and shared observations across variants remain.

The research archive also reports a joint centered max-statistic block bootstrap over 43 development portfolios, with no persuasive current-library rejection. That adjustment cannot reconstruct unrecorded or earlier searches, turn adaptive validation into untouched data, or provide a project-wide familywise guarantee. [Bailey and López de Prado](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) explain why selecting the largest Sharpe inflates apparent performance; [Bailey and coauthors](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) formalize backtest-overfitting concerns. No new deflated-Sharpe or PBO estimate is asserted when the complete historical search process is not known.

Only 73 primary trades across six months, heavy tails, changing volatility and the post-selection choice of risk size restrict inference. Confidence intervals may themselves be unstable under regime shifts. Positive P&L is a verified accounting outcome, whereas the hypothesis of a stable positive expected return remains unestablished.

## 13. Discussion and implications

The results are consistent with the hypothesis that some opening-range breakouts persist beyond the initial boundary crossing. Relative to the immediate-breakout baseline, the confirmation rule generated greater historical net P&L with fewer completed trades. Nevertheless, the paired uncertainty intervals do not establish that waiting one minute improves expected performance. A confirmation delay changes the entry price, available depth and set of eligible trades simultaneously, so the empirical comparison cannot isolate the economic value of confirmation itself.

The pronounced directional imbalance is another important finding. Most of the original sample's net gains came from short positions, despite a nearly balanced number of long and short trades. This could motivate a separate investigation of directional market conditions, volatility or information arrival, but none of these mechanisms is identified by the present study. Selecting only the profitable direction after observing these outcomes would introduce another layer of selection bias.

Execution further constrains interpretation. The difference between midpoint-reference and realized simulated net P&L illustrates how spreads, adverse slippage and minimum order fees consume a substantial portion of a small intraday opportunity. Displayed Nasdaq depth is observable, but it does not guarantee that a real broker can capture that liquidity. Routing, additional market impact, borrow availability, halts and real order acknowledgments remain outside the model. Similarly, a stop defines an exit trigger rather than a guaranteed execution price.

The methodological value of the project lies in making these assumptions explicit and testing their consequences. The standalone implementation preserves the original sampled-midpoint definition, liquidation convention and archived results; reconciliation rather than performance improvement is the criterion for the rewrite. Future work should evaluate the unchanged rule on genuinely unseen sessions before testing additional hypotheses about direction or market regimes. Such an experiment would better separate the observed historical performance from the adaptive process that produced the selected strategy.

## 14. Conclusion

The frozen NVDA opening-range acceptance strategy earns **\$131.52 after modeled costs** over the examined April–September 2026 sample, and its full replay matches the archived strategy. It is a complete, configurable and reproducible trading algorithm with explicit risk, causal timing, marketable execution and cash/inventory accounting.

It is **not proven alpha**. The mean-P&L interval crosses zero, June and August lose money, and examined validation fails doubled-cost stress. The appropriate conclusion is a positive historical result with limited statistical and practical support, not a recommendation for live deployment. The project demonstrates how economic hypotheses, precise execution mechanics and honest failure reporting can produce an academically useful trading study even when reliable profitability remains unconfirmed.

## 15. References

1. Databento. [Market by price, MBP-1 schema](https://databento.com/docs/schemas/mbp-1), and [common fields, enums and types](https://databento.com/docs/conventions/common-fields-enums-types). Vendor schema/clock references; purchased XNAS.ITCH files remain local.
2. Cont, R., Kukanov, A. and Stoikov, S. (2014). [The Price Impact of Order Book Events](https://arxiv.org/abs/1011.6402). *Journal of Financial Econometrics*, 12(1), 47–88.
3. Holmberg, U., Lönnbark, C. and Lundström, C. (2013). [Assessing the profitability of intraday opening range breakout strategies](https://doi.org/10.1016/j.frl.2012.09.001). *Finance Research Letters*, 10(1), 27–33.
4. Gould, M. D. and Bonart, J. [Queue Imbalance as a One-Tick-Ahead Price Predictor in a Limit Order Book](https://arxiv.org/abs/1512.03492). Mechanism reference, not evidence of a new passive strategy in this project.
5. Bailey, D. H. and López de Prado, M. (2014). [The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting, and Non-Normality](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf).
6. Bailey, D. H., Borwein, J. M., López de Prado, M. and Zhu, Q. J. [The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf).
7. Project research archive: [autonomous study](autonomous_research.md), [execution audit](continuation_audit.md), and the source-backed experiment registry under `results/autonomous-summary/`. These record exploratory decisions and failures, not independent confirmations.

**Artifact provenance.** Numerical tables, figure captions, reconciliation checks and source/config fingerprints are generated by `ai_hft.final_project`, `ai_hft.final_figures` and `ai_hft.final_report`. The original outside-workspace project and licensed DBNs are preserved. This editorial revision preserves the original numerical tables, figures and archived validation records; the publication scripts can regenerate the original report.

<!-- FROZEN_LATER_EVALUATION -->

## 16. Additional frozen-strategy historical evaluation: October–November 2026

The unchanged frozen NVDA rule was evaluated on **37/37 available sessions, October 1–November 20, 2026**. It earned **\$124.78 net (0.499%)** on **20 trades**, versus \$131.52 on 73 trades in the previously explored April–September sample. Later daily Sharpe is **4.18** and maximum daily-close drawdown is **0.103%**. The 5-session daily-block-bootstrap 95% interval for mean daily P&L is **[\$-1.14, \$6.26]**. Doubled fees and slippage produce **\$102.95** later-period net. October–November was previously examined for other hypotheses: this is a **strategy-frozen historical evaluation, not a pristine independent research-program holdout**. No entry, exit, sizing or cost parameter was changed.

| period | sessions | trades | net_pnl | sharpe | max_drawdown |
| --- | --- | --- | --- | --- | --- |
| all | 37 | 20 | 124.7818 | 4.1817 | -0.0010 |
| 2026-10 | 22 | 12 | -2.1267 | -0.1407 | -0.0010 |
| 2026-11 | 15 | 8 | 126.9085 | 9.5848 | -0.0007 |

| scenario | trades | net_pnl | sharpe | max_drawdown |
| --- | --- | --- | --- | --- |
| double_cost | 20 | 102.9546 | 3.4839 | -0.0012 |
| ioc_1000ms | 22 | 71.1509 | 2.3408 | -0.0017 |
| ioc_100ms | 22 | 85.6285 | 2.7506 | -0.0017 |
| ioc_500ms | 20 | 124.7818 | 4.1817 | -0.0010 |

![Later-period net equity](../results/final_holdout/figures/01_later_equity.png)

*All eligible sessions are included, with zero P&L on idle sessions.*

![Later execution sensitivity](../results/final_holdout/figures/05_execution_sensitivity.png)

*Four prespecified execution scenarios; no strategy retuning.*

The full coverage, uncertainty, concentration and trade-level analysis is in [FINAL_HOLDOUT_EVALUATION.md](FINAL_HOLDOUT_EVALUATION.md). Percentage returns use the original \$25,000 fixed capital; drawdown is daily-close, not intraday. See that report for an explicit assessment of generalization rather than interpreting positive selected historical P&L as proof of alpha.
