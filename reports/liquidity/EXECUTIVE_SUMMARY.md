# What a $2 million NVDA order asks of the market

**NVDA displayed enough turnover to make a multi-minute parent plausible. The strategy had little room for the cost of obtaining those shares.** Across 120 breakout signals, a $2 million order represented a median 10.75% of the next minute’s Nasdaq volume, 2.39% over five minutes and 1.25% over ten. Only eight one-minute windows could accommodate that order at 5% of prints. Over five minutes, 114 could. These are historical Nasdaq prints. National volume and the liquidity accessible to a particular broker remain unknown.

| Execution assumption | Mean entry | Historical net P&L |
|---|---:|---:|
| Archived parent using the smaller decision side | $544,298 | $64,785 |
| Same archived parent using the side actually consumed | $976,744 | $143,127 |
| Event-driven five-minute parent, $2m request and 5% entry governor | $1,764,283 | $178,070 |
| Same reference over ten minutes | $1,904,468 | $169,928 |

All rows include original base costs. The first two use the original risk-sized target. The last two have an additional $2 million request ceiling. The one-variable comparison in the first two rows isolates a simulator restriction. In a separate matched one-second comparison, changing only the replenishment evidence from snapshots to event messages added $474,026 of mean deployment, with a paired 95% interval of $415,296–$534,116.

The five-minute reference took **220 seconds on average to get flat**. It earned $178,070 after $104,075 in base costs, leaving **8.41 bp** of round-trip capacity for extra costs. At the illustrative daily square-root coefficient of 0.5, net fell from $165,763 to $92,371 on the same 158 dates. A separate participation stress at 25 bp per side times the square root of venue participation turned net negative at **−$13,993** on all 163 dates. Neither model has been calibrated to actual institutional fills.

For discussion with the professor, the informative comparison is **size versus earnings**. Extending the window by five minutes brought mean execution to roughly 991× the original $1,922 position, yet reduced net earnings. The 95% interval for the five-minute reference’s mean daily net ran from −$417 to +$2,624 even before additional impact. The data support near-$2 million execution as a research hypothesis. They do not establish a profitable production allocation.

[Full paper](LIQUIDITY_STUDY.md) · [Experiment registry](../../results/liquidity/experiment_registry.jsonl) · [Figures](../../results/liquidity/figures/)
