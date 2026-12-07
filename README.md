# Can NVIDIA's opening moves be traded?

*An exploration of intraday trading strategies using Nasdaq order book data.*

[Research Paper (PDF)](reports/FINAL_REPORT.pdf) | [Research History](reports/README.md) | [Notebooks](notebooks/) | [Extended Evaluation](reports/FINAL_HOLDOUT_EVALUATION.md) | [Reproduce the Results](REPRODUCIBILITY.md)

## The short version

I originally started this project because I was interested in the relationship between NVIDIA and CoreWeave. Given how closely connected their businesses are, I wondered whether movements in one stock could help predict movements in the other.

After testing several strategies, I found that this relationship wasn't particularly useful for trading once I accounted for transaction costs. However, exploring the intraday data led me to another idea.

I eventually developed a **15-minute opening-range breakout strategy with one-minute confirmation** for NVDA. The idea is to observe the range of minute-end midpoint prices during the first 15 minutes of the trading day, wait for a breakout, and check whether the next minute-end midpoint remains outside that range before submitting a trade signal.

I backtested the strategy across 163 trading sessions using Nasdaq order book data, accounting for latency, liquidity, spreads, slippage, commissions, and short borrowing costs.

Here's how it performed:

| Metric | Apr–Sep 2026 | Oct–Nov 2026 |
|---|---:|---:|
| Trading sessions | 126 | 37 |
| Completed trades | 73 | 20 |
| Net P&L | +\$131.52 | +\$124.78 |
| Return on \$25,000 | 0.526% | 0.499% |
| Daily Sharpe ratio | 1.55 | 4.18 |
| Maximum daily-close drawdown | 0.299% | 0.103% |

![Equity and drawdown](results/figures/04_equity_drawdown.png)

Although the strategy was profitable after modeled costs in both periods, neither period establishes a statistically significant trading edge. Both periods had also been explored during earlier stages of the project.

## 1. Why NVIDIA and CoreWeave?

CoreWeave relies heavily on NVIDIA GPUs for its cloud computing business. Given this relationship, I was curious about whether the two stocks responded to new information at different speeds.

For example, if NVIDIA experienced a sudden price movement, would CoreWeave follow shortly afterward? And if it did, would there be enough time to actually trade on that information?

I explored several approaches:

- Lead–lag relationships
- Order flow imbalance
- Short-term momentum and reversal
- Price dislocations
- Cointegration and statistical arbitrage
- Passive limit order execution

Some of these ideas looked promising initially, but the results became less convincing once I introduced realistic execution assumptions.

This led me to focus on NVDA itself, particularly its behavior around the market open.

![Research process](results/figures/12_research_funnel.png)

## 2. What happens in the first 15 minutes?

The market open is particularly interesting because investors are reacting to information that has accumulated overnight, often resulting in large price movements and increased trading activity.

I wanted to see whether the direction in which NVDA breaks out of its initial trading range contains useful information about its subsequent price movement.

One problem with trading breakouts is that the price might briefly cross a boundary before reversing. Instead of entering immediately, I introduced a confirmation period of one minute.

The trade-off is interesting: waiting might help avoid false breakouts, but it also means entering later and potentially missing part of the price movement.

![Opening-range example](results/figures/01_opening_range_example.png)

### The trading strategy

1. Record the midpoint price at each minute endpoint during the first 15 minutes of trading.
2. Calculate the highest and lowest of these observations.
3. Wait for the first price breakout above or below the range.
4. Check whether the price remains outside the range one minute later.
5. If confirmed, generate a long or short entry signal accordingly.
6. If confirmation fails, skip the trading day.
7. Exit based on a stop-loss, profit target, or maximum holding period.

Only one entry attempt is allowed per trading session, and the initial breakout must occur by 11:30 AM.

The opening range must also be at least 10 basis points wide. Since the range is constructed from minute-end midpoint observations, it differs from a traditional OHLC-based opening range.

### Strategy parameters

| Parameter | Value |
|---|---:|
| Opening range | 15 minutes |
| Confirmation period | 1 minute |
| Minimum opening range | 10 bps |
| Stop-loss | 80 bps |
| Profit target | 160 bps |
| Maximum holding period | 30 minutes |
| Maximum position | 75 shares |
| Maximum exposure | \$10,000 |
| Position-sizing risk budget | \$25 |
| Execution latency | 500 ms |

[Strategy implementation](src/ai_hft/strategy/opening_range.py) | [Configuration](configs/final_strategy.json)

## 3. How much should I trade?

Rather than trading a fixed number of shares every time, I size each position based on recent volatility, available liquidity, and exposure constraints.

Let:

- $m_t$ be the current midpoint price
- $\hat{\sigma}_t$ be the trailing RMS of minute log returns
- $h$ be the maximum holding period in seconds
- $B_t$ and $A_t$ be the displayed bid and ask sizes

The estimated price-risk scale is

$$
d_t = \max\left(0.008,\hat{\sigma}_t\sqrt{\frac{h}{60}}\right).
$$

The position size is then

$$
q_t =
\left\lfloor
\min\left(
75,
\frac{10000}{m_t},
\frac{25}{m_t d_t},
0.25\min(B_t,A_t)
\right)
\right\rfloor.
$$

This reduces position sizes when volatility is higher or displayed liquidity is limited, while maintaining fixed exposure constraints.

The \$25 risk budget is used for sizing and does not guarantee a maximum realized loss.

[More on the strategy mathematics](notebooks/02_strategy_and_mathematics.ipynb)

## 4. Making the backtest more realistic

One of the more interesting parts of this project was figuring out how to simulate execution.

Even if a strategy correctly predicts the direction of a price movement, that doesn't necessarily mean I can trade at the price I observe when generating the signal.

I used Databento's XNAS.ITCH MBP-1 data to model execution using the Nasdaq order book rather than assuming trades occur at the midpoint price.

The backtest accounts for:

- Bid–ask spreads
- Execution latency
- Available displayed liquidity
- Stale quotes
- Immediate-or-cancel orders
- Commissions
- Adverse slippage
- Short borrowing costs
- Failed execution attempts

I also incorporated timestamp validation and no-look-ahead checks to ensure that trading decisions only use information available at the time.

```mermaid
flowchart TD
    A[Nasdaq Order Book Data] --> B[Data Cleaning and Validation]
    B --> C[Feature Engineering]
    C --> D[Opening-Range Breakout]
    D --> E{Breakout Confirmed?}
    E -->|No| F[Skip Trading Day]
    E -->|Yes| G[Position Sizing]
    G --> H[Execution Simulation]
    H --> I[Position Management]
    I --> J[Performance Evaluation]
    J --> K[Robustness Testing]
```

The difference between gross and net P&L illustrates why these assumptions matter.

![Gross vs. net P&L](results/figures/03_gross_net_pnl.png)

[Execution notebook](notebooks/03_backtesting_and_execution.ipynb)

## 5. Results

### April–September 2026

The strategy generated \$131.52 in net P&L across 73 completed trades and 126 trading sessions.

| Metric | Result |
|---|---:|
| Net P&L | \$131.52 |
| Daily Sharpe ratio | 1.55 |
| Win rate | 53.42% |
| Profit factor | 1.419 |
| Maximum daily-close drawdown | 0.299% |

![Monthly P&L](results/figures/05_monthly_pnl.png)

The strategy was not consistently profitable every month. June and August, in particular, produced negative returns.

### October–November 2026

I evaluated the same strategy on an additional 37 trading sessions without changing its parameters, sizing rules, or execution assumptions.

It generated \$124.78 in net P&L across 20 completed trades.

![Extended evaluation](results/final_holdout/figures/01_later_equity.png)

The later period performed better relative to the amount of time examined, although the smaller sample makes it difficult to draw strong conclusions.

October and November had previously been explored for other hypotheses, so I would not consider this a completely independent out-of-sample evaluation.

[Original results](results/final/tables/performance_summary.csv) | [Extended evaluation](results/final_holdout/metrics.csv)

## 6. How sensitive are the results?

I was particularly interested in whether the strategy would remain profitable if my execution assumptions were too optimistic.

I tested execution latencies of 100 ms, 500 ms, and 1,000 ms, as well as increased transaction costs.

![Latency sensitivity](results/figures/09_latency.png)

Doubling explicit execution costs turned the August–September result from a profit of \$17.66 into a loss of \$11.83.

Interestingly, the October–November evaluation remained profitable at \$102.95 when fees and slippage were doubled.

![Cost sensitivity](results/final_holdout/figures/05_execution_sensitivity.png)

I also used block bootstrapping to estimate the uncertainty surrounding mean daily P&L while accounting for potential temporal dependence.

| Period | 95% confidence interval |
|---|---:|
| April–September | [-\$0.44, \$2.57] |
| October–November | [-\$1.14, \$6.26] |

Both confidence intervals include zero, meaning I cannot confidently conclude that the strategy has a positive expected return.

## 7. What I learned

I went into this project expecting to find an interesting trading relationship between two AI-related stocks. Instead, much of the project became an investigation into how difficult it is to distinguish a genuine trading signal from noise.

A few things stood out to me:

- Economically related companies do not necessarily provide useful predictive signals for each other.
- A statistically interesting relationship can disappear once trading costs are introduced.
- Waiting for additional confirmation involves a trade-off between potentially avoiding false signals and entering at a worse price.
- Execution assumptions can have a substantial effect on the apparent profitability of a strategy.
- A positive backtest is not sufficient evidence of a reliable trading edge.

If I were to continue this project, I would be interested in evaluating the frozen strategy on genuinely unseen market data, investigating its behavior under different volatility regimes, and understanding whether order book imbalance provides useful additional information at the breakout.

I would also like to investigate whether the opening-range confirmation period should depend on market conditions rather than being fixed.

## 8. Explore the research

The notebooks walk through the project from the initial data analysis to the final strategy and robustness tests.

| Notebook | Description |
|---|---|
| [01 — Market Data and EDA](notebooks/01_market_data_and_eda.ipynb) | Exploring NVDA, CRWV, and intraday market behavior |
| [02 — Strategy and Mathematics](notebooks/02_strategy_and_mathematics.ipynb) | Opening-range construction, signals, volatility, and position sizing |
| [03 — Backtesting and Execution](notebooks/03_backtesting_and_execution.ipynb) | Latency, order book execution, and transaction costs |
| [04 — Strategy Performance](notebooks/04_strategy_performance.ipynb) | Returns, equity curves, trade analysis, and drawdowns |
| [05 — Robustness and Conclusions](notebooks/05_robustness_and_conclusions.ipynb) | Sensitivity analysis, statistical uncertainty, and limitations |

## 9. Repository structure

```text
.
├── notebooks/       # Research walkthrough
├── src/ai_hft/      # Trading and research implementation
│   ├── data/        # Data processing and validation
│   ├── features/    # Feature engineering
│   ├── strategy/    # Trading signals and risk management
│   ├── backtest/    # Execution and portfolio simulation
│   └── models/      # Statistical models
├── configs/        # Strategy parameters
├── scripts/        # Research and reproduction pipeline
├── tests/          # Causality, execution, and accounting tests
├── examples/       # Synthetic-data demonstration
├── results/        # Empirical results and figures
├── reports/        # Detailed research reports
├── archive/        # Earlier research experiments
└── data/           # Data specifications
```

For more detailed navigation, see the [repository guide](REPOSITORY_GUIDE.md).

### Testing and validation

The original research validation recorded 74 passing tests, covering areas including:

- Look-ahead bias
- Signal generation
- Execution constraints
- Cash and inventory reconciliation
- Transaction cost calculations
- Frozen strategy consistency

All five research notebooks were executed and validated.

[Validation manifest](results/final_holdout/validation_manifest.json)

## 10. Running the project

### Installation

Python 3.12 is recommended.

```bash
git clone https://github.com/ananya-sampat/nvda-intraday-research.git
cd nvda-intraday-research

python3.12 -m venv .venv
source .venv/bin/activate

python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
```

### Try the strategy without purchasing market data

```bash
python examples/synthetic_signal.py
```

This example demonstrates how the actual strategy identifies a confirmed breakout and rejects a failed breakout using synthetic quotes. It does not represent historical performance or simulate trade fills.

### Run the tests

```bash
python -m pytest -q
```

### Reproduce the historical backtest

The original research uses licensed Databento market data, which is not distributed with this repository.

The notebooks, figures, reports, and summary statistics are available to explore without purchasing the underlying data.

See [REPRODUCIBILITY.md](REPRODUCIBILITY.md) for instructions on reproducing the complete research pipeline. Run the original publication pipeline in a separate checkout because it regenerates the README and reports, including the older PDF.

## Tools and methods

**Programming:** Python, NumPy, Pandas, SciPy, scikit-learn, PyArrow, Matplotlib

**Market data:** Databento, Nasdaq XNAS.ITCH, MBP-1

**Quantitative methods:** Time-series analysis, cointegration, lead–lag analysis, realized volatility estimation, block bootstrapping, statistical inference

**Trading:** Market microstructure, opening-range breakouts, order book execution, position sizing, transaction cost modeling

**Software engineering:** pytest, Ruff, GitHub Actions, reproducible research pipelines

---

This project is an academic exploration of quantitative trading and market microstructure. All reported trading performance is based on historical simulation rather than live trading.
