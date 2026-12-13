# Strategy walkthrough: from a breakout to a completed trade

This is the practical companion to the research papers. It explains the five-minute reference strategy and its gross-return ridge filter in the order that decisions occur. All examples below are invented for teaching, not individual historical trades.

## 1. What exactly am I trading?

Only NVDA. CoreWeave is a source of information, not a second position. The strategy attempts at most one parent order per day. The reference accepts every qualifying opening-range breakout; the gross ridge candidate accepts a subset of those same signals.

| Time | Decision |
|---|---|
| 09:31–09:45 ET | Observe 15 exact minute-end midpoints. |
| 09:46–11:30 | Find the first midpoint strictly outside that range. |
| One minute after first break | Confirm that the price is still beyond the same boundary. Otherwise skip the day. |
| At confirmation | Reference: request a trade. Ridge candidate: calculate features and apply its forecast filter first. |
| Next five minutes | Build the position with child orders, subject to execution constraints. |
| After first fill | Monitor stop, target, time limit and session liquidation; cancel further entry when an exit triggers. |

The range must be at least 10 basis points wide and all 15 opening observations must be valid. One basis point is 0.01%.

### Example

Suppose the opening range is USD 199–201. At 10:00 the midpoint is 201.10 and at 10:01 it is 201.25. The long signal is confirmed at 10:01. Had the second price been 200.95, the original strategy would skip the day, not wait for another breakout.

[Actual signal code](src/ai_hft/strategy/opening_range.py)

## 2. The optional prediction filter

The reference trades a confirmed breakout without a predictive filter. The gross-return ridge candidate first asks whether the expected directional return is large enough to compensate for execution and risk.

These are its twelve inputs, measured at confirmation.

| Input | What it means |
|---|---|
| Strength | Distance beyond the opening-range boundary, in the trade direction. |
| Width | Size of the opening range. |
| Projected volatility | RMS of recent minute log returns scaled to 30 minutes. |
| Spread | Average bid–ask spread over the last five minutes. |
| Relative volume | Recent five-minute volume versus earlier same-clock windows. |
| Order flow imbalance (OFI) | Signed normalized pressure from changes in bid and ask quotes and sizes. |
| Refill | Signed imbalance of positive same-price displayed size changes. |
| Trade pressure | Signed imbalance among quote-classified executed shares. |
| Microprice | Five-minute average signed displacement of the depth-weighted price from midpoint. |
| Velocity | Directional return during the confirmation minute. |
| Peer move | Directional trailing CoreWeave return (up to 30 minutes). |
| Gap | Directional overnight midpoint change. |

Signed means multiplied by +1 for long and -1 for short where the feature definition calls for it. See the [exact feature definitions](reports/alpha/FEATURES.md).

The model is ordinary linear regression with a penalty on the squared coefficients:

$$
\min_{\beta_0,\beta}\sum_i(y_i-\beta_0-x_i^\top\beta)^2+20\|\beta\|_2^2.
$$

The intercept is not penalized. Missing feature values are filled with training medians and inputs standardized using training means and population standard deviations. The response for gross ridge is the signed midpoint return 30 minutes after confirmation, in basis points. This is not the realized trade return.

To decide whether to enter, subtract the average historical gap between that markout and realized simulated net return after the daily impact overlay. Then require:

$$
\widehat r_{gross}-\overline{(r_{gross}-r_{net})}_{train}>0.1\,\mathrm{rv30}.
$$

For example, if predicted gross return is 32 bp, the training-average gross-to-net gap is 12 bp, and projected 30-minute volatility is 100 bp, the adjusted score is 20 bp. The hurdle is 10 bp, so the candidate trades. A score of 8 bp would fail. These numbers are illustrative; the hurdle and the fitted model are not newly optimized here.

### When is the model fitted?

| Scoring month | Earlier training opportunities | Scored opportunities |
|---|---:|---:|
| August | 62 | 15 |
| September | 77 | 17 |
| October | 93 | 14 |
| November | 108 | 9 |

Each fit excludes the last preceding session and all current/future months. The model is fitted once before each scoring month. The historical feature screen nevertheless reused this archive, so this is chronological evaluation, not independent validation.

[Model code](src/ai_hft/alpha/evaluation.py) | [Estimation configuration](configs/alpha/estimation.json) | [Forecast notebook](notebooks/alpha/02_chronological_forecasts.ipynb)

## 3. How big is the order?

The original USD 25 risk-sizing budget was scaled to USD 25,000. The desired shares are the minimum of the scaled share, exposure and risk limits and the separate USD 2 million request ceiling.

$$
d=\max(0.008,\widehat\sigma_{1m}\sqrt{30}),\qquad
Q=\left\lfloor\min\left(75000,\frac{10^7}{m},\frac{25000}{md},\frac{2\cdot10^6}{m}\right)\right\rfloor.
$$

At a hypothetical midpoint of USD 200 and a risk scale of 1%, the risk limit allows 12,500 shares but the request ceiling allows 10,000. The desired order is therefore 10,000 shares. The actual fill can be smaller. The risk budget is a sizing input, not a guarantee of maximum loss.

The reference capital reserve is **USD 2.5 million**, the value used in the alpha study's estimation configuration. Keep the USD 25,000 sizing risk budget (1% of that reserve) and USD 2 million request ceiling fixed. The five-minute reference reached USD 2.030 million in peak inventory exposure; its illustrative stressed reserve was USD 2.221 million. On the USD 2.5 million reserve, the historical base return was 7.12%, with a maximum base daily-close drawdown of 3.57%. These are not verified margin requirements or risk guarantees. Changing reserve alone changes return denominators; changing the risk budget changes the orders.

[Reference capital configuration](configs/alpha/estimation.json) | [Capital efficiency table](results/liquidity/tables/capital_efficiency.csv)

## 4. How do I execute 10,000 shares?

Do not send the whole parent at once. The event router releases a front-loaded fraction of the desired quantity over 300 seconds:

$$
F(u)=1-\frac{\sinh(2(1-u))}{\sinh(2)},\quad 0\le u\le1.
$$

Here u is elapsed fraction of the entry window. After one minute about 34.5% of the target has been released by the schedule (before other limits).

At a child decision, entry quantity is further limited by the accumulated 5% causal venue-volume budget, remaining target, exposure room, and 25% of displayed depth on the side being consumed. A buy consumes the ask; a sell consumes the bid. If the ask shows 400 shares, at most 100 are requested against that depth before other constraints.

| Execution setting | Reference value |
|---|---|
| Entry duration | 300 seconds |
| Child decision spacing | At least 500 ms |
| Order latency | 500 ms |
| Maximum quote age | 2 seconds |
| Entry spread limit | 8 bp |
| Price collar | 2 bp adverse from decision-side quote, before slippage |
| Entry volume governor | 5% of observed venue volume |
| Depth fraction | 25% |
| Replenishment weight | 0.5 |

The simulator checks the latest available valid arrival quote, permits partial execution within its liquidity credit and applies 1 bp adverse slippage per side. Its per-price, per-side ledger debits consumed depth; observed same-price reductions can retire part of that debit. This is an assumed replenishment mechanism, not an observed response to the simulated orders. Unchanged displayed shares cannot be counted again indefinitely.

The five-minute reference averaged USD 1.764 million per entry; the ten-minute alternative USD 1.904 million. Longer entry increased quantity but reduced base profit on the full sample.

[Router code](src/ai_hft/liquidity/router.py) | [Liquidity notebook](notebooks/liquidity/01_signal_windows_and_execution.ipynb)

## 5. How do I get out?

The midpoint at the first actual fill anchors the risk rules. For a long, an illustrative first-fill midpoint of USD 200 gives a stop at USD 198.40 and a target at USD 203.20. For a short, the corresponding levels are USD 201.60 and USD 196.80.

The router checks one-second midpoint marks. It begins liquidation at the first of an 80 bp adverse move, 160 bp favorable move, 30 minutes from first fill or 91 seconds before the session close. The entry schedule is canceled, though an already in-flight child may arrive. Exits use the same latency, price protection and depletion accounting but the reference does not impose the entry volume governor on urgent liquidation.

A trigger is not a guaranteed fill price or guaranteed holding-time ceiling. The model retries exits until flat. Unresolved inventory invalidates the scenario.

## 6. How is profit calculated?

Suppose an illustrative long buys 100 shares at USD 200.02 and sells all at USD 200.82, with these prices already including slippage. The cash difference is USD 80. At USD 0.008 per share for each filled order (minimum USD 0.35), two 100-share fills cost USD 1.60. Net is USD 78.40 before extra impact. Do not subtract spread or slippage again from these already-adjusted prices.

The separate midpoint ledger subtracts spread, slippage, commissions and short borrow to arrive at the same cash figure. Short borrow is modeled at 10% annualized on matched FIFO lots for elapsed holding time.

Extra market impact is charged as a separate hypothetical scenario. For the daily model, average relative impact on a leg is proportional to

$$
Y\widehat\sigma\sqrt{Q/\widehat V}.
$$

The actual implementation charges incremental cumulative quantity costs on both legs using earlier-session volume and volatility estimates. The other scenario stresses realized execution-window participation. Neither is calibrated to live orders; the overlays are alternatives and do not change the simulated fill path.

## 7. What actually happened?

The comparable later evaluation contains 79 sessions and 55 confirmed opportunities. The reference trades all 55 and gross ridge selects 19.

| Policy | Base net USD | After daily impact USD | After participation stress USD |
|---|---:|---:|---:|
| Five-minute reference | 138,598 | 101,268 | 38,536 |
| Gross ridge | 139,277 | 126,666 | 111,369 |

The ridge candidate's additional cost tolerance is 41.57 bp versus 13.53 bp for the reference. That is aggregate base net divided by executed entry dollars, not a guaranteed profit per trade. Its mean daily incremental impact-adjusted profit is about USD 322, with a simultaneous interval spanning zero. Removing November leaves only USD 2,595 after daily impact. The stronger point estimate does not establish reliable alpha.

## 8. The final research conclusion is NOT a third trading rule

A separate one-variable model predicts impacted net returns from signed microprice displacement measured over the four minutes ending at the first break. It is issued only after confirmation. It is not the twelve-feature gross ridge and has no entry threshold.

The retrospective forecast reduced squared error by 7.31%, but its wider simultaneous confidence interval crosses zero. It is frozen for a 252-session prospective shadow test without orders or refitting. A successful forecast would require a separate trading evaluation.

[Prospective protocol](reports/alpha/PROSPECTIVE_PROTOCOL.md) | [Selection audit](reports/alpha/SELECTION_AUDIT.md)

## Where to go next

- Read [the short research summary](README.md) for the overall findings.
- Use [the execution notebook](notebooks/liquidity/01_signal_windows_and_execution.ipynb) to understand how the larger orders are built.
- Use [the forecasting notebook](notebooks/alpha/02_chronological_forecasts.ipynb) to understand the model comparison.
- Consult [the alpha paper](reports/alpha/RESEARCH_PAPER.pdf) for the complete statistical and economic analysis.

These examples are educational. All historical results are simulations on reused data, and no candidate passed the study's deployment criteria.
