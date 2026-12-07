# Audit of NVDA-confirmed CRWV continuation

The preceding continuation study reported a small positive result when an NVDA direction filter was added. I wanted to understand whether this was attributable to the signal or to the execution convention. In particular, changing latency can alter which orders are filled, rather than merely changing the prices of identical trades.

**The +$37.83 result reproduced, but it did not survive the execution audit as a credible net edge.** Different completed trades account for 80% of
the difference between 100 ms and 500 ms. With an arrival-state immediate
execution rule, both latencies were negative. The audit found no future
inputs or invalid fills under the originally specified mechanics. The
sensitivity instead reflects which displayed Nasdaq quote was used and
how fill and exit paths changed.

The original rule, thresholds, data, and results remain archived.
Every replay used the same frozen rules and the same 42 August–September
sessions. No thresholds were refit. October–November was excluded.

## Matched latency audit

The replay reproduced 358 archived round trips across both local and NVDA
variants and all original cost and latency cases. It matched signal
time, entry fill, exit decision and fill times, shares, exit reason, daily
order rejects and net P&L. For the NVDA variant, 41 of the 56 fast trades
also completed at 500 ms, leaving 15 fast-only and 14 slow-only trades.
All matched positions had the same share count. Median matched entry-fill
delay was 394.3 ms from the fast to slow replay.

| Component of 100 ms minus 500 ms net | USD |
| --- | ---: |
| Matched entry prices | +$0.64 |
| Matched exit prices and exit paths | +$13.14 |
| Matched size and fee effects | $0.00 |
| Difference in which signals completed | +$54.36 |
| **Total** | **+$68.14** |

The 15 fast-only trades earned $14.99. The 14 slow-only trades lost
$39.38. The 41 matched trades earned $22.84 at 100 ms and $9.07 at
500 ms. Seventeen matches used the same exit decision and contributed
roughly zero to the fast-minus-slow difference. The other 24 used
different exit decisions and contributed $13.78. The exit-price term
therefore includes changes to the realized holding and exit path.
It cannot be interpreted entirely as quote slippage at a common exit.

Twenty-one of the 29 unmatched trades were excluded in the opposite
scenario because no book update arrived within the original 500 ms
wait. Four were blocked by displayed depth and four by an open position.
Across all confirmed-signal orders, the fast replay rejected 19 entry
and 36 exit attempts for absent quote updates and six entry and 29 exit
attempts for depth. The slow replay rejected 22 entry and 40 exit
attempts for absent updates and two entry and eight exit attempts for
depth. The difference in book event windows and resulting inventory
explains the different trade sets. The order trace retains the
individual timestamps, prices and sizes.

## Information timing and quote freshness

The input audit rebuilt the one-second BBO and displayed sizes from
normalized events using exchange and receive availability. It matched
904,836 valid CRWV quote seconds and 982,742 valid NVDA quote seconds
and reconciled CRWV trade buckets, including the aggressive buy and
sell volumes used by the rule. Recomputing features on a time-truncated
prefix matched the full-frame result at all 225 eligible CRWV signal
times, including all 160 NVDA-confirmed signals. The check covers trend,
volatility, aggressor flow and NVDA confirmation. Every executed leg
was verified against its arrival timestamp, venue quote, stale-quote
limit, displayed depth and side-adjusted price.

A valid quote used at a sampled second can still be older than two
seconds relative to the later minute endpoint, because minute features
use the last valid one-second midpoint within the bucket. Every confirmed
NVDA price anchor was under 0.75 seconds old. Twenty-eight signals
had at least one CRWV price anchor older than two seconds. Three
signals that traded at either legacy latency had an older CRWV
ten-minute reference anchor. The strict sensitivity rejected both-symbol
endpoint anchors older than two seconds without changing the original
results. The 100 ms waiting case stayed positive at +$36.10, while the
500 ms waiting case stayed negative at −$20.27. The anchor convention
does not explain the result's sign reversal. Fresh-anchor arrival-state
executions remained negative at both latencies.

## Gross-to-net and concentration

| Original NVDA rule | Round trips | Gross midpoint P&L | Net P&L |
| --- | ---: | ---: | ---: |
| August, 100 ms | 23 | $7.35 | −$3.78 |
| September, 100 ms | 33 | $59.03 | +$41.61 |
| Total, 100 ms | 56 | $66.38 | +$37.83 |
| Total, 500 ms | 55 | −$2.87 | −$30.31 |

The 100 ms gross result paid $16.76 in spreads, $7.53 in modeled
slippage and $4.26 in fees. Profitable trades summed to $164.31 and
losers to −$126.47. There were 16 positive days, 16 negative days and
10 flat days. The largest trade earned $18.31. Removing it leaves
+$19.52, but removing the top three trades leaves −$9.68. Removing the
top three sessions leaves −$10.73. Those exclusions are concentration
diagnostics and are not alternative backtests.

Five thousand moving-block samples preserve consecutive session runs,
including idle days and the pairing between the local and filtered
portfolios. All 3-, 5- and 10-session 95% intervals for the 100 ms
strategy’s mean daily net included zero. The five-session interval was
**−$1.09 to +$2.03 per day**. This quantifies sampling sensitivity in
already-explored validation. It does not account for earlier strategy
research or protect against another month’s regime.

## NVDA increment and execution sensitivity

The filter improved daily net against the local rule on 14 sessions,
worsened it on five, and tied on 23 at 100 ms. The total gain was
+$46.84. The five-session paired interval was +$0.03 to +$2.05 per
day, but the three-session interval and both five-session monthly
intervals crossed zero. At 500 ms, the paired gain fell to $10.54,
September's paired change became negative, and the five-session interval
was −$1.74 to +$1.71 per day.

The original rule crosses the first eligible subsequent Nasdaq book
observation within 500 ms after modeled arrival. The sensitivity below
uses an immediate-or-cancel approximation. It uses the last Nasdaq book
observation available at arrival and rejects an invalid quote, insufficient
depth or age over two seconds, and does not wait for the next update. Both are
historical displayed-quote approximations. They cannot establish that
a live order would have reached or executed against displayed liquidity.

| NVDA-confirmed execution case | Trades | Net |
| --- | ---: | ---: |
| 100 ms, wait for a book observation | 56 | +$37.83 |
| 500 ms, wait for a book observation | 55 | −$30.31 |
| 100 ms, arrival-state IOC | 71 | −$15.71 |
| 500 ms, arrival-state IOC | 71 | −$9.24 |
| 100 ms, arrival-state IOC and doubled fees/slippage | 57 | −$5.08 |
| 100 ms, IOC and strict feature anchors | 68 | −$10.06 |
| 500 ms, IOC and strict feature anchors | 68 | −$3.76 |

Under the original waiting policy, doubling fees and slippage on the
same 100 ms fills leaves +$26.04. Reapplying the cost gate changes the
trade set and returns +$38.59. The positive accounting sensitivity
does not resolve the change of sign under an independently specified
arrival quote convention. At 100 ms IOC, the NVDA filter still improved
the paired ledger on average, but its paired five-session interval
was −$1.61 to +$2.74 per day. Neither the absolute edge nor incremental
improvement was robust across executable price assumptions.

![Latency decomposition, quote-policy sensitivity and daily P&L](../results/figures/continuation-latency-audit.png)

## Decision and next experiment

The NVDA confirmation remains a plausible ranking signal. The original
positive net result depends heavily on which orders get a quote update
inside a short waiting window. The strategy does not qualify as the
leading configuration for profit confirmation.

A next experiment should keep the same frozen signal timestamps and
test **execution observability** on genuinely new sessions. Before
looking at results, specify the entry and exit order policy, capture
decision, submission, acknowledgment and executable venue-quote clocks,
and record every reject or missed fill. Compare immediate arrival quotes
and a separately specified wait policy in shadow mode using measured
latency. Predeclare matched-signal fill rate, net expectancy and quote
selection effects as endpoints. That would test whether the apparent
NVDA increment survives a mechanism that can be reproduced in practice,
without selecting a more favorable latency from August–September.

## Reproduce

```bash
python scripts/audit_continuation.py --output results/backtests/continuation-audit-reproduction
python scripts/check_continuation_rejections.py --run results/backtests/continuation-audit-reproduction
python scripts/check_continuation_freshness.py --run results/backtests/continuation-audit-reproduction
python scripts/report_continuation_audit.py --run results/backtests/continuation-audit-reproduction
pytest
```
