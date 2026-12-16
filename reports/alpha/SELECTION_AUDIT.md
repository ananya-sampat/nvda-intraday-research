# Could the earlier data have identified the forecast?

**A retrospective audit of feature choice and estimation risk**

The four-minute measure of displayed depth looked unusually promising after the historical screen. Fixing that measure throughout the four scoring months gave a 7.31% reduction in squared error. At the August and September origins, however, another variable had the strongest absolute training association. Choosing afresh using only earlier observations reduced error by 2.53%. No forecast in the enlarged comparison had a positive simultaneous lower bound. The [prospective question](../../reports/PROSPECTIVE_TIMING_PROTOCOL.md) remains open.

The [original analysis](../../paper/nvda.tex) was complete at `a608cba`. The [audit plan](../../configs/alpha_review.json) was recorded at `1cfdc1f` before calculating this supplement. This sequencing limits discretion within the audit. It cannot undo the exploratory choice of the question on previously examined data. No additional order, cost threshold, queue window, scoring date or trading policy was introduced.

![Fixed forecasts with wider simultaneous bounds, prior-only selection, and refitted monthly omissions](../../results/alpha/review/selection.png)

*The same queue forecast appears in the first three rows. Only its uncertainty calculation changes. The fourth row changes how the predictor was chosen. In the right panel each fit omits the indicated month wherever it previously entered training, and subsequent scoring excludes it too.*

## Reconstructing the choice

We evaluate the USD 2 million request with the original five-minute simulation. The response is per-trade net bp after daily impact at Y = 0.5. The second target is the direction-adjusted midpoint return 30 minutes after confirmation. Training includes the same earlier opportunities with both responses available. The monthly fit excludes the final preceding trading session. The exercise uses 55 later decisions on 79 sessions. Untraded days have no squared error term and keep their positions in the resampled calendar.

At each forecast origin, rank the original 35 variables by absolute Spearman correlation with each training response. Drop missing pairs when computing ranks. Use the strongest predictor, breaking ties in the original column order. Estimate training medians and population standardizations again. Apply the same univariate ridge penalty of 20 and the unpenalized intercept. Calculate the next month's forecasts without a trading threshold. Apply the same procedure to each predictor individually for comparison.

| Scoring month | Train | Score | Prior-only choice for net | Four-minute feature rank | Four-minute training correlation |
|---|---:|---:|---|---:|---:|
| August | 62 | 15 | Quote update rate | 3 | −0.157 |
| September | 77 | 17 | Five-minute move | 3 | −0.162 |
| October | 93 | 14 | Four-minute queue displacement | 1 | −0.236 |
| November | 108 | 9 | Four-minute queue displacement | 1 | −0.290 |

*From [monthly choices](../../results/alpha/review/screen_choices.csv). For the gross target, the first choice was trade arrival rate. Gross rank selection increased squared error by 0.19% across all 55 decisions.*

This simple reconstruction asks what a researcher following one explicit rule could have picked at the time. Other choices were possible, and the set of 35 variables itself reflects research conducted on the full archive.

## The effect of counting more comparisons

For a prediction $f_i$, a training-only constant $c_i$ and realized response $y_i$, the reported improvement is

$$
G=1-\frac{\sum_i(y_i-f_i)^2}{\sum_i(y_i-c_i)^2}.
$$

The original timing exercise comprised six predictors on two targets and four multivariate forecasts. Three of the six timing measures also occur among the 35 screen entries. After removing duplicate definitions, 38 predictors on two targets yield 76 comparisons. Adding the same four multivariate forecasts and the two training-only ranking procedures gives 82. All 16 original forecasts' point estimates, bounds and adjusted probabilities were reconciled before expanding the family.

Resample a common vector of days in 3,000 circular block draws with seed 120626. Keep forecast paths fixed, calculate each ratio afresh, center on its observed estimate and divide by its bootstrap standard deviation. The 95th percentile of the maximum absolute standardized deviation over the specified family sets the simultaneous critical value. Each comparison uses the corresponding bootstrap standard deviation to return to units of forecast improvement. This is an approximate joint interval conditional on the forecast paths. It does not provide global error control over earlier research.

| Forecast | Comparisons | Block length | Gain | 95% simultaneous interval | Adjusted p |
|---|---:|---:|---:|---:|---:|
| Four-minute measure | 16 | 5 | 7.31% | [−0.46%, 15.08%] | 0.064 |
| Four-minute measure | 82 | 5 | 7.31% | [−1.93%, 16.55%] | 0.159 |
| Four-minute measure | 82 | 3 | 7.31% | [−0.88%, 15.51%] | 0.096 |
| Four-minute measure | 82 | 10 | 7.31% | [−3.67%, 18.30%] | 0.275 |
| Prior-only monthly choice | 82 | 5 | 2.53% | [−7.14%, 12.21%] | 0.999 |

*The pointwise 95% interval for the four-minute measure at five days was [3.13%, 12.91%]. See [the original 16](../../results/alpha/tables/forecast_family.csv) and [all 82 forecasts across three block lengths](../../results/alpha/review/joint_errors.csv).*

## Coefficient risk and calendar influence

A fixed-path bootstrap may understate the dependence on a few training weeks. For the single net forecast of interest, partition the full 163-day calendar into five-session blocks with a random boundary offset. Give each block an independent unit-mean exponential weight. Preserve dates, order, shared observations across folds and the embargo. Within each training set normalize the weights to sum to the original training count so that the relative ridge penalty stays fixed. Recompute the mean, standard deviation, intercept, slope and benchmark.

With the training weights alone perturbed, the central 95% of the 3,000 gains fell between −1.31% and +11.82%. Reusing the same weights on the scored dates yielded −1.47% to +16.12%. The slope remained negative across all four fits in 88% of draws. These are [sensitivity percentiles](../../results/alpha/review/weight_sensitivity.csv). They condition on one retrospectively selected variable and do not constitute a second significance test.

[Leaving one calendar month out](../../results/alpha/review/month_influence.csv) gave gains from +1.93% to +11.09%. Omitting July reversed at least one fitted slope even though all 55 scoring observations were retained. Excluding November left +8.69% on 46 observations. For the trading experiment, by contrast, much of the gross ridge model's simulated dollar profit came in November. Stability of a loss function and concentration of trading profits answer separate questions.

## Does the impact charge create the result?

Hold both the original net forecast and its monthly constant fixed. Reprice the same 55 realized outcomes under alternative cost assumptions. The reduction in error ranged from 6.64% under the participation stress to 7.45% under direct costs alone. A daily coefficient of 1 gave 7.14%. Doubling fees and slippage without the impact overlay gave 7.34%. The [repricing table](../../results/alpha/review/repricing.csv) uses equal weight per trade. Portfolio cost room uses aggregate dollars, so the two measures legitimately differ.

The reference forecast averaged 3.00 bp against a realized mean of 10.32 bp under Y = 0.5. Its mean absolute error was 57.83 bp. Small improvements on noisy targets do not establish an economically useful entry threshold. Keep this forecast in the non-trading protocol and require genuinely new decisions before considering allocation.

## Reproduction

The [runner](../../scripts/review_alpha_uncertainty.py) consumes the signed historical feature and contract panels and the original monthly predictions. It checks the previous source and output fingerprints. It does not run the institutional router again. The [audit registry](../../results/alpha/review/registry.jsonl) and [hashes](../../results/alpha/review/validation.json) are separate from the historical release. See [reproduction instructions](../../REPRODUCIBILITY.md).
