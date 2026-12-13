# How much NVDA can an intraday strategy actually trade?

*An extension of my opening-range research into institutional execution, market microstructure and return forecasting.*

[**Start here: strategy walkthrough**](STRATEGY.md) | [Original project](https://github.com/ananya-sampat/nvda-intraday-research/tree/main) | [Full alpha paper (PDF)](reports/alpha/RESEARCH_PAPER.pdf) | [Reproduction guide](reports/PUBLICATION.md)

## The short version

My original NVDA strategy was profitable in a historical simulation, but the average position was only worth about USD 1,922. I wanted to find out what would happen if I tried to trade roughly a thousand times as much.

That led to two separate questions: could I actually build a position that large, and could I identify the breakouts worth spending that much on?

The research uses 163 previously examined trading sessions (April–November 2026), with more than 506 million normalized NVDA Nasdaq event records. The results are simulations, not live fills.

## 1. What is the strategy?

The five-minute institutional reference trades the same morning breakout as my original project. The gross-return ridge candidate adds a forecast filter before placing an order.

```mermaid
flowchart TD
    A[Observe first 15 minute-end midpoints] --> B[First breakout]
    B --> C{Confirmed one minute later?}
    C -->|No| D[Skip day]
    C -->|Yes| E[Calculate desired position]
    E --> F{Optional ridge filter passes?}
    F -->|No| D
    F -->|Yes or reference| G[Build parent over five minutes]
    G --> H[Monitor stop, target and time]
    H --> I[Liquidate position]
```

| Parameter | Five-minute reference and ridge candidate |
|---|---|
| Instrument | NVDA only |
| Signal | 15-minute opening range, one-minute confirmation |
| Reference capital reserve (illustrative) | USD 2.5 million |
| Entry request ceiling | USD 2 million |
| Position-sizing risk budget | USD 25,000 |
| Entry duration | 5 minutes, front-loaded |
| Execution constraints | 25% of consumed-side depth; 5% causal entry participation |
| Order latency | 500 ms |
| Exit triggers | 80 bp stop, 160 bp target, 30 minutes from first fill, or session liquidation |
| Ridge filter | Optional; predict signed 30-minute return, adjust for historical gross-to-net gap, apply volatility hurdle |

I use USD 2.5 million as the reference capital reserve, with a USD 2 million entry request ceiling and an independently specified USD 25,000 sizing risk budget (1% of the reserve). Actual entry value can be lower; the reserve is not a verified broker margin requirement. Exit triggers are not guaranteed fill prices. The ridge candidate is a research comparison, not a deployed strategy.

[Read the worked trade example, all 12 predictors, sizing formula and execution rules →](STRATEGY.md)

## 2. Why couldn't I just increase capital?

The initial capacity experiment mechanically scaled the original USD 25,000 allocation by 1,000 to USD 25 million. This was a historical scaling test, not the capital reserve of the later strategy. Increasing the original risk and exposure limits left the strategy constrained by displayed liquidity. Splitting an order into smaller children and accounting for event-level book changes allowed the simulator to execute more over time.

| Execution model | Mean entry notional (USD) | Net P&L (USD) |
|---|---:|---:|
| Original small-order IOC | 1,922 | 256 |
| Original IOC with 1,000× nominal allocation | 3,151 | 81 |
| Conservative parent, smaller displayed side | 544,298 | 64,785 |
| Same parent, side actually consumed | 976,744 | 143,127 |
| Event-driven five-minute parent | 1,764,283 | 178,070 |
| Event-driven ten-minute parent | 1,904,468 | 169,928 |

All rows use 163 sessions and modeled base costs before additional impact. The last two impose a separate USD 2 million request ceiling. The execution rules and completed trade populations differ.

![Capacity and execution](results/liquidity/figures/02_sampled_and_event_capacity.png)

The ten-minute router reached **991×** the original average entry value, but earned less than the five-minute router. A hypothetical USD 2 million order represented a median 2.39% of subsequent five-minute Nasdaq prints; that does not guarantee accessible liquidity.

## 3. What happens when I include market impact?

The five-minute reference earned USD 178,070 after modeled spreads, commissions, slippage and borrow. Its remaining round-trip cost tolerance was only 8.41 bp of total executed entry notional.

On the common 158 dates with lagged impact inputs, a square-root impact scenario reduced profit from USD 165,763 to USD 92,371. An alternative participation stress produced a USD 13,993 loss over all 163 dates.

![Market impact sensitivity](results/liquidity/figures/03_capacity_and_impact.png)

### Capital efficiency at the USD 2.5 million reference reserve

| Five-minute reference metric | Historical result |
|---|---:|
| Mean executed entry notional | USD 1,764,283 |
| Peak inventory exposure | USD 2,030,176 |
| Illustrative stressed reserve | USD 2,220,862 |
| Base net return (163 sessions) | 7.12% |
| Net return after daily square-root impact (158 sessions) | 3.69% |
| Net return under adverse participation stress (163 sessions) | −0.56% |
| Maximum base daily-close drawdown | 3.57% |

These returns are cumulative, not annualized. The stressed reserve combines historical peak exposure, an illustrative 5% price gap and observed base drawdown; it does not establish actual funding or short margin requirements. Changing the reserve denominator does not change the simulated trades, which retain their original sizing and execution rules.

[Capital efficiency table](results/liquidity/tables/capital_efficiency.csv)

Even before additional impact, the 95% block-bootstrap interval for mean daily net P&L was −417 to +2,624 USD. Neither impact model is calibrated to live institutional orders.

## 4. Can I trade fewer, better breakouts?

I tested a ridge model using twelve predictors: breakout strength, opening-range width, volatility, spread, relative volume, order flow, refill, trade pressure, microprice, confirmation velocity, CoreWeave's recent move and the overnight gap.

The models were trained on earlier months and evaluated on the next month. They use the same five-minute execution mechanism as the reference.

| Simulated policy | Trades | Base cost room (bp) | Net after daily impact (USD) | Net after participation stress (USD) |
|---|---:|---:|---:|---:|
| Five-minute reference | 55 | 13.53 | 101,268 | 38,536 |
| Ten-minute reference | 55 | 14.63 | 114,100 | 60,820 |
| Ridge on gross return | 19 | 41.57 | 126,666 | 111,369 |
| Ridge on net return | 20 | 29.89 | 93,494 | 72,555 |

These are comparable results on 79 reused August–November sessions. The reference made USD 138,598 before added impact; gross ridge made USD 139,277 with 19 rather than 55 trades. Cost room means additional break-even round-trip cost relative to entry dollars. The two impact scenarios are alternatives (Y = 0.5 or K = 25).

The improvement looked interesting, but removing November left just USD 2,595 of gross ridge's daily-impact-adjusted profit. No candidate passed the statistical promotion criteria.

## 5. What is the final research conclusion?

One separate predictor looked promising: the microprice displacement opposing a breakout during the four minutes before its initial break. A retrospective one-variable forecast reduced squared error by 7.31%, but its simultaneous confidence interval across 82 comparisons was [−1.93%, +16.55%].

I froze that forecast for a prospective 252-session shadow study. It is not the twelve-feature ridge trading candidate, has no trading threshold and does not authorize orders. The historical results do not yet justify live capital.

## Where to find everything

Start with the [strategy walkthrough](STRATEGY.md). The long papers are supporting evidence, not required reading to understand the trading rule.

| Question | Short explanation | Detailed research |
|---|---|---|
| How does the strategy trade? | [Strategy walkthrough](STRATEGY.md) | [Signal](src/ai_hft/strategy/opening_range.py), [router](src/ai_hft/liquidity/router.py), [forecast](src/ai_hft/alpha/evaluation.py) |
| Why does capacity saturate? | [Capacity summary](reports/institutional/EXECUTIVE_SUMMARY.md) | [Paper](reports/institutional/RESEARCH_PAPER.md), [notebooks](notebooks/institutional/) |
| Can I obtain larger positions? | [Liquidity summary](reports/liquidity/EXECUTIVE_SUMMARY.md) | [Paper](reports/liquidity/LIQUIDITY_STUDY.md), [notebook](notebooks/liquidity/) |
| Does the ridge filter help? | [Alpha summary](reports/alpha/EXECUTIVE_SUMMARY.md) | [PDF](reports/alpha/RESEARCH_PAPER.pdf), [notebooks](notebooks/alpha/) |
| How reliable is the evidence? | [Selection audit](reports/alpha/SELECTION_AUDIT.md) | [Prospective protocol](reports/alpha/PROSPECTIVE_PROTOCOL.md) |
| Where are the results? | [Repository guide](REPOSITORY_GUIDE.md) | [Capacity](results/institutional/), [liquidity](results/liquidity/), [alpha](results/alpha/) |

## Reproduce the research

Use Python 3.12 and the [public reproduction guide](reports/PUBLICATION.md). The public aggregates and notebooks can be inspected without a market-data purchase; exact replay requires licensed data and private checkpoints.

```bash
git clone --branch institutional-research https://github.com/ananya-sampat/nvda-intraday-research.git
cd nvda-intraday-research
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
python -m pytest -q
python scripts/verify_alpha_discovery.py
```

**Methods:** Python, NumPy, Pandas, SciPy, scikit-learn; event-driven execution, ridge regression, chronological estimation, block bootstrapping and simultaneous inference.

All results are historical counterfactual simulations on reused data. Raw licensed market data and private execution ledgers are not distributed with the research.
