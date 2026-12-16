# Research methodology

## Market data and causal time

The target is CRWV, with NVDA available as a candidate explanatory signal. The
input is manually downloaded Databento Nasdaq TotalView-ITCH, schema MBP-1.
The SDK decodes the file and applies date-effective instrument mappings.
The preparation step stages bounded chunks, processes one date and symbol at a
time, validates prices and quote depth, and removes duplicate normalized
records. Manifests describe timestamp regressions, source files and quote
coverage. Cleaned events are retained for execution. Both symbols use regular
US equity hours, including exchange holidays and early closes.

For exchange time $e$, Databento capture time $r$ and feature-processing delay
$d$, availability is $\max(e,r)+d$. One-second decision rows use a backward
join with exact matches allowed. Quote age is measured from the exchange
event. A clear, invalid quote, bad book or unreliable timestamp can invalidate
the book. Trade-only events do not refresh quote age. Order-flow imbalance
(OFI) sums signed changes in displayed top-of-book depth. Unknown aggressor
volume is retained separately. Midpoint returns are session-local log
changes. A return window with a missing or stale quote second is missing.
The five-second return shock divides the current five-second log return by
60-second realized volatility at $t-5$, scaled by $\sqrt{5/60}$.

## Candidate signals

Let $r_N$ and $r_C$ be five-second NVDA and CRWV returns, $z_N$ and $z_C$
their volatility-normalized shocks, $I$ CRWV displayed-depth imbalance and
$F$ CRWV five-second OFI divided by current total depth. The comparison uses
three families under the same execution and position rules.

| Candidate | Eligibility and signed score |
| --- | --- |
| NVDA lead-lag | Require an NVDA shock of at least 1.5 times its reference volatility, a positive direction-adjusted response gap, and CRWV OFI in the NVDA direction. The raw score is $10{,}000(0.5r_N-r_C)$ in basis points. |
| CRWV order-flow momentum | Require $|F|\geq0.5$ and displayed imbalance in the same direction exceeding 0.10. Multiply clipped $F$ by CRWV five-second reference volatility and convert to basis points. |
| CRWV liquidity-shock reversion | Require $|z_C|\geq2$, a displayed imbalance above 0.15 in the opposite direction to the return, and current one-second OFI confirming that reversal. The score is $-5{,}000r_C$ in basis points. |

Each rule fits a nonnegative zero-intercept slope from its signed score to the
future midpoint log return at 30, 60, 120 or 300 seconds. A zero coefficient
means the training data did not support the economic direction in that fit.
The Ridge extensions share the CRWV order-flow gate and use the 60-second
target. One includes NVDA context and one uses only CRWV features. Ridge
uses median imputation, feature standardization, fixed $\alpha=100$ and a
one-in-five-second training sample. All preprocessing parameters come from
earlier sessions. The prediction is a conditional midpoint move. Predicted
tradable edge is this forecast after comparing it against the estimated
round-trip cost and safety margin.

## Execution and sizing

Marketable orders buy at the Nasdaq ask and sell at the Nasdaq bid, with a
one-basis-point adverse slippage adjustment on each fill and a $0.005 per-share
commission on each fill in the primary case. A signal must clear the resulting
round-trip cost estimate and a 1–2 bp safety margin that increases with the
trailing volatility percentile. The assumed market state is the first new
Nasdaq book observation at or after modeled order arrival, within 500 ms.
An invalid observation, expired quote or inadequate displayed depth rejects
the whole order. Entry and exit each cap participation at 25% of the active
displayed side. No execution is inferred beyond visible depth.

The simulator tracks a single signed inventory and cash. A $25,000 fixed
capital denominator is used for session and total returns. Exposure is capped
at $10,000, size at 75 shares and modeled per-trade volatility risk at $10.
The realized daily loss cutoff is $125. Entry is disabled near the open and
late in the session. Exit uses a 20 bp stop, 30 bp target, adverse signal,
sub-cost forecast, maximum hold or the end-of-session liquidation rule. These
are decision triggers. Effective holding intervals include order wait and
potential retries. A failed liquidation is surfaced as unresolved exposure
and invalidates that run's aggregate net return. No artificial closing fill
or overnight series is created.

## Chronology and selection

April–July is development. An April pilot verifies regular session data and
actual execution behavior. August validation is trained on April–July.
September validation is trained on April–August. Because features reset and
targets stop within each session, overlapping labels cannot cross a fold's
whole-day boundary. The candidate library evaluates twelve rule and horizon
pairs and two predeclared Ridge models. The same two validation folds measure
candidate performance for 100 ms base latency, 500 ms latency, and double
slippage and explicit fees. Zero latency is an optimistic holdout sensitivity.
The gate requires both validation months positive, positive combined net P&L
in each stress case, at least 30 base-case trades and all positions liquidated.
Within otherwise comparable candidates, rank by the worse monthly net P&L
and then combined net P&L. An active fallback can be evaluated for diagnosis
when the gate fails.

Joint five-session bootstrap blocks give a max-statistic multiplicity check
on the candidate family. Five-session block intervals for average daily net
P&L are descriptive. Daily P&L divided by fixed capital supplies the return
series for Sharpe and Sortino, annualized at 252 sessions. Drawdown is measured
on daily net equity. Trade-level metrics use completed trades and are
reported alongside any unresolved exposure.

The selected recipe, fitted parameters through September, configuration,
input fingerprints and code/dependency digests are frozen before October
features or outcomes are loaded for research. The held-out workflow applies
those weights unchanged. Its stress tests use the same strategy and include
0, 100, 500 and 1000 ms latency, double costs, alternate order sizes and a
long-only case. The final report compares October and November, slices
entry-time volatility regimes, and shows the sensitivity to excluding the
three November sessions with the highest observed NVDA realized volatility.
