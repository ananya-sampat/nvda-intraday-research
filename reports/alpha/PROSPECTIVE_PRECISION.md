# What could a year of new observations establish?

The [prospective protocol](PROSPECTIVE_PROTOCOL.md) calls for 252 full sessions. At the historical acceptance rate of 120 in 163, that would give about 186 opportunities. A correctly calibrated forecast could still fail this demanding test. Under an illustrative independent Gaussian model, a comparison using known variance and the same two positive half-sample requirements would succeed about **39%** of the time at 186 observations. No probability of live profit follows from this number.

This calculation uses two public summaries. No new sessions were acquired or examined. The [design](../../configs/alpha_precision.json) was recorded at `eab69ab` before calculation. The actual decision uses a paired five-session block bootstrap. Its power will depend on the new sequence of signals, outcomes and idle dates. The model below answers a narrower question about the resolution available when the signal is small relative to noise.

## Why a weak association can make the forecast worse

Let $c$ denote the constant comparator, $f_i$ the frozen forecast, $d_i=f_i-c$ its adjustment and $r_i=y_i-c$ the realized change from the comparator. The improvement in squared error on a decision is exactly

$$
D_i=r_i^2-(r_i-d_i)^2=2d_i r_i-d_i^2.
$$

Whenever the forecast differs from the comparator, aggregate improvement requires $\sum_i d_i r_i/\sum_i d_i^2>1/2$. Correctly predicting a direction is insufficient when the forecast exaggerates the magnitude of the change.

For a planning model only, suppose $r_i=\kappa d_i+\varepsilon_i$ with fixed adjustments and independent Gaussian errors of mean zero and known variance $\sigma^2$. Calibration would imply $\kappa=1$. The expected errors are equal at $\kappa=1/2$. Set $\tau^2=\sum_i d_i^2/n$. The reduction in expected loss relative to the expected comparator loss is

$$
\frac{(2\kappa-1)\tau^2}{\kappa^2\tau^2+\sigma^2}.
$$

Use $\tau=14.87$ bp, the magnitude of the [frozen standardized slope](../../configs/alpha/frozen_shadow.json), assuming the predictor keeps its historical center and standard deviation. Take $\sigma=72.32$ bp as a scale from the root mean squared error of the [55 earlier monthly predictions](../../results/alpha/review/repricing.csv) under the daily impact scenario. Those predictions used only earlier fitting data. The frozen full-history coefficients were never scored on these 55 decisions. The earlier error is an uncertain scale, since it reflects the selected variable, changing fits, bias and noisy simulated outcomes.

At $\kappa=1$ these inputs imply a **4.06%** reduction in expected loss. The historical 7.31% is a realized relative improvement from different monthly fits. Treating it as the forecast's true future effect would ignore selection.

## Combining a lower bound with two positive halves

In the known-variance model the test of equal expected loss has standardized shift

$$
\delta=(\kappa-1/2)\sqrt{n}\,\tau/\sigma.
$$

Let $w$ be the fraction of $\sum_i d_i^2$ in the first half. The half scores, each standardized at its own information level, have means $\sqrt w\,\delta$ and $\sqrt{1-w}\,\delta$ and independent unit variances. Rotate these scores into the full score $T$ and an independent standard normal contrast. For a full score $t$ above the one-sided critical value, both half gains are positive when the contrast lies between $-at$ and $t/a$, where $a=\sqrt{w/(1-w)}$. The joint probability is

$$
\int_{z_{0.95}}^\infty \phi(t-\delta)\{\Phi(t/a)-\Phi(-at)\}\,dt .
$$

Here $\phi$ and $\Phi$ are the standard normal density and distribution function. At equal expected loss and equal information the integral is $0.05(1-0.05)=0.0475$. The halves and full test use the same outcomes. Multiplying three independent probabilities would give the wrong answer.

| Paired forecasts | Scenario | Reference probability at κ = 1 | κ for 80% reference power |
|---|---|---:|---:|
| 150 | Balanced | 33.7% | 1.508 |
| 186 | Balanced | 39.1% | 1.405 |
| 252 | Balanced | 48.0% | 1.277 |
| 186 | Uneven | 36.5% | 1.457 |
| 186 | Noisier | 24.7% | 1.780 |

*The [complete calculation](../../results/alpha/review/precision.csv) conditions on adequate coverage in both halves. Balanced divides squared forecast adjustments equally. Uneven assigns one quarter to the first half. Noisier doubles residual variance with equal information. A date with no signal adds no adjustment. The final column describes the conditional relationship required of the outcomes, without changing any forecast coefficient.*

Even at 252 paired opportunities the calibrated reference has less than 50% power. Missing coverage, dependence, outliers, changing variance or a different distribution of adjustments can alter these figures. The table gives neither an upper nor a lower bound for the actual bootstrap procedure. It also cannot establish the likelihood of the assumed calibration.

**Decision.** Keep the predeclared ceiling, the original 150-pair minimum, at least 60 in each half and one readout. Inadequate coverage is inconclusive. Failure with sufficient coverage means the forecast missed its prespecified hurdle. Neither outcome authorizes extending the calendar, changing the predictor or trading. A pass warrants a separate prospective test of an economic decision.

## Reproduction

Run `python scripts/assess_alpha_precision.py` at the project root. The [calculation](../../src/ai_hft/alpha_precision.py) requires only public inputs, checks the released file hashes and writes the summary only when missing. A different result raises an error. [Independent tests](../../tests/test_alpha_precision.py) integrate over the first half directly, verify the equal-information identity, exchange the two halves, and invert the power function. The [record](../../results/alpha/review/precision.json) identifies every input and the scope of the calculation.
