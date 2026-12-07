# Executable trade-outcome study

The earlier forecasting models used future midpoint returns as labels. But a midpoint prediction does not directly represent the P&L of an executable trade with stops, targets and costs. This experiment explores whether training on simulated trade outcomes instead of midpoint returns makes the forecasting objective better aligned with the eventual trading decision.

Neither path-dependent model identified a tradable edge in the existing
15-minute CRWV liquidity-shock reversal. Both abstained at 100 ms in both
validation months. Path Ridge completed one trade at 500 ms and lost $2.77.
The midpoint-calibrated baseline replay exactly matched the previous study's
daily net P&L, completed trades, order rejections and closing inventory across
all scenarios. This experiment used April–September only.

## Label and strategy

The original setup remains a five-second CRWV liquidity shock with opposing
displayed imbalance and one-second order-flow confirmation. Each candidate
is replayed independently from a flat account. The replay bypasses only
forecast admission and runs through the same simulator used for evaluation.
The $25,000 capital denominator, $10,000 exposure cap, $10 volatility risk
limit, $125 daily loss cutoff, 8 bp spread cap, 25% displayed-depth
participation and regular-session eligibility remain in force. In the
independent label replay there is no pre-existing position or accumulated
loss. The portfolio-level validation enforces both.

The simulator uses the next eligible Nasdaq quote after the modeled arrival
time, 100 ms for training labels. The 20 bp stop, 30 bp target and 900-second
timeout trigger exits under the existing logic. Triggers use observable
midpoint changes and fills cross the bid or ask after the modeled latency.
The target is executed net P&L divided by executed entry notional, in basis
points. It includes the crossed spread, 1 bp slippage per leg and
$0.005 per share per leg in fees. Unfilled, risk-rejected and unresolved
opportunities are recorded separately. The forecasts are conditional on
a fill and completed exit.

Two prespecified forecasts share this entry direction. One estimates
net returns in side and shock-strength buckets with shrinkage toward zero.
The other is Ridge with alpha 100 and training-only median imputation
and scaling. It uses shock magnitude, order-flow imbalance over one and
five seconds, displayed imbalance and depth, volatility and its trailing
rank, spread, side and the preceding 30-second return. A forecast must
clear the original volatility-adaptive safety margin measured against
**net** return. Estimated round-trip costs are already in the labels. For
the double-cost sensitivity, the model forecast is reduced by the estimated
incremental fee and slippage before applying the same margin. The 500 ms
case transports the unchanged 100 ms forecast to slower execution.

## Chronology and overlap

| Validation window | Training through | Candidate labels | Completed labels | Sum of overlap weights |
| --- | --- | ---: | ---: | ---: |
| August | July 31 | 2,860 | 952 | 780.24 |
| September | August 31 | 3,465 | 1,134 | 921.39 |

The first evaluation decision is a hard purge boundary. A training
label's decision and actual exit fill must both precede it. Labels are
session-contained and folds advance by whole sessions, so the overnight
gap also separates label paths from evaluation. Within training, each
completed label receives the average inverse concurrency of its realized
decision-to-exit interval. This downweights overlapping labels. It does
not make opportunities independent. No October–November data was used.
August and September are reused validation. Confirmatory evaluation
requires genuinely unseen sessions.

## Executed validation results

Maximum drawdown is based on daily equity. A dash indicates an undefined
profit factor when no trades completed.

| Recipe, 100 ms | Aug trades | Aug net | Sep trades | Sep net | Total net | Profit factor | Max drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Midpoint reversal | 12 | −$3.15 | 38 | −$14.01 | −$17.16 | 0.717 | −0.116% |
| Path buckets | 0 | $0.00 | 0 | $0.00 | $0.00 | — | 0.000% |
| Path Ridge | 0 | $0.00 | 0 | $0.00 | $0.00 | — | 0.000% |

| Recipe | 500 ms trades | 500 ms net | Double-cost trades | Double-cost net |
| --- | ---: | ---: | ---: | ---: |
| Midpoint reversal | 42 | −$38.65 | 37 | −$34.90 |
| Path buckets | 0 | $0.00 | 0 | $0.00 |
| Path Ridge | 1 | −$2.77 | 0 | $0.00 |

The Ridge stress trade was in September, with profit factor 0 and maximum
drawdown of −0.011%. All executed portfolios liquidated. Flat P&L at
100 ms represents abstention. There are no selected base-case trades from
which to infer improved trade-level profitability.

![Path-dependent validation performance](../results/figures/path-returns-performance.png)

## Why selection abstained

Of 1,633 validation candidates replayed at 100 ms, 372 failed decision-time
liquidity, 263 failed risk or session eligibility, and 326 failed at modeled
arrival. The remaining 672 completed an independent round trip. Of these,
253 were net positive and mean net return was **−9.78 bp**. Stop labels
averaged −30.43 bp, target labels +24.49 bp and timeouts −3.61 bp. These
standalone opportunities may overlap and cannot be added into a portfolio.

Ridge forecast/realized correlation on completed labels was 0.089. Its
highest decile averaged −2.45 bp realized on 68 outcomes. Only two
completed labels had positive Ridge forecasts before the margin, one
winner and one loser. Both forecasts were below 0.68 bp. Favorable OFI
and depth and a narrower spread had consistent coefficient signs in
both fits, but the ranking did not identify a subgroup with reliable
positive net returns.

![Path-return calibration and opportunity attrition](../results/figures/path-returns-calibration.png)

The artifact audit caught an initial logging issue where an empty-signal
session contributed blank candidate rows to a metadata count. Correcting
it left every performance metric identical. The corrected archive has
4,493 candidate labels with nonmissing dispositions. Reconciliation
verified net P&L against midpoint gross P&L less spread, fees and slippage.

## Next economically motivated alternative

Test a **queue-aware passive entry for the same reversal**, with the original
marketable exit rules. The baseline's $9.67 gross gain and $26.83 in modeled
costs motivate changing the entry mechanism. Use order-level Nasdaq data to
model queue position, partial fills, latency and a fixed cancellation
deadline. Score adverse selection and the cost of missed entries against
the marketable baseline. A quote touch alone provides no evidence of a
passive fill. Reserve newly acquired unseen sessions for confirmation.

## Reproduce

```bash
python scripts/run_path_returns.py --output results/backtests/path-returns-reproduction
python scripts/plot_path_returns.py
pytest
```

The chart script reads the canonical `results/backtests/path-returns`
archive. That directory contains fold parameters, candidate labels, actual
simulated trades, daily and monthly results, and input fingerprints.
