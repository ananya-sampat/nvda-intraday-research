# Research figures and supplementary results

**NVDA 15-Minute Opening Range Breakout with One-Minute Acceptance Confirmation**

These figures and tables accompany the opening-range research paper and provide additional detail on the signal, execution assumptions and empirical results. The frozen range is the high–low of 09:31–09:45 minute-end midpoint observations. The next-minute price must remain outside the first breached boundary. One entry intent per day; both directions; $25 sizing risk, 80bp stop, 160bp target and 30-minute maximum hold. Fills cross Nasdaq venue quotes after 500ms with depth, freshness, fee, slippage and borrow assumptions.

Verified pooled result: **$131.52 net**, **73 trades**, **0.526%** on $25,000, daily Sharpe **1.55**, maximum daily-close drawdown **0.299%**. Mean-daily-net 95% block-bootstrap interval **[$-0.44, $2.57]** crosses zero. June and August lose money. Examined August–September net **$17.66** becomes **$-11.83** under doubled costs.

All periods have been examined; strategy and risk size were selected through extensive research. Positive historical P&L is verified, but reliable alpha is not. Venue BBO is not NBBO, short locates are assumed, and daily-close drawdown understates intraday risk. No live deployment is recommended from this evidence.

The `figures/` directory contains high-resolution charts for the initial and later evaluations. `tables/` contains the complete verified numerical summary and robustness comparisons. Read the [research paper](../reports/FINAL_REPORT.pdf), [extended technical report](../reports/FINAL_REPORT.md) and [reproduction guide](../REPRODUCIBILITY.md) for definitions and provenance. These are derived licensed-data outputs; no bulk market observations or credentials are included.

<!-- FROZEN_LATER_EVALUATION -->

## Additional historical evaluation

The unchanged frozen NVDA rule was evaluated on **37/37 available sessions, October 1–November 20, 2026**. It earned **$124.78 net (0.499%)** on **20 trades**, versus $131.52 on 73 trades in the previously explored April–September sample. Later daily Sharpe is **4.18** and maximum daily-close drawdown is **0.103%**. The 5-session daily-block-bootstrap 95% interval for mean daily P&L is **[$-1.14, $6.26]**. Doubled fees and slippage produce **$102.95** later-period net. October–November was previously examined for other hypotheses: this is a **strategy-frozen historical evaluation, not a pristine independent research-program holdout**. No entry, exit, sizing or cost parameter was changed.

The `later_` charts and tables preserve the original materials and add the separate frozen historical period. See [the full evaluation](../reports/FINAL_HOLDOUT_EVALUATION.md) for uncertainty and concentration.
