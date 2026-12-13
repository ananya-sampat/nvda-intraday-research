# Prospective forecast protocol

**Frozen on 12 December 2026 for a shadow study.** No trading rule met the original nomination criterion. The following is a research test of one conditional forecast. It issues no orders and allocates no capital. The historical data motivated both the predictor and the timing window. A new sample is essential.

## Enrollment and custody

Before viewing new outcomes, record the Git commit and the SHA-256 of [the frozen parameters](../../configs/alpha/frozen_shadow.json), the [forecast code](../../src/ai_hft/alpha/shadow.py), the [original strategy](../../src/ai_hft/strategy/opening_range.py) and the [router](../../src/ai_hft/liquidity/router.py). Use the first 252 exchange-scheduled full NVDA regular sessions beginning strictly after the later of the freeze and prospective enrollment. Pre-register the complete calendar and its hash before opening any data. A session already viewed by the researcher before enrollment cannot enter the prospective calendar. Keep the earlier 20 regular sessions for causal volume and volatility warm-up only. Do not use them to estimate any model parameter.

Maintain two separate write-once files. At each accepted breakout record the session, signal availability timestamp, input-window endpoints, predictor, fixed forecast, parameter hash and intent identifier before releasing that session’s outcomes. Log days with no intent explicitly. An independent process should join the subsequent execution outcome only after the forecast file is sealed. In a historical forward simulation, enforce the same separation through time-truncated input and artifact hashes. Do not inspect intermediate performance, change coefficients or replace bad days. Retain halts, non-fills and operational failures in the coverage log. A scheduled full session made incomplete by an outage does not authorize substituting a later date.

## One forecast and one benchmark

Use the first accepted 15-minute NVDA opening-range breakout and the original one-minute confirmation. Let $t$ be confirmation and $s$ be long $+1$ or short $-1$. At each of the 240 one-second endpoints in $(t-300,t-60]$, compute the half-spread in basis points times displayed bid-minus-ask size divided by total displayed size. Multiply the average by $s$ to obtain $x$. Require all 240 samples, using valid quotes available at the endpoint and no more than 2 seconds old. This matches all 120 historical accepted decisions. The forecast becomes available at confirmation. The prior break alone cannot trigger it.

The [parameter file](../../configs/alpha/frozen_shadow.json) stores full precision. Fitting on the 117 historical accepted opportunities with lagged impact inputs gave the following rounded forecasts in basis points.

$$
\widehat y_0=5.43140,\qquad
\widehat y_1=5.43140-14.87018\frac{x-0.00778426}{0.05629989}.
$$

The slope is the ridge coefficient for a population-standardized predictor with penalty 20 and an unpenalized intercept. Do not update it. The constant comparator uses precisely the same training outcomes. The label is the original five-minute simulated ORB net after the incremental $Y=0.5$ lagged daily square-root overlay, divided by actual entry notional and multiplied by 10,000. Use the original USD 2 million request ceiling and unchanged liquidation policy. The [paper](RESEARCH_PAPER.md) specifies the cash convention. Real market impact remains unknown even if the forecast works.

## Decision and exception rules

Use a fixed 252-row calendar with one row per enrolled session. A conforming scoring record has fields `date`, `status`, `feature`, `forecast`, `actual`. A row marked `no_intent` must have three empty numeric fields. A row marked `paired` must have a sealed forecast matching the frozen coefficients and an observable simulated label. Missing features, unavailable impact inputs, zero entry, unresolved inventory, source quality problems or a broken forecast seal are exceptions. Log them separately. Resolve a recoverable input problem only by restoring the correct as-of data. If a score remains unavailable, declare the primary study inconclusive and provide a descriptive attrition report. Verify the official calendar, hashes, as-of inputs, statuses and seals independently. The scoring function checks internal consistency and cannot establish external provenance.

Require at least 150 paired opportunities and at least 60 in each consecutive 126-session half. Insufficient coverage gives an inconclusive result. On the paired rows measure the reduction in squared forecast error

$$
G=1-\frac{\sum_i(y_i-\widehat y_{1i})^2}{\sum_i(y_i-\widehat y_{0i})^2}.
$$

Resample complete calendar days jointly using circular blocks of 5 sessions, 3,000 draws and seed 120626. An idle day contributes no squared error to either sum but stays in the calendar. For the single directional hypothesis require a strictly positive fifth percentile of resampled $G$, with strictly positive realized $G$ in **both** chronological halves. A valid evaluation missing any of these conditions fails. Zero benchmark loss or undefined bootstrap statistics invalidate the comparison. No extension, new window, favorable subset or second primary endpoint is permitted under this protocol.

Only after enrollment and final unsealing, an authorized researcher can call `ai_hft.alpha.shadow.final_score(records, calendar)` with a pandas frame and the ordered ISO-date list. The current pipeline never calls it on market data. Unit tests exercise only deterministic mathematical fixtures. Report the realized score, interval, calibration, counts, adverse observations and coverage. Long and short splits, alternate impact coefficients and gross markouts remain secondary. Even a successful forecast requires a separately frozen allocation and trading study on subsequently unseen dates before any deployment decision.
