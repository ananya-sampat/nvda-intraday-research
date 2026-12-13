# Can a better signal pay for institutional execution?

**Decision · Keep live capital at zero.** The strongest economic finding concerns the cost of fragmenting orders. One measure of pre-breakout liquidity deserves a prospective forecast test. None of the proposed trading strategies passed the selection criteria.

## Why the question changed

The [liquidity study](../liquidity/LIQUIDITY_STUDY.md) showed how to simulate an average NVDA position close to USD 2 million. The harder question is whether a sufficiently persistent return remains after the order has been built and unwound.

From 1 April through 20 November 2026, 120 breakouts qualified on 163 previously studied sessions. The five-minute parent averaged USD 1.764 million per entry and earned USD 178,070 after the spread, one basis point of adverse slippage per side, child commissions and modeled borrow. Its 8.41 bp of additional round-trip cost tolerance is small relative to uncertainty about impact. Over the 158 dates with lagged impact estimates, base profit of USD 165,763 fell to USD 92,371 under a daily square-root charge. A separate participation stress produced a loss of USD 13,993 over all 163 dates. These are simulated counterfactuals on one exchange.

## When higher returns per dollar produce fewer dollars

The common comparison covers the 79 sessions from August through 20 November. All four rules face the same opportunity calendar and USD 2 million ceiling. The two ridge models use past months only, with the immediately preceding session withheld from fitting.

| Strategy | Trades | Base profit, USD | Base profit per entry dollar, bp | Daily impact, USD | Participation impact, USD |
|---|---:|---:|---:|---:|---:|
| Five-minute reference | 55 | 138,598 | 13.53 | 101,268 | 38,536 |
| Ten-minute reference | 55 | 152,674 | 14.63 | 114,100 | 60,820 |
| Ridge on gross return | 19 | 139,277 | 41.57 | 126,666 | 111,369 |
| Ridge on net return | 20 | 106,297 | 29.89 | 93,494 | 72,555 |

*The last two columns show remaining profit after applying one additional cost model at a time, with Y = 0.5 or K = 25. Source [performance table](../../results/alpha/tables/performance.csv), period `late`.*

The net model more than doubled base profit per traded dollar. It also skipped 35 breakouts, leaving USD 7,774 less profit than the reference after daily impact. Its daily difference averaged −USD 98 with a joint 95% interval of −USD 2,639 to +USD 2,442. The gross model had the strongest aggregate result, but only USD 2,595 remained after removing November. Every active comparison lost money after removing its own five best days under the daily impact scenario. Those omissions diagnose concentration. They do not replace the full results.

The short book contributed USD 185,170 over the full period while longs lost USD 7,100 before extra impact. A comparison controlling for time, volatility, liquidity, direction-related covariates and month leaves a wide interval around the short advantage. A short-only rule would be a new research choice.

## Two practical findings

**Commission minimums matter.** For a USD 100,000 parent, requiring entry requests of at least 44 shares until the final five seconds improved simulated profit by USD 7,239 across the 55 later opportunities under daily impact. Removing the minimum charge while preserving both fill paths left just USD 179 of that difference. At USD 2 million, batching reduced deployment and slightly reduced profit. The priority is to check real fee aggregation with a broker.

**The timing of displayed depth matters for further research.** The signed difference between the depth-weighted price and the midpoint over four minutes ending at the initial break was negatively associated with subsequent profit. A retrospective one-variable forecast reduced squared error by 7.31% on 55 later outcomes. The simultaneous 95% interval across 16 comparisons ran from −0.46% to +15.08%. The [wider audit](SELECTION_AUDIT.md) includes the full screening history and widens the bounds to −1.93% and +16.55% across 82 forecasts. Choosing a predictor from the training data each month reduced error by only 2.53%. Hourly NVDA observations and CRWV breakouts provided little independent support for the mechanism. We froze only the forecast. The [prospective protocol](PROSPECTIVE_PROTOCOL.md) specifies 252 new sessions with no trading, refitting or interim selection.

[Paper](RESEARCH_PAPER.md) · [Professor discussion](PROFESSOR_DISCUSSION.md) · [Validation](VALIDATION.md) · [Evidence and reproduction](REPRODUCIBILITY.md)
