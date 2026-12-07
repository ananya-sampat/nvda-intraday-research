# Exploratory strategy search: experiment summary

This note records the stage of the research that led to the NVDA opening-range confirmation rule. It predates the reconciled replay and later historical evaluation; see the [research paper](FINAL_REPORT.pdf) for the current account.

The search compared 37 signal configurations (35 mechanism-based configurations and two drift baselines) across NVDA and CRWV, followed by six sizing and capacity replays. The sample comprised 84 April–July development sessions and 42 previously examined August–September validation sessions. Shortlisted rules were evaluated at 100, 500 and 1,000 ms using arrival-state IOC execution, alongside doubled-cost and long-only diagnostics.

The strongest selected pooled candidate was NVDA's 15-minute opening-range breakout with one-minute confirmation and a nominal $25 risk budget. It earned $131.52 after modeled costs across 73 trades at 500 ms. Its annualized daily Sharpe was 1.55 and maximum daily-close drawdown was 0.299% on $25,000 fixed capital. However, the five-session block-bootstrap interval for mean daily net P&L was −$0.44 to $2.57, June and August lost money, and doubling explicit costs reversed August–September net P&L from $17.66 to −$11.83.

The joint maximum-statistic bootstrap compared 43 development portfolios; the smallest adjusted p-value was 0.9780. This does not account for the full earlier adaptive search. No independent positive expected return was established.

## Implementation and provenance

At this stage, 56 tests passed. A standalone replay matched an archived trade's clocks, quantity and accounting. Later validation expanded the suite to 67 and then 74 passing tests. The experiment registry contains 57 stage records, alongside the legacy registry and leaderboard. Early engineering issues involving a missing spread feature and uninitialized refinement context were resolved before affected results were published; the original records remain available.

The historical search used licensed cached data, checkpointed automated experiment execution and read-only inputs. It did not use synthetic replacement prices or request additional paid data. The selected candidate was retained for research evaluation, not live trading.

## Reproduction

The historical search entry point is `PYTHONPATH=src python scripts/run_research_loop.py --budget-seconds 1200 --workers 2`. It performs exploratory search and can regenerate historical artifacts; use a separate checkout. For the fixed-rule replay, use the [reproduction guide](../REPRODUCIBILITY.md). Forward mode rejects dates through November 20, 2026, which were already examined.
