# Research limitations

The central limitation is strategy selection. The opening-range rule emerged from an adaptive sequence of experiments, and both the April–September and October–November periods were previously examined. The later evaluation held the strategy fixed, but it does not constitute a genuinely independent holdout for the broader research program.

The initial sample contains 73 completed trades across 126 sessions; the later sample contains 20 across 37 sessions. The primary five-session block-bootstrap intervals for mean daily net P&L include zero in both periods. The initial sample has two losing months and fails doubled-cost stress in August–September. The later sample remains positive under doubled fees and slippage, but its gains are concentrated in November and a few winning trades. These observations limit claims about a stable expected return.

The execution model is conditional on Nasdaq venue MBP-1 quotes rather than consolidated NBBO. Displayed depth does not guarantee a live fill. Routing, hidden liquidity, matching-engine behavior, additional market impact, broker-specific fees and actual short locates are not independently verified. The modeled receive and arrival clocks do not establish a production connection's latency.

The opening range consists of sampled minute-end midpoints, not full intraminute OHLC extremes. The nominal $25 sizing budget is not a guaranteed loss cap, and daily-close drawdown does not capture intraday marked risk.

The raw licensed market data and detailed private ledgers are not distributed. Independent replay requires appropriate licensed inputs. The original notebook execution used isolated IPython processes because Jupyter kernel sockets were unavailable; saved outputs and notebook schemas were validated.

For the full analysis, see the [research paper](FINAL_REPORT.pdf), [extended report](FINAL_REPORT.md) and [later evaluation](FINAL_HOLDOUT_EVALUATION.md). Earlier limitations remain preserved in the [archive](../archive/pre_final_documentation/).
