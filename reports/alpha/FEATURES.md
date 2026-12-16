# Decision clock, signal definitions and measurement

The [historical specification](../../configs/alpha/design.json) and [estimation contract](../../configs/alpha/estimation.json) separate the signals tested first from the [subsequent controls](../../configs/alpha/followup.json). This guide distinguishes the information set at the order decision, the ex post response and the variables available for a future forecast.

## Time and eligibility

Dates are Nasdaq sessions in New York time. Intraday keys use absolute nanoseconds. The prepared `available` time may never precede either exchange time or capture time. The [sampling code](../../src/ai_hft/data/resample.py) joins backwards to the last available book update. Actions A, C, M and R, plus invalidations, enter the quote stream. Trade-only messages cannot refresh a stale book. An invalid observation or an exchange age over 2 seconds removes the quote. Each second ending at $t$ includes trades over $(t-1,t]$, with the opening instant included in the first bucket. The 23,399 endpoints run from 09:30:01 to 15:59:59. Only positive-size T records with `flags & 40 == 0` count toward print volume.

A signal uses only the prefix through the decision, including the completed endpoint. The [original rule](../../src/ai_hft/strategy/opening_range.py) takes the highest and lowest of the 15 exact minute-end midpoints at 09:31 through 09:45. All must exist. Width must reach 10 bp. At minutes 16 through 120 inclusive, the first fresh observation strictly outside this range fixes the attempted direction. At $t$ exactly one minute later, acceptance requires a fresh price strictly beyond the same boundary. An unconfirmed attempt exhausts the original opportunity. The separate failure rule trades against the attempt only if the price has returned inside the inclusive range.

For an accepted morning trade $s=+1$ on an upper break and $s=-1$ on a lower break. For a failure, $s$ denotes the proposed reversal. At 13:30 the stored afternoon row has $s=+1$ to keep the market features unsigned by any trade decision. The rule then chooses its side. For the later clock controls the sign is the trailing 30-minute direction at the anchor. NVDA is the sole instrument traded. CRWV enters peer measurements and falsifications only.

## The twelve forecast inputs

The historical feature extractor is [features.py](../../src/ai_hft/alpha/features.py). Let $m$ be the midpoint, $z$ the attempted boundary and $r_h=10^4\log(m_t/m_{t-h})$ with $h$ in seconds. A trailing five-minute sample uses the 300 grid points in $(t-300,t]$. Unless otherwise specified, quote averages use available points. The decision itself must be valid. A ratio with an absent or zero denominator is missing. No backward-looking feature uses an outcome from its own session.

| Field | Definition at acceptance | Units |
|---|---|---|
| `strength` | $10^4s\log(m_t/z)$, distance beyond the attempted boundary | bp |
| `width` | $10^4\log(H/L)$ from the opening endpoints | bp |
| `rv30` | $10^4\sqrt{30}$ times the root mean square of up to 30 completed one-minute log changes, requiring 10 valid changes | bp over 30 min |
| `spread` | Five-minute mean of $10^4(a-b)/m$ | bp |
| `relative_volume` | Five-minute volume divided by the mean over the same five minutes on up to 20 prior sessions, at least 5 required | ratio |
| `ofi` | Signed normalized event imbalance over five minutes, defined below | within ±1 |
| `refill` | Signed imbalance of same-price positive size changes | within ±1 |
| `pressure` | Signed quote-test imbalance among classified print shares | within ±1 |
| `microprice` | Signed five-minute average of the depth-weighted midpoint less the standard midpoint, relative to midpoint | bp |
| `velocity` | $s r_{60}$ over the confirmation minute | bp |
| `peer_move` | $s$ times the other symbol's trailing 30-minute log move, shortened to the first available grid time early in the session | bp |
| `gap` | Signed log change in bp from the prior session's 15:59:59 midpoint to today's 09:30:01 midpoint | bp |

The gap is a proxy. It can include corporate actions and lacks an official auction close. None of these variables measures a broad-market factor. The flow ablation removes `ofi`, `refill`, `pressure` and `microprice` from the same training folds. The response variables below are excluded from every input list.

## What a queue observation means

At book update $i$, use $b_i,a_i$ for quoted bid and ask prices and $B_i,A_i$ for displayed shares. The raw event contribution follows the price-aware convention in [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402).

$$
e_i=B_i\,1[b_i\ge b_{i-1}]-B_{i-1}\,1[b_i\le b_{i-1}]
-A_i\,1[a_i\le a_{i-1}]+A_{i-1}\,1[a_i\ge a_{i-1}].
$$

Use consecutive valid states at most two seconds apart, with the new state inside the window. The five seconds of extra history preceding the window allow an initial difference. The normalized feature is $s\sum e_i/\sum |e_i|$. The denominator measures book turnover in this statistic. It contains no trade volume. `ofi_60` restricts the transitions to the last minute. `updates_s` counts eligible transitions divided by 300, including zero net changes.

For `refill` sum the positive increases in quantity separately for bids and asks, retaining only transitions at the same price on the relevant side. Take $s$ times the difference divided by the sum. This is displayed supply change. MBP-1 cannot identify which orders were executed, canceled or newly submitted in response to a hypothetical parent.

For `pressure`, search for the last book message **strictly earlier** than each trade's availability. Reject an invalid state or an exchange age above two seconds. Classify a trade more than $10^{-8}$ above its midpoint as a buy and more than $10^{-8}$ below as a sell. Midpoint ties and unsupported observations remain unclassified. Take $s$ times classified buy minus sell shares divided by classified shares. `native_pressure` repeats this definition with B and A sides in the source. Compute differences using signed arithmetic. Their coverage fractions use all qualifying volume. An independent [sign audit](../../src/ai_hft/alpha/micro_audit.py) checks totals, timing and overlap. Agreement on the intersection cannot validate the unknown sides.

At a grid endpoint the signed queue imbalance and displacement are

$$
u_j=s\frac{B_j-A_j}{B_j+A_j},\qquad
d_j=10^4\frac{a_j-b_j}{2m_j}u_j.
$$

`queue_mean` and `microprice` average $u$ and $d$ over 300 seconds. `microprice_now` is $d_t$. `queue_sign_persistence` measures the fraction with $u<0$. `queue_early` averages displacement over $(t-300,t-60]$. `queue_last_min` averages it over $(t-60,t]$. The early window ends at the **first break**. Direction and eligibility are only confirmed at $t$. The historical [timing tests](../../src/ai_hft/alpha/timing.py) also use $(t-600,t-300]$, the previous day's same-clock window signed by the current side, and the unweighted early imbalance. For the prospective predictor require 240 of 240 valid early values. No comparable requirement is imposed on other research clocks.

## Other diagnostics

| Fields | Measurement |
|---|---|
| `side`, `elapsed_min` | Direction and minutes from the regular open |
| `break_magnitude`, `trailing_move`, `move5` | Signed log changes in bp from boundary to initial break, from 30 minutes earlier or start of day to decision, and over the last five minutes |
| `prior_ret`, `prior_rv` | Signed previous open-grid to close-grid log return, and unsigned square root of summed squared prior-session minute log changes, in bp |
| `rv5` | Square root of summed squared one-second log changes within the last 300 observations, in bp |
| `bid_depth`, `ask_depth`, `depth`, `marketable_depth` | Mean shares at each side, half the mean sum of both sides, and the mean size on the side consumed |
| `volume5`, `print_rate`, `signed_volume` | Five-minute shares, qualifying prints per second, and $s$ times quote-classified net buy shares |

These fields plus the forecast inputs and book diagnostics form the [35-variable screen](../../results/alpha/tables/feature_screen.csv). Ranks are calculated on the available feature and label pairs and recomputed in each complete-session bootstrap draw. Regimes for volatility, spread, depth, volume, previous volatility, width and relative volume use a shifted 20-breakout median with at least 10 prior observations. Prior-day and opening-gap directions use the unaligned market sign. Missing regimes are not assigned to the low bin.

## Policies, models and responses

[Rule construction](../../src/ai_hft/alpha/evaluation.py) and [execution](../../src/ai_hft/alpha/execution.py) are separate. The opening book rule requires both signed OFI and signed additions to exceed zero. The afternoon trend requires agreement between the two stocks' 30-minute moves and NVDA five-minute OFI. The absorption rule fades nonzero OFI when the five-minute return fails to confirm and additions have the other sign. Morning book confirmation has priority in the exclusive portfolio. The volatility rule halves the request above the previous 20 accepted signals' median `rv30`, requiring 10 priors. The pressure control uses a strictly lower value than the expanding median after 20 earlier accepted breakouts. The queue control requires negative five-minute displacement. The hourly policies choose the first qualifying nonzero trend among 10:30 through 14:30 hourly, either unrestricted or with opposing depth. Each policy permits at most one parent per day.

Models are fit monthly beginning in August. Exclude the last preceding session and all current or future months. Require at least 30 earlier paired outcomes. Training-fold medians impute missing inputs. Centering and scaling use the imputed training fold's mean and population standard deviation. Ridge minimizes the sum of squared residuals plus 20 times the sum of squared slopes. The intercept is unpenalized. The tree uses depth 2 and at least 15 observations per leaf. The gross model translates its forecast to net bp by subtracting the training mean of gross minus net. Take the trade only above $0.1\,\mathrm{rv30}$. Fixed masks are carried to alternative execution scenarios without re-estimation. The one-variable forecast has **no** such trading rule.

`ret_h` is $10^4s(m_{t+h}/m_t-1)$, a simple signed return at 1, 5, 15, 30, 60, 180, 300, 600, 900, 1,800 and 3,600 seconds. `mae`, `mfe` and `positive_fraction` use the available path from decision through 1,800 seconds. `coverage30` records its observed fraction. Missing future marks stay missing. The order ledger separately calculates `net_target` as base net less the daily square-root impact charge at Y = 0.5, divided by executed entry dollars and scaled to bp. It includes risk exits and liquidation costs. The [paper](../../paper/nvda.tex) derives the bridge from signed marks to net cash and the [prospective protocol](../../reports/PROSPECTIVE_TIMING_PROTOCOL.md) specifies how the frozen forecast will be scored.
