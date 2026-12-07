# Can NVIDIA's opening moves be traded?

*From an AI infrastructure pairs-trading hypothesis to an execution-aware intraday strategy.*

[Research paper (PDF)](reports/FINAL_REPORT.pdf) · [Research notebooks](notebooks/) · [Later evaluation](reports/FINAL_HOLDOUT_EVALUATION.md) · [Reproduction guide](REPRODUCIBILITY.md)

## The short version

I started with a question about NVIDIA and CoreWeave. I ended up studying NVIDIA's opening price discovery instead. In between, I learned why an interesting statistical relationship is not necessarily a tradable signal.

| Historical simulation | Apr–Sep 2026 | Oct 1–Nov 20, 2026 |
|---|---:|---:|
| Sessions | 126 | 37 |
| Trades | 73 | 20 |
| Net P&L | +$131.52 | +$124.78 |
| Return on $25,000 | 0.526% | 0.499% |
| Daily Sharpe | 1.55 | 4.18 |
| Maximum daily-close drawdown | 0.299% | 0.103% |

Both periods were previously explored during the research program. The later evaluation uses unchanged strategy parameters, but is not a pristine independent holdout. Both mean-P&L confidence intervals include zero.

![Equity and drawdown](results/figures/04_equity_drawdown.png)

## 1. Two stocks, one hypothesis

NVIDIA supplies GPUs; CoreWeave builds cloud infrastructure around them. Their economic connection made me wonder whether price discovery in one stock could help predict the other.

I investigated lead–lag relationships, reversals, dislocations, cointegration and passive execution using Nasdaq market data. None established robust after-cost predictive value. Instead of forcing the original hypothesis into a trading strategy, I narrowed the question: could NVDA's own opening price action be useful?

![Research funnel](results/figures/12_research_funnel.png)

## 2. A breakout is easy to spot. Trading it is harder.

The opening range captures early price discovery. The strategy asks whether a breakout that survives another completed minute contains useful continuation information.

![Annotated opening-range example](results/figures/01_opening_range_example.png)

1. Observe the 15 minute-end midpoints from 09:31 to 09:45 New York time; require at least 10 bp of range.
2. Identify the first fresh breakout by 11:30 and confirm it at the following minute endpoint. If confirmation fails, skip the day.
3. Size using trailing volatility, a $25 risk budget, a 75-share limit, a $10,000 exposure cap and displayed liquidity.
4. Model arrival at the Nasdaq quote after 500 ms, subject to freshness and depth checks.
5. Exit at an 80 bp stop, 160 bp target or 30-minute holding limit; retry failed exits and require flat closing inventory.

Long and short rules are symmetric. The range is sampled midpoint data, not OHLC, and the sizing budget is not a guaranteed loss limit.

[Strategy implementation](src/ai_hft/strategy/opening_range.py) · [Frozen parameters](configs/final_strategy.json) · [Mathematical derivation](notebooks/02_strategy_and_mathematics.ipynb)

## 3. Make the backtest pay for its trades

A signal is not a fill. The simulation uses Databento XNAS.ITCH MBP-1 data and causal one-second features, accounts for exchange and capture timestamps, and models spread, latency, available depth, slippage, commissions and short borrow.

```mermaid
flowchart TD
    A[Nasdaq order-book data] --> B[Causal features and quote validation]
    B --> C[Opening-range signal]
    C --> D[Volatility and liquidity sizing]
    D --> E[Arrival-state IOC simulation]
    E --> F[Cash and inventory accounting]
    F --> G[Performance and robustness checks]
```

![Gross versus net P&L](results/figures/03_gross_net_pnl.png)

## 4. Did it actually work?

The unchanged rule earned positive modeled net P&L in both historical periods. But the result is more interesting than a single Sharpe ratio.

![Monthly results](results/figures/05_monthly_pnl.png)

- June and August lost money.
- August–September net P&L fell from $17.66 to −$11.83 under doubled explicit costs.
- The later period remained positive at $102.95 with doubled fees and slippage.
- The 95% block-bootstrap intervals for mean daily P&L were [−$0.44, $2.57] and [−$1.14, $6.26], respectively.

![Later historical evaluation](results/final_holdout/figures/01_later_equity.png)

The conclusion is a functioning research algorithm with positive selected historical performance, **not established alpha**. Adaptive research creates selection bias, Nasdaq BBO is not NBBO, and modeled fills do not guarantee live execution.

[Original metrics](results/final/tables/performance_summary.csv) · [Later metrics](results/final_holdout/metrics.csv) · [Cost sensitivity](results/final_holdout/execution_sensitivity.csv)

## 5. Explore the project

| Notebook | What it covers |
|---|---|
| [01 — Market data](notebooks/01_market_data_and_eda.ipynb) | Exploratory analysis and microstructure |
| [02 — Strategy mathematics](notebooks/02_strategy_and_mathematics.ipynb) | Signal, sizing and volatility |
| [03 — Execution](notebooks/03_backtesting_and_execution.ipynb) | Fill assumptions and accounting |
| [04 — Performance](notebooks/04_strategy_performance.ipynb) | P&L, trades and drawdowns |
| [05 — Robustness](notebooks/05_robustness_and_conclusions.ipynb) | Cost sensitivity and uncertainty |

For code and architecture, see the [repository guide](REPOSITORY_GUIDE.md). The historical validation records report 74 passing tests, five executed notebooks, causal execution checks and exact archived trade-clock reconciliation. See the [validation manifest](results/final_holdout/validation_manifest.json).

## 6. Try it without market data

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
python examples/synthetic_signal.py
python -m pytest -q
```

The example calls the actual frozen signal generator on invented quotes, showing a confirmed breakout and a failed confirmation. It does not simulate fills or claim historical returns. Full replay requires licensed Databento inputs; saved notebooks, figures and reports are available without them. See [REPRODUCIBILITY.md](REPRODUCIBILITY.md).

---

Historical research only; not a live-trading recommendation.
