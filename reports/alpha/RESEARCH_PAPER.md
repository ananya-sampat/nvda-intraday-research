# Can a better signal pay for institutional execution?

**NVDA opening breakouts, queue pressure and implementation shortfall**

Exploratory research • Nasdaq XNAS.ITCH • 1 April to 20 November 2026

### Abstract

A large simulated order can be executable and still leave little compensation for risk. In 163 previously examined NVDA sessions, the five-minute opening-range strategy deployed a mean USD 1.764 million on 120 accepted signals. After spread, modeled slippage, commissions and borrow, its remaining round-trip cost budget was 8.41 basis points. An additional impact model based on venue participation erased that profit. We ask whether information available at the decision could improve the result.

A regularized model predicting net returns selected 20 of 55 breakouts in August to November. Its base cost budget rose to 29.89 basis points, compared with 13.53 for the same-period reference. After a square-root impact charge, it earned USD 93,494 against USD 101,268 for the reference. No initial alternative met the nomination rule. The most interesting subsequent observation concerned the direction of displayed depth in the four minutes ending at the first break. A retrospective forecast reduced squared error by 7.31%. Joint 95% bounds across 82 forecasts ranged from -1.93% to +16.55%. We froze a research forecast for future observation and retained zero production allocation.

### The economic question

Tight selection trades off exposure to bad orders against exposure to the largest winners. A rule can raise basis points per dollar by skipping most decisions, lose aggregate dollars and improve the path of losses at the same time. The relevant tests therefore price the same orders under different execution assumptions, compare strategies on identical calendar days, and measure how much of each apparent benefit survives changing the forecast benchmark.

| Reference | Trades | Mean entry, USD | Base net, USD | Cost room, bp |
| --- | ---: | ---: | ---: | ---: |
| Small full-order IOC | 93 | 1,922 | 256 | 14.34 |
| Five-minute parent | 120 | 1,764,283 | 178,070 | 8.41 |
| Ten-minute parent | 120 | 1,904,468 | 169,928 | 7.44 |

*Table 1. All 163 sessions. Cost room is base net divided by executed entry dollars. The small IOC admits fewer signals. All fills are simulated.*

Source data and the full search record are indexed in [the project guide](REPRODUCIBILITY.md). The [executive summary](EXECUTIVE_SUMMARY.md) gives the decision and the cost evidence.

<!-- page -->

## 1. Research history and identification

### From cross-asset transmission to one-stock execution

Earlier NVDA–CRWV work found an unstable price equilibrium. A continuation trade also depended on the quote selected by a waiting rule. The arrival-state alternative was negative at both audited latencies [1–3]. These results argue against assuming that two linked companies offer a stable hedge or that a delayed fill is automatically available. The present study uses CRWV for a price-based confirmation test and a separate check on the queue result. All institutional orders are in NVDA.

The original search [4] examined 37 signal specifications including baselines. The subsequent capacity and liquidity studies [5] changed the execution experiment. A small immediate-or-cancel order (IOC) required a full fill. The five-minute institutional parent instead trades causal slices against accessible displayed depth. The ten-minute version averaged about 991 times the original executed notional. Scaling the target, altering admission and extending execution each change the estimand. The 991-fold comparison describes simulated deployment. It provides no evidence of a similar multiple of achievable profit.

### What was observed

The local normalized Nasdaq feed contains 506,029,637 NVDA records and 76,377,427 CRWV records. MBP-1 reports top-of-book changes and trades on this venue [6]. The archive also contains earlier CRWV order-level work. It cannot identify the NVDA queue. No matched broad-market or industry ETF book was available. Market regime proxies in this study are stock-specific. Corporate-action-normalized prior closes, consolidated depth, locates and broker fills were unavailable.

| History in 2026 | Days | Accepted NVDA signals | Usable daily impact labels |
| --- | ---: | ---: | ---: |
| April to July | 84 | 65 | 62 |
| August to September | 42 | 32 | 32 |
| October to 20 November | 37 | 23 | 23 |
| Total | 163 | 120 | 117 |

*Table 2. A lagged volume and volatility forecast first becomes available after five sessions. Three early accepted signals lack that cost label.*

Availability time is at least the later of exchange and capture time. One-second samples run from 09:30:01 through 15:59:59 New York time, with 23,399 rows per day. Missing endpoints stay missing. A quote must be valid with an exchange age of at most two seconds. An unfilled opportunity differs from a day without any intent. The five-minute reference opened and closed a position on all 120 accepted signals. The other 43 sessions remain in the risk and inference calendar with zero cash flow.

The unit of evidence is a decision or trading session. The large message count improves reconstruction of execution. It does little to resolve the uncertainty in an expected return estimated from a few months.

<!-- page -->

## 2. What the trader could know

### Break, acceptance and sign

The first fifteen completed minute-end midpoints define the high and low. The log width must be at least 10 basis points. From minute 16 through 120 take the first fresh minute-end strictly outside the range. One minute later require the midpoint still to be outside the same boundary. The confirmed direction is +1 above the high and -1 below the low. A failed first attempt ends the original search for that day. We separately test a reversal only when its one-minute confirmation is back inside the range.

Let the acceptance time be t, direction s and midpoint m. Each fixed-endpoint outcome uses a simple signed change. A missing or stale future endpoint drops only that label. These measurements carry no assumed fills.

$$
R_h = 10^4 s (m_{t+h}/m_t - 1)
$$

Within a preceding five-minute window, the depth-weighted midpoint minus the midpoint, in basis points, equals half the spread in basis points times normalized bid-minus-ask depth. At one-second observations j, denote bid and ask prices by b and a, and visible quantities by B and A. For a set W of valid endpoints define

$$
D_W = \frac{s}{|W|}\sum_{j\in W} 10^4 \frac{a_j-b_j}{2m_j} \frac{B_j-A_j}{B_j+A_j}.
$$

A negative value means the queues lean against the accepted direction. The same sign applied to a long and a short therefore represents the same economic condition. Queue size can predict a subsequent tick [7]. That observation alone does not imply that a large order can monetize it over thirty minutes.

### Flow and trade direction

The order-flow measure accumulates price-aware changes in displayed supply and demand [8]. We divide the signed sum by the sum of absolute event contributions. Same-price positive depth changes supply a second proxy for replenishment. Cancellations, executions and the return of a previous price level do not identify unique shares. Only top-of-book evidence enters the test.

A trade above or below the last strictly earlier valid midpoint receives a positive or negative sign. Ties at the midpoint and stale quotes are unclassified. At NVDA breakout windows, the native side covered 75.9% of shares in aggregate, the quote test covered 89.6%, and both classified 75.2%. Agreement reached 99.8% by volume on that overlap. Agreement there cannot establish accuracy for unlabeled shares. The analysis uses the inferred series and separately audits the direct signs.

[Feature definitions](FEATURES.md) specify the windows, units, signs, exclusions and prior-session calculations. None of the future excursions, exit reasons or realized execution costs enter the decision.

<!-- page -->

## 3. Parent orders, risk and shortfall

### Target and release

Let M be the signal midpoint, A the requested dollar ceiling and v the root-mean-square of up to 30 completed one-minute log returns, with at least ten observations. The original scaled risk budget is USD 25,000. We apply it to the larger of 80 basis points and projected 30-minute volatility. The target in shares is

$$
Q=\left\lfloor\min\left(75000,\frac{10^7}{M},\frac{25000}{M\max(0.008,\sqrt{30}\ v)},\frac{A}{M}\right)\right\rfloor.
$$

Our reference uses A equal to USD 2 million. At elapsed fraction u of the 300-second window, a front-loaded schedule releases a cumulative fraction of the target. The scheduler credits the current step, caps release at Q and limits entry using 5% of already observed eligible Nasdaq print volume. Neither future volume nor a predicted end-of-window book is available.

$$
F(u)=1-\frac{\sinh(2(1-u))}{\sinh(2)},\qquad 0\leq u\leq 1.
$$

After the first decision a new decision is possible on a book-state change at least 500 ms after the prior decision, with at most one child outstanding. The request is bounded by remaining released shares, exposure and 25% of the executable side. We cross the ask to buy and the bid to sell. An entry spread above 8 bp blocks the request. At the 500 ms arrival, the latest available valid quote must meet the 2 bp protection collar before slippage. An adverse 1 bp adjustment is then applied on each side. A rejected child receives no delayed fill.

### Depletion and liquidation

At each side and price, fills debit the accessible fraction of displayed size. At a revisit, half of the 25% fraction of observed same-price size reductions may retire earlier debit, down to zero. There is no bank of unused past turnover. Persistent displayed quantity cannot be consumed repeatedly. This explicit counterfactual is only one possible response of the book to our participation.

The first fill midpoint anchors the 80 bp stop, 160 bp target and 1,800-second time limit. The original risk process checks one-second marks and starts terminal liquidation 91 seconds before close if needed. A child already in flight can arrive after a trigger. Further entry decisions are prohibited. Liquidation uses the same latency, price collar and depletion ledger with urgency in place of the entry schedule and volume cap. The paced alternative initially limits liquidation to 10% of observed volume, relaxing after five minutes. Unresolved inventory invalidates a result.

No hidden, deeper or off-venue shares are invented. The historical tape cannot show how liquidity providers would have reacted to a new large order.

<!-- page -->

## 4. Two ledgers and two impact scenarios

### A cash bridge with no duplicated spread

For q completed shares, let P and L be the realized simulated entry and liquidation notionals, including slippage. C is commission and B is borrow. Each filled child costs the larger of USD 0.35 and USD 0.008 per share. Shorts accrue a 10% annualized cost on matched FIFO lots for actual elapsed time using 365.25 days per year. Net cash profit is

$$
\Pi_0=s(L-P)-C-B.
$$

The separate midpoint ledger evaluates the same quantities at each fill midpoint. Subtracting spread, slippage, fees and borrow from that ledger reproduces net cash. For a decision midpoint M and trigger midpoint H, the total shortfall before fees and borrow can alternatively be split into entry and liquidation. Positive shortfall reduces profit.

$$
s q(H-M)-\Pi_0=s(P-qM)+s(qH-L)+C+B.
$$

This identity uses filled shares only. The signed mark on the unfilled portion is reported separately as a hypothetical missed gain or avoided loss. No missed gain enters realized cash. All principal denominators are actual entry dollars. Break-even additional cost is 10,000 times total base net divided by total entry dollars.

### Incremental impact

The first scenario uses the prior 20-session mean Nasdaq daily volume and mean daily realized volatility, requiring five earlier sessions. Volatility derives from the square root of summed squared one-second returns. On each leg j, let cumulative filled shares be q and fill midpoint be m. The cash charge is

$$
I_Y=Y\frac{\widehat{\sigma}}{\sqrt{\widehat V}}
\sum_{j}\sum_i m_{ji}\left(q_{ji}^{3/2}-q_{j,i-1}^{3/2}\right).
$$

The second scenario uses each leg’s realized executed notional N and the Nasdaq shares V printed from decision to final entry fill or from exit trigger to last liquidation. This is a retrospective cost stress. At K equal to 25 it can be particularly severe when a fast liquidation represents a large fraction of prints.

$$
I_K=10^{-4}K\sum_j N_j\sqrt{q_j/V_j}.
$$

Each overlay is deducted separately from base cash. Neither is a measurement of causal market impact. The coefficients describe scenarios, including potential misspecification of volume and response shape [9]. The daily overlay uses 158 dates. K normally covers all 163. One small clock-trend exit had zero prints in 0.63 seconds. Its base cash remains. The corresponding K aggregate is unavailable.

<!-- page -->

## 5. Decisions and statistical design

### Fixed rules and estimated forecasts

The first comparison requires positive signed five-minute order-flow imbalance and same-price additions. A second fades failed acceptance. At 13:30 a trend policy requires NVDA and CRWV 30-minute changes and NVDA five-minute order flow to agree. An absorption rule instead fades flow when the five-minute price move fails to confirm and additions lean the other way. The portfolio takes the book-confirmed morning opportunity first and otherwise permits the afternoon trend. Only one parent can open per strategy and session.

The conditional forecast uses twelve predictors [10]. Ridge regression with penalty 20 and an unpenalized intercept estimates either the signed 30-minute gross markout or the realized five-minute parent’s net basis points after Y equal to 0.5. A depth-two regression tree with at least 15 observations per leaf uses the same net target. A constant net forecast and a version of net ridge omitting four flow variables serve as controls.

Before August, September, October and November, fit using all eligible earlier decisions except the last preceding session. Training counts are 62, 77, 93 and 108. The scoring counts are 15, 17, 14 and 9. Imputation medians and population standard deviations come only from the eligible training fold. No labels cross a session boundary. Within-session training and testing never mix.

For the gross model, subtract the training mean gap between the gross markout and the impacted realized outcome. This translation absorbs timing, protective exits and costs. Select if the forecast net score exceeds one tenth of projected 30-minute volatility in basis points. That hurdle is fixed. At smaller request sizes we keep the same selected dates, isolating execution from prediction.

### Statistical unit and decision rule

The confirmatory standard was defined for internal nomination only. Require at least 15 later trades, positive P&L under both impact scenarios in both later periods, and a positive simultaneous 95% lower bound on incremental mean daily P&L at Y equal to 0.5 against the five-minute parent. Ten initial comparisons include the volatility allocation sensitivity. A wider family adds post-screen rules, the ten-minute schedule and cash.

Resample the complete vector of daily outcomes jointly in circular blocks of five sessions, including idle days. Use 3,000 draws with seed 120626. The 95th percentile of the maximum absolute centered deviation divided by each contrast’s bootstrap standard deviation gives a common critical value. We also examine three- and ten-session blocks. This single-step procedure follows the logic of joint inference [11,12]. It conditions on the fitted forecast paths. It cannot undo previous data reuse, refit uncertainty or unrecorded research choices.


<!-- page -->

## 6. The economic life of the breakout

At one minute the signed midpoint change averaged -1.89 bp. At five minutes it averaged +1.87 bp with a median of -0.57. At 30 minutes it reached +17.94 bp, with a pointwise block interval of +4.96 to +31.22. At an hour the mean slipped to +12.82 bp with bounds of -2.55 and +28.18. We did not select the endpoint from the curve. Thirty minutes was already the time limit of the strategy.

![Signed changes after acceptance, overall and by direction](../../results/alpha/figures/01_horizon.png)

*Figure 1. At each horizon the endpoint is measured from signal time. The band resamples days. Repeated marks along a single price path are dependent.*

After paying the entry price, the remaining move to that fixed 30-minute midpoint averaged 15.31 bp over five-minute entries and 13.51 bp over ten-minute entries. Moving the endpoint to 30 minutes after the quantity-weighted entry time gave 16.12 and 12.65 bp. Measuring from completion of the last child gave 14.77 and 14.58 bp. These descriptive endpoints exclude actual exit costs and do not replicate the protective stop.

Across 120 entries the fixed 30-minute move on filled shares was worth USD 345,656. Taking the actual trigger instead changed it by -3,142. Entry and liquidation at the respective fill midpoints reduced the remaining USD 342,514 by 60,369. The midpoint ledger thus earned 282,145 before spread (23,242), adverse slippage (42,323), commissions (37,972) and borrow (537). Independently computed cash agreed within a fraction of a cent.

The residual 8.41 bp is the amount available for all additional costs. On the 158-date common sample, Y equal to 0.5 took USD 73,392 out of USD 165,763. The break-even Y was 1.13. On all 163 dates the participation model broke even at K equal to 23.18. K equal to 25 left a loss of USD 13,993.

<!-- page -->

## 7. Why the short book looks different

There were 60 accepted opportunities on each side. Shorts made USD 185,170 after direct costs, while longs lost USD 7,100. The gap started before trading. At 30 minutes the average signed change was 24.54 bp on shorts against 11.33 on longs. Midpoint timing cost averaged USD 267 per short and 739 per long. Mean five-minute quoted spreads were slightly wider for shorts, 1.23 versus 1.15 bp. A cheaper visible spread cannot account for the difference.

![Breakdown of long and short contributions and monthly net](../../results/alpha/figures/02_direction.png)

*Figure 2. Filled shares are held fixed along each side’s bridge. The monthly chart ends on 20 November, when the cumulative result was already heavily concentrated.*

| Trigger | Long trades | Long net, USD | Short trades | Short net, USD |
| --- | ---: | ---: | ---: | ---: |
| Stop | 12 | -145,174 | 8 | -97,736 |
| Target | 6 | 133,814 | 5 | 120,470 |
| Time | 42 | 4,261 | 47 | 162,436 |

*Table 3. The substantial difference lies in exits at the time limit. Trigger type is an outcome, unavailable when ordering.*

November contributed USD 117,205 of the short net. An explanatory regression on after-impact basis points controls for month, queue sign, projected volatility, spread, log executable depth, trade pressure, elapsed time, gap and current and prior returns. The adjusted short coefficient was +4.55 bp with an approximate 95% interval of -20.90 to +30.00. Excluding November gave +2.42 bp (-24.07 to +28.92). Calendar-day score covariances use four Bartlett lags, with zero scores on idle days. With 117 usable observations, substantial direction effects of either sign remain compatible with the data. There is little support for discarding longs.

<!-- page -->

## 8. Other opportunities and allocation

We first asked whether better confirmation or an opportunity outside the opening would improve returns without fitting a model. The five-minute markout on failed confirmations was +1.37 bp, rising to +4.46 bp at thirty minutes. Enough of the larger moves went against larger positions or changed before liquidation that midpoint cash was negative even before direct costs. Confirmation by the other stock and NVDA order flow performed worse. The signed 30-minute change averaged -7.97 bp across 49 synchronized afternoon trends.

| Policy | Trades | Base net | Y = 0.5 | K = 25 | Room, bp |
| --- | ---: | ---: | ---: | ---: | ---: |
| Five-minute reference | 120 | 178.1 | 92.4 | -14.0 | 8.41 |
| Book confirmation | 88 | 113.2 | 55.7 | -27.3 | 7.28 |
| Failed breakout reversal | 38 | -54.5 | -72.6 | -114.4 | -8.36 |
| Afternoon trend | 49 | -82.7 | -106.8 | -168.7 | -11.93 |
| Afternoon absorption | 16 | 5.6 | 1.2 | -19.2 | 2.93 |
| Exclusive portfolio | 105 | 78.4 | 12.4 | -93.2 | 4.34 |
| Volatility sizing | 120 | 144.0 | 78.6 | -7.1 | 8.56 |
| Clock trend, exploratory | 163 | 14.6 | -83.7 | -288.1 | 0.51 |
| Clock with opposing queue | 152 | -17.4 | -90.4 | -291.9 | -0.70 |

*Table 4. USD thousands. Base and K use all 163 dates. Y uses the common 158. The last two policies were specified after reviewing earlier results.*

### Does another opportunity diversify the book?

The daily correlation between book-confirmed morning trades and synchronized afternoon trades was -0.067. The morning leg had priority, so we skipped 32 conflicting dates. On the 17 newly active days the afternoon leg lost USD 34,751 before additional impact and 43,282 after Y. Low correlation was insufficient compensation for a negative incremental mean.

### Does changing exposure solve the problem?

Halving the USD 2 million ceiling when predecision volatility exceeded its trailing median reduced full-sample drawdown from USD 89,176 to 63,702 and increased annualized daily Sharpe from 1.66 to 1.77. Aggregate net fell by USD 34,107. In the later sample the adjusted rule trailed the reference even on Sharpe, 2.23 versus 2.48 before extra impact. The result makes a case for studying risk relief separately from forecasting.

High and low depth regimes, measured against the preceding 20 accepted observations with at least ten available, each contained 55 decisions. Net under Y was USD 82,718 and 787 respectively. Applying the same split to share volume produced 42,250 and 41,255. This difference motivates keeping depth and activity as distinct diagnostics. Neither comparison justifies choosing a new filter.


<!-- page -->

## 9. Selection versus prediction

Each conditional forecast was scored on all 55 later breakouts before applying the hurdle. The full net ridge achieved rank correlation 0.167 with realized after-impact basis points. Its selected trades averaged +23.00 bp and rejected trades +3.07 bp. Yet its squared error exceeded the training-mean benchmark by 9.1%. Ranking a few opportunities well and calibrating the expected magnitude are different tasks.

| Forecast | Selected | Error ratio | Rank correlation | Calibration slope |
| --- | ---: | ---: | ---: | ---: |
| Gross ridge | 19 | 1.124 | 0.168 | 0.301 |
| Net ridge | 20 | 1.091 | 0.167 | 0.044 |
| Shallow tree | 20 | 1.019 | 0.202 | 0.321 |
| Net ridge without flow | 12 | 1.204 | -0.150 | -0.783 |

*Table 5. Mean squared error divided by the expanding training-mean error for the same target. Gross ridge targets the signed markout. The others predict the after-impact result. Calibration slopes regress realized outcomes on forecasts with an intercept.*

The constant net forecast never cleared the volatility hurdle. Removing the flow variables hurt the retrospective ranking, although the full feature set still forecast poorly in absolute terms. There were too few decisions to justify a wider search over model architectures or penalties.

![Paired dollar comparisons and intervals](../../results/alpha/figures/03_paired.png)

*Figure 3. The comparison uses USD per day under Y equal to 0.5 and includes days on which a selected policy stayed in cash. No interval excludes zero.*

Gross ridge gained USD 322 per calendar session over the reference, with a simultaneous interval of -1,475 to +2,118. Net ridge lost 98 (-2,639 to +2,442). Holding fixed the exact number of selected breakouts in each month and direction, random subsets matched or exceeded the respective Y results in 35.5% and 27.0% of 3,000 draws. These are conditional diagnostics. Exchangeability within month and direction is an assumption.

<!-- page -->

## 10. How much room is left for costs?

The institutional reference earned 13.53 bp before incremental impact during August to November, well above its 8.41 bp across all dates. Reusing the full-history number as the comparison for a model that traded only the later period would overstate improvement.

| Policy | Trades | Mean USD m | Base USD k | Y USD k | K USD k | Room, bp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Five-minute ORB | 55 | 1.86 | 138.6 | 101.3 | 38.5 | 13.53 |
| Ten-minute ORB | 55 | 1.90 | 152.7 | 114.1 | 60.8 | 14.63 |
| Gross ridge | 19 | 1.76 | 139.3 | 126.7 | 111.4 | 41.57 |
| Net ridge | 20 | 1.78 | 106.3 | 93.5 | 72.6 | 29.89 |
| Shallow tree | 20 | 1.88 | 98.7 | 84.6 | 64.2 | 26.26 |
| Opposing queue | 25 | 1.96 | 125.2 | 106.9 | 75.3 | 25.54 |

*Table 6. Identical 79-session calendar. Y equals 0.5 and K equals 25. The opposing-queue rule was defined after inspecting the sample.*

![Per-dollar headroom and absolute P&L over requests](../../results/alpha/figures/04_capacity.png)

*Figure 4. Each policy keeps its own selection fixed across five request sizes. The horizontal axis is the maximum request. Risk and liquidity can reduce the executed amount.*

The gross model’s 37.81 bp under Y compared with 9.89 bp for ORB. The paired difference of 27.92 bp has a pointwise interval of +1.80 to +58.32, but a joint interval of -13.07 to +68.92 across the 13 alternatives with at least 15 trades. Net ridge earned 26.29 bp under Y. Its higher return per dollar coincided with fewer dollars put to work and lower total profit. Both findings matter to a capital allocator.

<!-- page -->

## 11. Execution stress and persistence

The net ridge selected eleven shorts and nine longs. In August to September it earned USD 15,181 under Y and 2,771 under K. In October to November it earned 78,313 and 69,784. The shallow tree also remained positive in both periods, but neither had a positive simultaneous lower bound relative to ORB. Gross ridge lost 4,789 and 11,056 in the first period under the respective overlays. All three failed at least one required test.

![Changes in net profit under separate execution contracts](../../results/alpha/figures/05_execution.png)

*Figure 5. The depth haircut halves displayed size at decision and arrival, including depletion evidence. No renewal retains prior debit. A paced exit limits sales or purchases using observed prints. Each stress is applied separately.*

Increasing latency from 500 ms to one second reduced the net ridge’s base result from USD 106,297 to about 67,200. Halving displayed depth reduced it to about 66,800. Charging another full observed spread on all stop liquidations, at the trigger spread and keeping fills fixed, reduced it to 105,640. That last exercise isolates a small cash shock. It does not recreate a market in which other traders are also rushing to exit.

Reusing the historical router replays revealed a further distinction. Delaying the start by five minutes lowered Y-adjusted net ridge P&L from 93,494 to 51,577. The same delay moved the five-minute reference from 101,268 to 103,034 on the later dates. Across the entire history, delayed reference base net fell from 178,070 to 89,166. A delayed start changes both the entry path and the first-fill-based exit clock.

At unchanged selection, an even schedule returned USD 103,595 for the reference under Y and the spread-adaptive schedule 98,887. Neither schedule reliably beat the front-loaded benchmark. The observed choice of days mattered more here than modest schedule changes.


<!-- page -->

## 12. An alternative explanation for the size curve

At a USD 100,000 request the reference grossed 17.44 bp on the later dates. Commissions absorbed 14.41 bp. Spread, slippage and borrow absorbed a further 3.12 bp. Base net was a loss of USD 44. At USD 2 million the gross edge was similar at 18.33 bp, yet the fee burden fell to 1.69 bp. The observed improvement with size could therefore come from charging the minimum to hundreds of tiny children.

The archived liquidity study had already simulated a minimum entry request of 44 shares. The threshold follows from the fee schedule, since 0.35 divided by 0.008 is 43.75. The floor applies to requests until the final five seconds, while actual fills can still be smaller. We transferred eight fixed breakout selection masks to seven pairs of existing parent contracts.

![Small-ticket fee ablation and large-ticket deployment](../../results/alpha/figures/08_commissions.png)

*Figure 6. The left panel reprices each existing fill path at the original per-share fee with and without the minimum. The right panel separately indexes deployment and after-impact profit to the standard policy.*

On 55 breakouts, batching raised small-parent net under Y from -500 to +6,740 USD. The paired gain was USD 91.64 per session with a simultaneous 95% interval of 58.98 to 124.30 across 56 execution contrasts. Removing only the minimum while preserving each route’s actual simulated fills left 6,911 and 7,091 respectively. The premium difference explains about 97.5% of the gain. This diagnoses a fee convention. An actual broker schedule would need independent verification.

At USD 2 million, average entry fell from USD 1.862 million to 1.322 million. Net after Y slipped from USD 101,268 to 99,788 despite reduced commission. Under K the smaller inventory improved net from 38,536 to 53,447. The trade-off between access and participation matters at large size.

<!-- page -->

## 13. A queue result discovered after the screen

After reviewing all three periods, we examined a symmetric rule that accepted a breakout only if its signed five-minute displacement was negative. It retained 50 signals and made USD 160,874 before extra impact. It earned USD 123,705 under Y and 73,807 under K. On 25 later trades its Y gain relative to ORB averaged only USD 71 per day, with simultaneous bounds of -2,613 and +2,755 in the enlarged comparison. Matching on month and direction yielded at least its profit in 18.6% of draws.

Mean signed 30-minute changes were 25.41 bp against the queues and 12.60 bp otherwise. The gap of 12.81 bp had a block interval from -14.47 to +41.98. Average adverse excursion was milder, -37.27 versus -52.05 bp, while timing costs were similar at USD 500 and 505. A second rule conditioning on lower trade pressure was positive in aggregate but lost USD 15,722 under K in August to September.

![Period stability in pre-trade characteristics](../../results/alpha/figures/09_stability.png)

*Figure 7. Each cell re-ranks the predictor and the realized net outcome within its period. Late-period slopes were examined during feature discovery.*

The 35-feature screen considered both the 30-minute markout and realized net basis points after Y. Event OFI, inferred pressure and same-price additions had net rank correlations of -0.115, -0.165 and -0.032. Instantaneous displacement was +0.022. The five-minute average was -0.258. The strongest association occurred in the first 240 seconds of that window, ending at the initial break. Its rank correlation was -0.299 and its within-screen adjusted p-value was 0.029. Constructing the split after reviewing the pattern introduces additional selection beyond those 70 comparisons.

<!-- page -->

## 14. Falsifying a timing explanation

The pre-confirmation signal was negative on longs (-0.282) and shorts (-0.319). Omitting one month at a time produced correlations from -0.396 to -0.235. Removing the five most extreme absolute after-impact returns gave -0.296. An explanatory regression controlling for side, month, spread, volatility, volume, depth, trend, trade pressure, time and gap associated a one-standard-deviation increase with -28.43 bp of realized net. The fixed-endpoint contribution alone was -26.62 bp on the same entry-dollar denominator. Little of the fitted relationship came from lower mechanical fees.

![Comparing the pre-confirmation feature to neighboring windows](../../results/alpha/figures/06_forecast.png)

*Figure 8. Left intervals cover six timing measures across five combinations of stock, clock and label. Right intervals cover twelve univariate forecasts and four multivariate benchmarks. Both analyses are retrospective.*

A one-variable monthly ridge with the original penalty reduced later net forecast MSE by 7.31% against a training-only constant. Its forecast rank correlation was 0.415. The pointwise gain interval was +3.13% to +12.91%. Simultaneous bounds widened to -0.46% and +15.08% (adjusted p = 0.064). The preceding five-minute interval and prior-session clock match increased error by 1.59% and 4.53%. Using only the confirmation minute reduced it by 1.10%. These comparisons justify further measurement without establishing a tradable premium.

The midpoint result weakened on other samples. For 120 NVDA breakouts, the correlation with the 30-minute markout was -0.197. At 812 hourly momentum anchors it was +0.019. On CRWV it was -0.064 across 75 observed breakouts and -0.028 at 652 hourly anchors. All dates within a stock were resampled as clusters. CRWV had fewer fresh endpoints and the stocks share market conditions. This is a useful falsification, with limited power to test generality.

An opposing queue might reveal a price move that persists despite displayed resistance. It might also reflect selection on a first passage, different inventory conditions or a transient price path. Displayed quotes cannot distinguish these accounts. A stronger causal interpretation would require additional evidence.


<!-- page -->

## 15. Would the earlier data have picked it?

The initial timing comparison left out many features that had helped generate the hypothesis. A [subsequent audit](SELECTION_AUDIT.md) returned to all 35 screening variables and three additional timing measures. Fitting each separately to two outcomes gave 76 forecasts. We added the four earlier multivariate models and two procedures that select a predictor afresh each month. All use the same 55 decisions and one-session embargo.

![Sensitivity to training-only selection and the composition of the estimation sample](../../results/alpha/review/selection.png)

*Figure 9. The upper three intervals on the left hold predictions fixed while varying the scope of inference. The last row repeats selection within training. Right, each omission also refits the monthly models.*

For net returns the strongest absolute training rank correlation belonged to quote update frequency before August and to the preceding five-minute price move before September. The queue measure ranked third both times. It ranked first before October and November. Following those historical choices reduced squared error by 2.53%, against 7.31% for specifying the queue measure throughout. Choosing separately for the gross markout increased error by 0.19%.

Allowing for all 82 comparisons widened the queue interval to -1.93% through +16.55% (adjusted p = 0.159). No forecast had a positive simultaneous lower bound using three-, five- or ten-day blocks. Refitting after omitting July reduced the gain to 1.93% even though every scoring day remained. Omitting November left 8.69%. That contrasts with the gross model's dependence on November for profit.

Giving different training weeks different weights also produced some losses against the constant. The central 95% of gains ranged from -1.31% to +11.82% when only training was perturbed. This is a measure of fit sensitivity. The numerical advantage merits recording the predictor on new dates, with no new historical trading rule.

<!-- page -->

## 16. Tail dependence and capital

The top five profitable days accounted for 41.9% of positive cash under Y for the reference, 70.9% for gross ridge and 64.2% for net ridge in the later sample. Removing those five days within each strategy turned every active result negative. A few large winners can be the mechanism of trend following. Removing them is a stress test, with no suggestion that those sessions were invalid.

![Cumulative August to November performance under daily square-root impact](../../results/alpha/figures/07_equity.png)

*Figure 10. The chart samples cumulative Y-adjusted results every five sessions. Drawdowns use the high-water mark of the underlying daily-close path.*

| Later sample | Sharpe | Win rate | Profit factor | Drawdown, USD k | Worst 5% mean, USD k |
| --- | ---: | ---: | ---: | ---: | ---: |
| Five-minute ORB | 2.48 | 54.5% | 1.61 | 59.7 | -16.8 |
| Gross ridge | 3.68 | 57.9% | 3.78 | 22.2 | -9.5 |
| Net ridge | 3.43 | 60.0% | 3.12 | 22.2 | -9.5 |
| Shallow tree | 2.95 | 70.0% | 2.62 | 17.6 | -12.5 |
| Opposing queue | 3.56 | 60.0% | 2.99 | 15.7 | -9.4 |

*Table 7. Base net before incremental impact. Sharpe uses the sample standard deviation of all 79 daily P&Ls, a fixed capital denominator, zero cash yield and a square-root-of-252 convention. Drawdowns are positive loss magnitudes. The tail includes fractional mass at the 5% boundary.*

Net ridge reduced average time-weighted exposure to USD 30,419 from 86,057. Peak exposures were still USD 2.023 million and 2.027 million. Against a hypothetical USD 2.5 million reserve, the respective Y-adjusted returns were 3.74% and 4.05% for the period. Multiplying the reserve by ten divides these returns by ten. Neither idle capital nor a historical peak plus drawdown determines required margin, future loss or access to short inventory.

<!-- page -->

## 17. Interpretation and decision

### What survived scrutiny

The five-minute reference has positive simulated base profit. Its original five-session bootstrap interval for mean daily P&L of -417 to +2,624 USD spans zero. A reasonable change of impact functional form can eliminate the historical profit. Larger simulated orders also changed the signal sample and the incidence of minimum charges. The favorable historical size curve cannot be attributed to a stronger forecast alone.

The strongest initial selection by stressed dollar profit was gross ridge. Its near-complete dependence on November is decisive for interpretation. Omitting that month left USD 2,595 under Y, against USD 126,666 including it. Net ridge retained USD 39,649 after the same omission, was positive under both overlays in each period and raised the per-dollar cushion. Its nine long entries lost USD 282 in aggregate before additional impact. Eleven shorts accounted for all its net gain. Even the apparently more balanced selector carries substantial directional risk.

Using the ten-minute parent as a second control changes the ranking again. It underperformed over all 163 days but earned USD 114,100 after Y in the 79 later sessions. That exceeds the net ridge and opposing-queue results. There is no reliable evidence for replacing the baseline with a learned trading rule. Trading zero dollars remains the defensible production decision.

### What the evidence cannot establish

This history represents two selected stocks and one exchange. The conditional tests can be affected by a common market shock, a small number of overnight gaps, the first-break condition and the particular price path used for exits. The queue mechanism is inferred. The arrival process, liquidity retirement and cost scenarios are models. Broker acknowledgments, actual fills and a causal estimate of our own price impact are absent. Daily-close drawdown misses intraday excursions. Missing marks affect isolated exposure seconds on some alternatives. All exceptional cases remain in the audit.

The data have influenced prior searches and the construction of later diagnostics. Monthly fitting prevents future labels from entering those fits. It does not restore the independence of the research program. Joint intervals account for explicitly enumerated comparisons under a dependent resampling scheme. They do not correct for every earlier research decision or a regime that never appeared in these months.

### What happens next

We froze one continuous pre-confirmation forecast, with no entry rule, at the historical endpoint. Its [prospective protocol](PROSPECTIVE_PROTOCOL.md) requires a new calendar of 252 regular sessions, at least 150 valid predictions and a positive lower confidence bound on relative forecast improvement with gains in both halves. A pass would motivate a separate trading test. Actual implementation would also require a credible fee schedule, observed execution costs, borrow evidence and a new execution mandate.

The most valuable next observation is a forecast recorded before an unseen outcome. The most actionable current result is a check on child-order minimums. The research does not establish deployable alpha.

<!-- page -->

## References and replication

### Prior work and primary records

[1] [NVDA and CRWV cointegration study](../cointegration.md). Earlier tests of equilibrium stability and two-stock convergence.

[2] [Audit of NVDA-confirmed CRWV continuation](../continuation_audit.md). Timing, trade membership and the dependence of apparent returns on quote selection.

[3] [CRWV passive-entry replay](../passive_mbo.md). Previously available order-level coverage and queue limitations.

[4] [Autonomous Databento research](../autonomous_research.md) and [historical evaluation](../FINAL_HOLDOUT_EVALUATION.md). The earlier signal search and the small-order archive.

[5] [Institutional capacity](../institutional/REPRODUCIBILITY.md) and [liquidity study](../liquidity/LIQUIDITY_STUDY.md). The original execution experiment, cost definitions and private checkpoint dependencies.

[6] Databento. [Nasdaq TotalView-ITCH specifications](https://databento.com/docs/datasets/xnas-itch), [market by price at one level](https://databento.com/docs/schemas/mbp-1) and [field conventions](https://databento.com/docs/conventions). The empirical input is the locally licensed historical extract. Documentation supplies schema context.

### Market microstructure and inference

[7] Gould, M. D. and Bonart, J. [Queue imbalance as a one-tick-ahead price predictor in a limit order book](https://arxiv.org/abs/1512.03492). The forecast horizon here is materially longer.

[8] Cont, R., Kukanov, A. and Stoikov, S. [The price impact of order book events](https://arxiv.org/abs/1011.6402). Motivates the event-flow definition. We normalize it over the trailing window.

[9] Zarinelli, E., Treccani, M., Farmer, J. D. and Lillo, F. [Beyond the square root](https://arxiv.org/abs/1412.2152). Motivates examining size and participation separately.

[10] [Design](../../configs/alpha/design.json), [feature contract](FEATURES.md), [monthly estimation settings](../../configs/alpha/estimation.json) and [research log](RESEARCH_LOG.md). These identify initial and retrospective comparisons.

[11] White, H. (2000). [A reality check for data snooping](https://www.ssc.wisc.edu/~bhansen/718/White2000.pdf). Econometrica 68, 1097–1126.

[12] Romano, J. P. and Wolf, M. (2005). [Stepwise multiple testing as formalized data snooping](https://www.ssc.wisc.edu/~bhansen/718/RomanoWolf2005.pdf). Econometrica 73, 1237–1282. The study uses a single-step maximum statistic.

### Research record

The [aggregate tables](../../results/alpha/tables/), [experiment registry](../../results/alpha/experiment_registry.jsonl) and [reproduction guide](REPRODUCIBILITY.md) accompany this paper. The [validation report](VALIDATION.md) distinguishes historical reconciliation, mathematical tests and unresolved data limitations. The [data plan](ADDITIONAL_DATA.md) prioritizes forward observations and broker evidence.
