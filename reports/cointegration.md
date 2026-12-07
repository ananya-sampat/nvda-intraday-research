# NVDA–CRWV cointegration study

A positive return correlation is not the same as a stable relationship between price levels. I wanted to investigate whether the economic connection between NVDA and CRWV could support a mean-reverting spread, rather than simply a short-lived directional signal. A useful cointegrating relation would require a combination of the two price series whose deviations are sufficiently stable to model across periods.

**The study did not establish a stable linear or nonlinear cointegrating relationship.** The pair exhibited positive intraday return correlation
and some validation-period convergence after large gaps. That convergence
occurred entirely on the same side of a development equilibrium that had
already shifted. The prespecified gate for a pairs or CRWV-only execution
experiment failed, so this study has no simulated strategy P&L. The prior
dislocation experiment remains inconclusive because it had zero validation
fills.

## Data and chronology

Use 84 April–July and 42 August–September sessions, with prices from
the existing Nasdaq-only Databento MBP-1 features. For daily-level
inference the price pair is the last simultaneous valid midpoint in the
final 60 decision seconds before the regular close. Intraday prediction
uses simultaneous quotes on a fixed half-hour grid and requires valid
quotes at both endpoints. Returns and forward changes remain inside a
session. Each horizon uses nonoverlapping grid windows. Dependence across
horizons and across days remains possible. Data use the original unadjusted
price scale. Independent corporate-action history and a market or sector
control were unavailable.

The whole development sample estimates the equilibrium once. Separate
30-, 60- and 120-minute correction parameters use development paths only.
The freeze precedes any August–September read. Validation uses those
parameters unchanged. October–November is already examined history and
was excluded from this study.

## Integration, stability and nonlinear inference

Each univariate ADF has one lag of changes. For price and return diagnostics
it includes an intercept. The KPSS uses an intercept and a four-lag Bartlett
estimate. Reference 5% values are approximately −2.86 for the asymptotic
intercept ADF and 0.463 for KPSS. They are orientation benchmarks under a
short daily sample.

| Series | Level ADF | Level KPSS | Return ADF | Return KPSS |
| --- | ---: | ---: | ---: | ---: |
| CRWV | −1.256 | 0.949 | −5.265 | 0.331 |
| NVDA | −2.851 | 0.323 | −5.987 | 0.252 |

CRWV results are consistent with a nonstationary level and a stationary
first difference. NVDA’s level tests are borderline or inconclusive.
Both return series are consistent with stationarity. This evidence does
not uniquely establish that both observed levels are exactly I(1).

The Engle–Granger regression fits CRWV log price to an intercept and NVDA
log price. The second step applies a one-lag ADF statistic without an
intercept to the fitted residual. Its calibration comes from simulating paired
integrated prices. It does not use a standard single-series ADF reference.

The nonlinear equilibrium is a continuous hinge at the development median
NVDA log price with nonnegative slopes on either side. The threshold
error-correction model uses a symmetric deadband with separate restoring
speeds for negative and positive residual extremes. The speeds lie in
[0, 1]. The deadband comes from the 35th, 50th or 65th percentile of
absolute development deviations, with minimum observations in both tails.
The study compares linear correction, threshold correction around the
linear equilibrium, and threshold correction around the hinge equilibrium.
The frozen full-development linear hedge slope was 1.130 and the hinge
slopes were 1.096 and 1.173.

The no-cointegration bootstrap reassembles 999 integrated paths from
paired five-day blocks of daily increments. It preserves within-block
joint return dynamics and re-estimates both equilibrium functions.
The threshold-search statistic compares the largest daily threshold fit
gain from either equilibrium to no correction, and repeats that search
on every draw. These are sample-specific bootstrap diagnostics, with
limited power and sensitivity to drift and block length. The threshold
design is an interpretable constrained specification rather than the
full Hansen–Seo threshold VECM. [MacKinnon on cointegration critical values](https://qed.econ.queensu.ca/pub/faculty/mackinnon/papers/ecm-final.pdf) · [Hansen–Seo threshold ECM](https://users.ssc.wisc.edu/~behansen/papers/joe_02.html)

| Development test | Statistic | Bootstrap p-value |
| --- | ---: | ---: |
| Linear Engle–Granger | −1.074 | 0.877 |
| Hinge residual ADF | −1.088 | 0.849 |
| Threshold search, both equilibrium shapes | 3.33% residual SSE gain | 0.876 |

A trimmed split scan found its largest SSE improvement July 1.
Two segments reduced SSE by 66.4%, with a fixed-regressor residual-block
diagnostic p-value of 0.004. Interpret this as a stability warning. Its
null assumes stable regression errors, so the value does not validate a
dated structural-break model for nonstationary levels. Separate monthly
linear slopes were 1.93, −1.11, 1.49 and 1.08 from April through July.
The mean frozen linear residual fell from +0.055 log units in June to
−0.224 in July and remained negative through September.

## Frozen convergence and cost diagnostic

The development gate required the primary linear or threshold no-cointegration
test to pass a 2.5% threshold for two searches and a stability diagnostic
p-value of at least 0.05. The primary 60-minute validation gate additionally
required improvement over a zero forecast, a positive convergence interval,
and positive estimated margins in both months. The development gate failed.

The fitted linear adjustment speed was zero at every intraday horizon.
Threshold fits had zero lower-tail speed and only small or zero
upper-tail speeds. None of the three frozen models produced a nonzero
forecast on the 388, 173 and 69 usable 30-, 60- and 120-minute validation
paths, respectively. No model improved on zero predicted correction.

A separate exploratory check asks whether validation gaps at least one
development residual standard deviation (0.166 log units) away from
equilibrium subsequently narrowed. For each horizon, group nonoverlapping
paths into daily means and report a descriptive five-session block
interval over contributing days.

| Horizon | Large-gap paths | Days | Mean toward equilibrium before costs | Descriptive 95% interval |
| --- | ---: | ---: | ---: | ---: |
| 30 min | 251 | 32 | +20.5 bp | +7.2 to +35.9 bp |
| 60 min | 109 | 29 | +25.1 bp | +4.1 to +42.2 bp |
| 120 min | 45 | 26 | +56.3 bp | +6.5 to +113.4 bp |

These intervals are descriptive and do not account for examining multiple
horizons or the same data repeatedly. Every large-gap observation was
below equilibrium and implied the same long-CRWV direction. The check
cannot demonstrate symmetric correction or rule out conditional
directional drift. At 60 minutes, an indicative hedge with the fixed
linear beta and entry-spread round-trip cost proxy gave +34.26 bp in
August and −0.19 bp in September. The unhedged CRWV leg gave +21.56 bp
and +11.58 bp on the same subsets. These are equal-day midpoint
diagnostics with quoted spreads, assumed fees and slippage subtracted.
They exclude arrival prices, fill probabilities, inventory overlap and
turnover constraints. They are not backtested trade profits or a basis
for selecting a strategy on this reused validation sample.

![Price levels, frozen equilibrium residuals, and large-gap diagnostics](../results/figures/cointegration-diagnostics.png)

Thirty-minute return correlation declined from 0.497 in development to
0.281 in validation. The stronger characterization is positive short-term
comovement with a shifting price relationship and occasional temporary
divergence. Shared market or sector exposure is consistent with that
pattern, but the two-stock dataset cannot identify the source. No
cointegration-based strategy qualified for execution simulation or
fresh-data confirmation.

## Reproduce

```bash
python scripts/run_cointegration.py --output results/backtests/cointegration-reproduction
python scripts/report_cointegration.py --run results/backtests/cointegration-reproduction
pytest
```

The canonical archive contains the frozen models and input fingerprints,
daily residuals, validation paths, and diagnostic tables. Previous
experiments and their results remain unchanged.
