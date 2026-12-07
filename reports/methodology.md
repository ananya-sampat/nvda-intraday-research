# Opening-range strategy methodology

The [extended technical report](FINAL_REPORT.md), Sections 4–12, provides the full mathematical formulation; the [research paper](FINAL_REPORT.pdf) gives a shorter account. Earlier methodology is preserved under `archive/pre_final_documentation/`.

The selected target is NVDA. The first fifteen minute-end observable midpoints (09:31–09:45 New York) define the sampled opening range. A first fresh breakout by minute 120 must persist at the next minute; a failed first confirmation ends the session search. Entry sizing and exits preserve the archived algorithm, including the $25 nominal risk budget, 80bp stop, 160bp target, 30-minute holding horizon, and inherited liquidation cutoff 91 seconds before close. See `configs/final_strategy.json` and `src/ai_hft/strategy/opening_range.py`.

Market data are licensed Databento XNAS.ITCH MBP-1. Decisions use only records observable by the decision clock. The execution model crosses the latest eligible arrival-time venue book at 500ms with no waiting for future quotes. Maximum quote age is 2 seconds and participation is 25% of displayed arrival-side size. Adverse slippage is 1bp per leg, fees max($0.008/share,$0.35/order), and short borrow 10% annualized over actual elapsed time. No midpoint fills are assumed.

The complete 126-session April–September 2026 native replay matches all five archived scenario trade memberships, integer clocks and quantities; maximum numeric error is below 3e-14 dollars. Cash, inventory, causal clocks and mandatory end-of-day liquidation are checked. Summary statistics use all sessions, including no-trade days, a fixed $25,000 daily capital denominator, and a moving-block bootstrap of daily P&L (5-session blocks, fixed seed). Sharpe is descriptive and unadjusted for strategy selection.

April–July is examined development and August–September is reused exploratory validation. October–November is previously examined history and is not used to retune this final strategy. No independently new forward sessions were evaluated. The simple unconfirmed opening-breakout comparison is a fixed ablation, not a new optimization.

Reproduce with `python scripts/finalize_project.py --workers 2`; see the [reproduction guide](../REPRODUCIBILITY.md) for installation, licensed-data requirements and notebook execution options. Reproduce in a separate checkout to preserve the published manuscript. Raw processing stays outside notebooks.
