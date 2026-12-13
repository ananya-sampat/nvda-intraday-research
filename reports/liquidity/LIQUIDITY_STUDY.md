# Can a $2 million NVDA breakout order reach the market?

**An empirical study of signal-window liquidity, execution delay and the cost of getting flat**

XNAS.ITCH · April 1 through November 20, 2026 · Supplement to the institutional-capacity study

## Abstract

Across 120 breakout confirmations on 163 sessions, a $2 million order represented a median **2.39% of Nasdaq shares traded over the following five minutes**. Median displayed depth on the executable side, averaged over that interval, was only 178 shares. These measurements describe different economic opportunities. The first requires time and competition for liquidity. The second describes a single instant on one venue.

In the archived simulator, replacing the smaller-of-both-sides decision cap with a directional cap raised mean entry from $544,298 to $976,744. In a separate event-driven simulation with protected prices, partial fills and a 5% entry participation governor, mean entry was **$1.764 million** over five minutes and **$1.904 million** over ten. Five-minute historical net P&L was **$178,070** before additional impact. Its remaining round-trip cost budget was **8.41 bp**, and the pointwise 95% interval for mean daily earnings ran from **−$417 to +$2,624**. The historical tape supports studying positions of this size. The uncertainty in the signal and its execution cost precludes a reliable estimate of profitable production capacity.

## 1. Design and provenance

The underlying signal uses the first fifteen minute-end midpoints, the first qualifying breakout, and one additional minute of acceptance. We retrieved every original entry intent, including those the original full-order IOC rejected. There were 60 long signals, 60 short signals and 43 sessions without a trade signal. No new signal was fit. April–September and October–November had both informed earlier research. The later period provides a chronological comparison and carries the same history of repeated examination.

The data consist of 506,029,637 normalized NVDA MBP-1 records across 163 regular sessions. The normalized and raw data reside on the original local licensed data paths. Five original DBNs were independently matched to their normalized opening records using instrument, exchange sequence, receipt timestamp, exchange timestamp, price and size. The separate market-by-order purchase covers CRWV. It supplies no NVDA order identities. MBP-1 describes the top level of the subscribed venue. US consolidated quotes and prints would require a different feed. [Databento schema](https://databento.com/docs/schemas/mbp-1) · [UTP Plan](https://www.utpplan.com/)

The prior milestone is `95570f7`. We checked its published aggregates and retained its complete source and results. Its 93 original trades averaged $1,921.60 and earned $256.30. At 1,000× allocated capital the unchanged IOC averaged $3,151.11 and earned $80.71. The archived five-minute front-loaded parents averaged $544,298 under the two-sided decision bound and $1,558,081 under the arrival-only convention. The former earned $64,785 on 163 dates and $45,407 under a square-root coefficient of 0.5 on 158 dates. These benchmarks have different admission rules and fee conventions.

## 2. What traded after the signal?

A trade contributes once when its action is T, its size is positive and its flags pass the original quality filter. Shares and actual print price times shares give volume and dollar volume. We include the last fractional second of regular trading in the daily census. Event windows begin immediately after the reference timestamp and include their endpoint. For requested dollars A and signal midpoint M, required participation is 100 × ceil(A/M) divided by subsequent printed shares. A zero-print window has unbounded required participation. It stays in the sample. Window volume is available as a denominator after the fact.

| Horizon (s) | 10th pct (%) | Median (%) | 90th pct (%) | Signals at ≤5% |
|---|---|---|---|---|
| 1 | 163.60 | 785.44 | 4,809.41 | 0 |
| 5 | 39.53 | 120.53 | 362.26 | 0 |
| 15 | 16.46 | 40.25 | 83.24 | 2 |
| 30 | 10.10 | 21.00 | 40.31 | 3 |
| 60 | 5.95 | 10.75 | 19.78 | 8 |
| 180 | 1.75 | 3.95 | 7.07 | 83 |
| 300 | 1.21 | 2.39 | 4.23 | 114 |
| 600 | 0.61 | 1.25 | 2.19 | 120 |
| 1800 | 0.24 | 0.50 | 0.83 | 120 |

*Table 1. Required percentage of Nasdaq volume for $2 million. Percentiles are across all 120 signals. The private per-signal table includes all seven requests from $100,000 through $10 million.*

Median daily XNAS volume was 19.92 million shares, or $4.19 billion at actual print prices. The opening fifteen minutes accounted for 18.6% of daily shares on average. The five minutes after confirmation had median volume of 411,795 shares ($83.81 million), a time-weighted spread of 1.18 bp and 24.4 prints per second. A $2 million order would have stayed within 5% of volume on **114 of 120** five-minute windows, compared with **8 of 120** one-minute windows. In three one-second windows there was no eligible print. Much of the day's activity occurred outside the opportunity to monetize this particular signal.

![Observed Nasdaq volume and participation](../../results/liquidity/figures/01_observed_volume.png)

*Figure 1. Median regular-session volume by quarter hour and the distribution of participation required immediately after confirmation. The venue denominator omits trading elsewhere. It also includes counterparties and print types the simulated parent might never reach.*

Buying primarily consumes offers and selling consumes bids. On buy signals the five-minute median time-weighted offer was 188 shares and the median spread was 1.14 bp. On sell signals the corresponding bid was 175 shares and the spread was 1.20 bp. Median volume fell from 445,907 shares in the five minutes ending at confirmation to 411,795 in the next five minutes. The pre-confirmation interval includes the breakout minute, so the comparison cannot isolate the causal effect of breaking the range. Across realized entry windows, the Spearman correlation of quote-based realized volatility with trade volume was 0.77 and with spread was 0.61. Higher activity often came with greater price risk. High-frequency midpoint volatility also contains bid and offer revisions.

For the actual archived entry span the median volume was 411,745 shares over 298.5 seconds. The actual liquidation span had 272,295 shares over 277.5 seconds. Actual spans vary by day. Fixed-horizon exit comparisons start at the archived conservative parent's first liquidation decision. All fixed entry and exit windows, correlations, side-specific renewal counts and archived span summaries are available in the [aggregate tables](../../results/liquidity/tables/).

## 3. How much book activity does sampling hide?

We counted positive displayed-size differences when consecutive valid observations showed the same best price on the executable side. We repeated that calculation on regular snapshots of the *same five minutes* and on every observed book message. A revisit to another price supplies no evidence about what happened there while it was off the touch. Quote lifetimes use consecutive price-or-size changes and omit the two censored boundary runs.

| Quote sampling | Median gross increases | Median added shares | Median fraction retained |
|---|---|---|---|
| 1000 ms | 23.5 | 2,886 | 0.56% |
| 500 ms | 70.0 | 6,978 | 1.32% |
| 250 ms | 195.5 | 14,888 | 2.95% |
| 100 ms | 576.0 | 32,570 | 6.85% |
| 10 ms | 2,318.0 | 103,650 | 22.37% |
| Every book update | 13,464.5 | 492,241 | 100.00% |

*Table 2. Gross positive differences at the touch. The last column is the median within-signal ratio to the event count in shares. This is a measurement of aliasing. Summing the increments as available fills would credit quotes that disappear before an order arrives.*

At event resolution, the median five-minute window had 13,465 positive executable-side updates and 492,241 shares of gross additions. Median executable depth was 178 shares and the median within-window run between best-price-or-size changes was 0.127 ms. This run length is event-weighted and can be much shorter than the waiting time seen by an observer arriving at a random clock instant. There were about 204 book messages per second. Of the pooled positive same-price changes, 97.5% arrived on add messages. About 41.8% occurred within one millisecond after a print on either side. Temporal proximity cannot identify a refill of a specific traded order. Cancels, replacements, price changes, hidden shares and competing orders make available quantity during a counterfactual execution only partly identifiable.

## 4. Audit of the archived simulator

| Mechanism | What it measures | Consequence for capacity |
|---|---|---|
| Quarter of decision depth | A participation cap chosen by the researcher | Provides a comparable risk scenario. Actual accessibility has no known universal 25% coefficient. |
| Smaller of bid and ask | A two-sided thin-book screen | Opposite-side depth can matter for liquidation risk. It does not mechanically limit a buy at the offer. In a matched replay of the old engine, changing this alone added $432,446 per entry. |
| Full IOC admission | An entire request must fit on arrival | Appropriate for an all-or-none simulation. Normal marketable IOC instructions can fill partially. One failed attempt loses the original opportunity. |
| Sampled arrival and depletion | Arrival BBO as of each decision plus latency, with a per-price credit ledger | A one-second order grid can miss cancellations and additions between requests. Revisiting a price preserves its debit. |
| Decision and arrival bounds | Original conservative parent clips the recorded arrival size to the known two-sided decision depth before updating its credit | A change in opposite-side depth can change the apparent replenishment on the executable side. The new router keeps decision request size and arrival-book accounting separate. |
| Routing and fees | The earlier parent can release a large remainder, then infer a partial fill at the touch | Repeated requests are attempts, rather than unique target shares. Large numbers of small filled children make the commission minimum important. |
| Liquidation | A stop, target or timeout starts liquidation and cancels further entry. Residual exit quantity retries | The price at a trigger is a risk mark. A large parent can take minutes to unwind after that mark. |

The one-variable archived comparison used the old parent target, fee schedule, depletion formula and decision cadence. It produced $143,127 net with directional clipping. This quantifies the effect of one modeling choice under that engine. The subsequent event model changes several other assumptions. Its full improvement over $544,298 cannot be assigned to sampling alone.

## 5. Event-level execution contract

Each decision sees only messages with availability no later than the decision. Availability is at least the maximum of exchange and capture timestamps. A decision sends a marketable limit for at most one quarter of displayed executable-side depth. The limit allows up to 2 bp of adverse movement in the quoted price. At decision plus latency, the model checks the last known valid quote, its exchange age, the limit price and the remaining accessible depth. A rejected child receives no fill. The separate 1 bp slippage reserve per side is an execution-cost charge embedded in effective prices. The collar applies to the historical quoted price. A 100 ms freshness stress and a zero-collar stress test quote risk. No child waits for a future favorable quote.

The reference router acts on the next changed book after a 500 ms cooldown, with one outstanding instruction and immediate acknowledgment assumed at arrival. A 100 ms latency sensitivity retains a 500 ms minimum decision interval. At 1,000 ms latency the single-outstanding restriction also reduces decision frequency. Decision and arrival book states use backward event lookup even on fixed grids. Trade messages contribute volume and never refresh quote age.

For side and price, denote previously consumed shares by d. Let L be cumulative same-price reductions in the observed displayed size since the previous fill at that price, and D the current displayed size. With touch fraction f = 0.25 and renewal weight a, the outstanding debit becomes max(0, d − afL). Fillable quantity is max(0, floor(fD − outstanding debit)). A fill increases the debit. An unchanged size creates no new credit. An off-touch price preserves its history. At a = 0 previous consumption stays attached to the level. At a = 1 observed reductions retire debit at the full modeled fraction. The reference uses a = 0.5. These weights bound alternative assumptions about whose displayed shares disappeared. Historical cancellations do not prove that a router would have received that liquidity. This rule never banks unused historical additions for later use above the current cap.

The incoming target is the lesser of the dollar request in whole shares and the original risk target at 1,000×. That risk target is bounded by 75,000 shares, $10 million exposure and $25,000 divided by the larger of the 80 bp stop distance and causal thirty-minute volatility distance in dollars. For a $2 million request the average desired notional was $1.934 million. The parent releases fraction 1 − sinh(2(1−u))/sinh(2) by elapsed window fraction u, also subject to the 5% budget accumulated from *already observed* prints. TWAP uses u. The 1% POV comparator releases against accumulated volume directly. An adaptive sensitivity halves incremental participation credit above a 1 bp decision spread.

The 80 bp stop, 160 bp target and 30-minute timeout use the first fill as reference and the original one-second risk marks. Exit supersedes new entry at the next router opportunity. A child already in flight may complete. Liquidation retries with partial fills, subject to the exit-side book, latency and price protection. The reference prioritizes getting flat over an exit participation cap. The exit-governed diagnostic initially releases up to 10% of prints since trigger and reverts to urgent liquidation after five minutes. No residual shares remain in any reported replay.

## 6. Capacity, elapsed time and P&L

| Execution setting | Mean entry ($) | Quantity completion | Net P&L ($) | Mean exit (s) |
|---|---|---|---|---|
| 1 s, both sides, event depth | 910,229 | 47.5% | 100,934 | 267 |
| 1 s, executable side, sampled depth | 862,192 | 44.7% | 119,986 | 324 |
| 1 s, executable side, event depth | 1,336,218 | 69.2% | 147,422 | 257 |
| 500 ms grid, event depth | 1,813,422 | 93.7% | 182,848 | 210 |
| Event, 5 min, reference | 1,764,283 | 91.2% | 178,070 | 220 |
| Event, 10 min | 1,904,468 | 98.4% | 169,928 | 243 |
| Event, 5 min TWAP | 1,740,874 | 90.0% | 176,262 | 216 |
| Event, 1% POV | 901,005 | 47.1% | 140,416 | 115 |
| Event, persistent debit | 1,079,557 | 56.1% | 139,516 | 332 |
| Event, touch-only collar | 1,501,345 | 77.8% | 170,592 | 244 |
| Event, 100 ms freshness | 1,708,440 | 88.4% | 183,170 | 231 |
| Event, 100 ms latency | 1,873,147 | 96.8% | 202,863 | 191 |
| Event, 1,000 ms latency | 1,117,375 | 58.0% | 134,188 | 256 |

*Table 3. Mean deployed dollars and net results over 120 signals and 163 sessions. Returns include spread, slippage, per-child commissions and short borrow. The window impact overlays enter separately.*

At constant one-second submission frequency, using event-level depletion evidence increased mean entry by $474,026, with a paired 95% block interval of $415,296 to $534,116. The corresponding net change was $27,435 across the sample. Its paired mean-daily interval ran from −$257 to +$636. In a second comparison, changing the decision cap from both sides to the executable side added $425,989 per entry. These effects describe different matched comparisons and should not be summed. Moving from a 500 ms grid to waiting for the next changed event reduced deployment by $42,602 on average under the otherwise matched high-participation setting. Finer information can help while waiting for events can slow the router.

![Cumulative simulated entry and deployment](../../results/liquidity/figures/02_sampled_and_event_capacity.png)

*Figure 2. The left panel values cumulative shares at the signal midpoint. The right uses effective fill prices. Historical trade volume appears only in the participation budget.*

The reference averaged $1,764,283 with a median of $1,925,590. It reached at least $1.9 million on 62 of 120 signals. Extending entry to ten minutes raised that count to 98 and mean deployment to $1,904,468, about 991× the original average. The same extension **reduced** net by $8,142 and increased commissions by about $21,790. The $5 million request deployed $1,990,947 on average under the unchanged risk ceiling. Thus roughly 1,000× executed size appears in some explicit scenarios. Its profitability depends on the assumed book response.

![Requested capital, realized exposure and common-date impact](../../results/liquidity/figures/03_capacity_and_impact.png)

*Figure 3. The desired size curve flattens under the original risk formula. The right panel uses the same 158 eligible dates at each size and impact coefficient.*

Median participation in the reference was 2.10% on entry and 3.93% on exit. The 90th percentile on exit was 9.18%. Exit took 220 seconds on average, and the twenty stop-triggered round trips lost $242,910 collectively, including their entry-to-trigger losses. That total cannot be interpreted as liquidation shortfall alone. Pacing exits reduced their 90th-percentile participation to 8.63%, raised average liquidation time to 225 seconds, and changed aggregate net by −$253. A flat close ledger therefore coexists with material exposure during an unwind.

The minimum commission creates a different constraint at smaller allocations. The $100,000 reference lost $1,890 while paying $17,215 of commission. Waiting for a 44-share entry request, the crossover between $0.35 and $0.008 per share, reduced fees to $1,823 and produced $12,790 simulated net. At $2 million the same batching rule reduced mean entry to $1.17 million and net to $153,886. Arrival partials can still be smaller than 44 shares. This was an exploratory diagnostic following the first replay.

![Costs and exit participation](../../results/liquidity/figures/04_costs_and_participation.png)

*Figure 4. Charges accrue to both legs. Each horizontal tick over the exit bar marks the 90th percentile of the fraction of prints required to unwind.*

## 7. Where the economic edge goes

The reference generated $282,145 at arrival midpoints. The modeled deductions were $23,242 of spread, $42,323 of slippage, $37,972 of commission and $537 of short borrow. Net was $178,070. Gross after spread and slippage was $216,579. An equal extra charge on every share traded on both legs would exhaust the result at **$0.08685 per share per side**. Equivalently, the round trip can absorb **$0.17371 per entered share or 8.41 bp on entry notional**. These break-even figures are pooled historical ratios and allow no cushion for estimation error.

For the daily-size scenario, the cumulative cash charge for a leg grows as Y × M × σ × Q^(3/2) / √V. Each child incurs the increment, using its arrival midpoint and lagged session volume and volatility forecasts. Five initial dates lacked the minimum five prior sessions. On the common 158 dates the reference earned $165,763 before this charge and **$92,371 at Y = 0.5**. Its 95% interval was −$985 to +$2,209 per day. The pooled break-even coefficient was **1.13**. This comparison must use the common-date starting result.

A separate horizon stress charges K × √p basis points per side where p is the executed fraction of venue prints during that leg. At K = 10 the reference earned $101,245 and at K = 25 it lost $13,993. The sample-specific coefficient that exhausts its P&L was 23.18. If both legs had the same hypothetical participation, the break-even rate at K = 25 would be 2.83% per leg. Actual entries and exits had different participation. Neither coefficient is estimated from the historical trades. The two stress models are alternatives. They do not move barriers, predict a permanent price response or explain how much realized movement was adverse selection. Published metaorder evidence also finds that impact depends on duration and participation and that square-root fits have limited ranges. [Zarinelli, Treccani, Farmer & Lillo](https://arxiv.org/abs/1412.2152)

To isolate delay, we also marked the original direction at a *fixed* signal-plus-thirty-minute endpoint. The average remaining midpoint move was 17.94 bp at confirmation, 16.07 bp after five minutes, and 11.67 bp after ten. Subtracting the reference modeled round-trip cost of 4.92 bp leaves a positive mean at the twenty-minute grid point and a negative mean at twenty-five minutes. This brackets a crossing on the measured grid for a fixed-endpoint markout. The curve is nonmonotone. It does not identify a unique break-even delay for the actual stopped router. Full routed delays of 30, 120 and 300 seconds produced $155,773, $129,946 and $89,166 respectively, all before incremental impact. A later first fill also shifts the actual holding clock.

![Signal decay and monthly concentration](../../results/liquidity/figures/05_delay_and_concentration.png)

*Figure 5. The left panel fixes the exit endpoint and averages across signals. The right panel includes real routing delays and all modeled base charges. Those are different estimands.*

## 8. Capital, uncertainty and allocation

Peak marked inventory was $2.030 million. Time-weighted gross inventory across all regular trading hours averaged $86,424. The original 1,000× risk budget is $25,000 whether the accounting denominator is $25 million or $2.5 million. Daily-close maximum dollar drawdown was $89,176. A scenario reserving the observed peak gross exposure, a 5% adverse gap on that peak, and the full historical daily-close drawdown calls for about **$2.221 million**. This sums stresses that need not coincide. It excludes financing haircuts, hedge requirements, stressed locate availability, intraday margin calls and worse future losses. Short sale proceeds are assumed unavailable for redeployment in this reserve illustration. No actual broker funding terms can be inferred from the tape.

At a $2.5 million reserve the same pre-impact net corresponds to 7.12% over the sample and daily-close drawdown to 3.57%. At $25 million those values are 0.71% and 0.36%. A hypothetical 3% annual capital hurdle costs $48,512 or $485,119 over 163/252 years respectively. The observed orders are unchanged by this denominator exercise. The smaller reserve is operationally plausible under the stated stress, but raises portfolio risk and leaves unsupported margin assumptions for a live short book.

The five-minute reference earned $79,573 over April–September and $98,497 over October–November. October alone lost $31,127 and November earned $129,624. The short side earned $185,170 and the long side lost $7,100 across equal signal counts. Dropping the five best sessions leaves $27,796. The point estimate of annualized daily P&L Sharpe was 1.66. For inference, we paired all policies on the same 163-session calendar, retained zero-signal days, and used 3,000 circular moving-block draws of five sessions. The reference averaged $1,092 per session. Its pointwise 95% interval was −$417 to +$2,624, and the simultaneous interval over the 26 router settings was −$758 to +$2,943. That adjustment covers this comparison family only. It cannot undo the earlier signal search or guarantee future stationarity.

![Statistical uncertainty and cost threshold](../../results/liquidity/figures/06_uncertainty_and_break_even.png)

*Figure 6. Pointwise intervals use consecutive session blocks. The participation sensitivity uses observed entry and liquidation volumes and an uncalibrated cash charge.*

## 9. Decisions for institutional execution

1. **Is $2 million intrinsically too large for NVDA?** Over five to ten minutes it was a small fraction of prints in most of these Nasdaq opportunities. A one-second aggressive order often exceeded all prints in that second. Neither result establishes national executable depth.
2. **How much did the simulator constrain deployment?** The clean archived directional-cap change added $432,446 per entry. It explains a measurable portion of the earlier bound. The remainder depends jointly on timing, request size, depletion and risk sizing.
3. **Does one-second sampling matter?** Yes for measuring turnover at a price and for modeled quantities. At matched cadence, finer depletion evidence raised mean deployment by $474,026. Profit improvement was statistically uncertain.
4. **Which replenishment assumptions are supported?** The feed supports observing the same price shrink and expand and retaining a debit on price revisits. It cannot identify which disappearing shares would have been ours. Under persistent debit the reference deployed $1.080 million. Full retirement of observed reductions gave $1.784 million. The intermediate $1.764 million case is one sensitivity.
5. **Which execution policy deserves further study?** A directional, price-protected child router with a causal volume governor offers a testable contract. Simple TWAP averaged $1.741 million and $176,262 net. The adaptive spread rule yielded $174,265. There is little empirical case for optimizing a more complicated policy here.
6. **Can 1,000× executed size be reached?** The ten-minute mean approached the $1.922 million benchmark. The five-minute median exceeded it. Child access, counterfactual impact and ability to source shorts still require independent measurement.
7. **How much edge survives?** Historical net was 8.41 bp on entered dollars before incremental impact. A participation cost that differs by a few basis points per side can reverse the sign.
8. **What binds?** Short-horizon depth and elapsed time bind the fastest implementations. For a multi-minute parent, exit urgency, cost calibration and signal uncertainty dominate the economic inference. The $25 million reserve further dilutes returns.
9. **Can the strategy improve?** Smaller parents benefited historically from batching. Larger parents could improve completion by extending the window, at the cost of delay and fees. No change to the signal or short-only selection is justified by this reused sample.
10. **What would resolve the uncertainty?** Matched consolidated prints and quotes quantify omitted venues. Actual parent/child TCA is required to estimate realized cost versus decision price. A small NVDA MBO pilot can test the book-turnover assumptions, followed by prospectively frozen sessions. [Acquisition plan](ADDITIONAL_DATA.md)

The evidence supports further execution validation at an economically relevant target. A positive production allocation remains unsubstantiated. [Research log](RESEARCH_LOG.md) · [Reproducibility](REPRODUCIBILITY.md) · [Archived capacity paper](../institutional/RESEARCH_PAPER.md)
