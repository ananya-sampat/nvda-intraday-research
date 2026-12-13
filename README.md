# How much NVDA can an intraday strategy actually trade?

*An extension of my opening-range research into institutional execution, market microstructure, and statistical learning.*

[Original project](https://github.com/ananya-sampat/nvda-intraday-research/tree/main) | [Capacity paper](reports/institutional/RESEARCH_PAPER.md) | [Liquidity paper](reports/liquidity/LIQUIDITY_STUDY.md) | [Alpha paper (PDF)](reports/alpha/RESEARCH_PAPER.pdf) | [Reproduce the results](reports/PUBLICATION.md)

## The short version

In my original project, I developed a 15-minute opening-range breakout strategy for NVDA with a one-minute confirmation period. It was profitable after modeled trading costs, but the average trade was worth only about USD 1,922.

A natural question was what would happen if I tried to trade roughly a thousand times as much. NVDA is a heavily traded stock, so I initially wanted to understand why the original simulation could not accommodate larger orders.

It turned out that increasing the risk budget was the easy part. Finding liquidity, building a position before the signal decayed, and eventually unwinding it were much more interesting problems. Once I had a way to simulate larger orders, I began asking whether the underlying trading signal was strong enough to justify them.

The studies use 163 previously examined trading sessions from April 1 to November 20, 2026, including more than 506 million normalized NVDA Nasdaq event records. There are 120 confirmed breakout signals; the original small-order strategy completed 93 trades.

## 1. Why doesn't increasing capital work?

The original strategy submits an immediate-or-cancel (IOC) order after a breakout is confirmed. Its position size depends on volatility, risk limits, exposure and displayed order book depth.

Increasing the nominal account from USD 25,000 to USD 25 million while keeping the original execution rule barely increased the amount actually traded. The order still had to fit within the available depth at arrival.

![Original IOC capacity](results/institutional/figures/01_frozen_ioc_capacity.png)

I then explored parent orders: instead of trying to execute the entire desired position immediately, the simulator divides it into smaller child orders over time.

The following comparisons summarize the progression of the execution models. Amounts are in USD; net P&L is cumulative over the 163 sessions after modeled base trading costs, before additional impact.

| Execution model | Mean entry notional (USD) | Net P&L (USD) |
|---|---:|---:|
| Original small-order IOC | 1,922 | 256 |
| Original IOC with 1,000× nominal allocation | 3,151 | 81 |
| Conservative parent, smaller displayed side | 544,298 | 64,785 |
| Same parent, side actually consumed | 976,744 | 143,127 |
| Event-driven five-minute parent | 1,764,283 | 178,070 |
| Event-driven ten-minute parent | 1,904,468 | 169,928 |

The ten-minute policy reached approximately **991× the original mean entry notional**, not 991× the original return or account size. The parent models change execution and, relative to the small IOC, which opportunities result in completed trades. The last two rows also impose a USD 2 million request ceiling. This is not a controlled comparison of capital alone.

![Parent order capacity](results/institutional/figures/03_parent_capacity.png)

[Institutional capacity paper](reports/institutional/RESEARCH_PAPER.md) | [Executive summary](reports/institutional/EXECUTIVE_SUMMARY.md) | [Notebooks](notebooks/institutional/)

## 2. Is NVDA actually liquid enough?

I wanted to distinguish liquidity in the market from liquidity that the simulator was allowed to use.

A one-second snapshot only tells me what the book looked like at that instant. Between snapshots, displayed orders can be added, canceled or executed. I investigated this replenishment using the underlying event messages and changed the depth constraint to use the side of the book my order would actually consume.

For a hypothetical USD 2 million order, the median fraction of subsequent Nasdaq traded volume required was:

| Execution window | Fraction of observed venue volume |
|---|---:|
| One minute | 10.75% |
| Five minutes | 2.39% |
| Ten minutes | 1.25% |

![Observed trading volume around signals](results/liquidity/figures/01_observed_volume.png)

These ratios describe historical prints, not guaranteed executable liquidity. Nasdaq MBP-1 observes the best displayed bid and ask on one venue, not the entire national market or hidden liquidity.

The five-minute reference router uses a 500 ms cooldown, 25% of consumed-side displayed depth, a two-basis-point price collar and a causal 5% entry participation governor. It completed about 91.2% of its risk-sized request on average; the ten-minute version reached 98.4%.

![Capacity under different execution assumptions](results/liquidity/figures/02_sampled_and_event_capacity.png)

[Liquidity study](reports/liquidity/LIQUIDITY_STUDY.md) | [Execution notebook](notebooks/liquidity/01_signal_windows_and_execution.ipynb)

## 3. How much of the profit survives execution costs?

The longer entry window filled more shares but earned less in the simulation. The five-minute policy generated USD 282,145 in midpoint-reference gross P&L, of which USD 104,075 was consumed by base costs.

| Cost component | USD |
|---|---:|
| Spread | 23,242 |
| Modeled adverse slippage | 42,323 |
| Child-order commissions | 37,972 |
| Short borrowing | 537 |

Component rounding accounts for the one-dollar difference from the rounded total. The five-minute reference had only **8.41 bp** of additional round-trip cost tolerance, measured relative to total executed entry notional.

Market impact is particularly difficult to estimate here. Historical prices do not reflect the counterfactual effect of my simulated orders. I therefore considered separate hypothetical cost overlays rather than treating impact as an observed quantity.

A daily square-root impact model takes the form

$$
I = Y\sigma\sqrt{Q/V},
$$

where the impact scale depends on a coefficient, volatility and order size relative to reference volume. In the study the volatility and daily volume forecasts use earlier sessions only; the overlay charges both sides of the transaction.

At an illustrative coefficient of 0.5, the five-minute reference fell from USD 165,763 to USD 92,371 on the same 158 dates with eligible lagged impact forecasts. A separate adverse participation scenario produced a USD 13,993 loss over all 163 dates. The overlays are alternatives, not cumulative charges.

![Capacity and impact sensitivity](results/liquidity/figures/03_capacity_and_impact.png)

Even before additional impact, the five-minute reference's 95% block-bootstrap interval for mean daily net P&L was −417 to +2,624 USD. Neither impact model is calibrated to actual broker fills, and the original capital reservation and margin requirements are not established.

[Impact and break-even estimates](results/liquidity/tables/impact_break_even.csv) | [Execution comparison](results/liquidity/tables/execution_comparison.csv)

## 4. Could better signals make larger trades worthwhile?

After studying execution, I became interested in whether trading less often might be more useful than trying to fill more shares on every breakout.

I compared order flow, microprice, volatility, liquidity and alternative intraday opportunities, as well as ridge regression and nonlinear forecasting. The models are fitted chronologically, using earlier months and withholding the immediately preceding session.

The common comparison below uses 79 August–November sessions, with 55 eligible breakouts and a USD 2 million request ceiling. The historical sample had already been examined, so this is not an independent test.

| Simulated policy | Trades | Base cost room (bp) | Net after daily impact (USD) | Net after participation stress (USD) |
|---|---:|---:|---:|---:|
| Five-minute reference | 55 | 13.53 | 101,268 | 38,536 |
| Ten-minute reference | 55 | 14.63 | 114,100 | 60,820 |
| Ridge on gross return | 19 | 41.57 | 126,666 | 111,369 |
| Ridge on net return | 20 | 29.89 | 93,494 | 72,555 |

Cost room is base net profit per dollar of total executed entry notional, expressed in basis points: the additional round-trip cost that would exhaust historical profit. The impact columns apply one additional model at a time (daily Y = 0.5 or participation K = 25).

The gross-return model made USD 139,277 before added impact, compared with USD 138,598 for the five-minute reference, while trading only 19 times. However, excluding November left just USD 2,595 of its daily-impact-adjusted profit. No candidate cleared the prespecified promotion criteria.

![Comparison of strategy performance and uncertainty](results/alpha/figures/03_paired.png)

A separate finding concerned commission minimums. Batching small child orders improved the USD 100,000 simulation by USD 7,239 after daily impact on the later opportunities; removing the minimum commission reduced that difference to USD 179. The result is largely a fee-model effect, not a new trading signal.

[Alpha paper (PDF)](reports/alpha/RESEARCH_PAPER.pdf) | [Executive summary](reports/alpha/EXECUTIVE_SUMMARY.md) | [Performance table](results/alpha/tables/performance.csv)

## 5. What does the order book tell us before a breakout?

One of the more unexpected patterns concerned the displayed liquidity opposing an opening-range move.

Let $b_t$ and $a_t$ denote the best bid and ask prices, with displayed sizes $q_b$ and $q_a$. The midpoint and depth-weighted microprice are

$$
m_t=\frac{a_t+b_t}{2},\qquad
p_t^*=\frac{a_t q_b+b_t q_a}{q_b+q_a}.
$$

If $s$ is the direction of the breakout, the signed microprice displacement is

$$
u_t=10^4s\frac{p_t^*-m_t}{m_t}.
$$

I examined its average over the four minutes ending at the initial break. The feature can be used with the breakout direction only after the subsequent confirmation minute. A possible explanation for the negative association with later net returns is that a breakout sustained against heavier opposing depth reflects persistent buying or selling pressure. Conditioning on successful breakouts could also create the pattern.

A retrospective one-variable ridge forecast reduced squared prediction error by 7.31% relative to a training-only constant on 55 later outcomes. But after expanding the multiple-testing adjustment to 82 forecast comparisons, the simultaneous 95% interval was [−1.93%, +16.55%], with adjusted p = 0.159. Choosing the predictor anew from earlier months reduced error by only 2.53%.

![Feature selection and forecast uncertainty](results/alpha/review/selection.png)

I therefore froze a non-trading forecast for 252 genuinely new sessions, requiring at least 150 paired forecasts. No prospective data have been accessed as part of the reported study. The protocol does not authorize trading.

[Feature definitions](reports/alpha/FEATURES.md) | [Selection audit](reports/alpha/SELECTION_AUDIT.md) | [Prospective protocol](reports/alpha/PROSPECTIVE_PROTOCOL.md) | [Precision analysis](reports/alpha/PROSPECTIVE_PRECISION.md)

## 6. What I learned

The original project started with the question of whether an intraday price move could be predicted. This extension made me realize that identifying a signal, obtaining the intended position and preserving the return during execution are distinct problems.

The historical simulation suggests that much larger orders may be feasible under different execution assumptions. It does not establish that those orders could be filled at the modeled prices in live trading. More capital did not solve the statistical uncertainty, and better historical profit per traded dollar did not necessarily mean better total profit.

The next step is independent forecast evidence and better information about actual execution costs, not another search for profitable parameters on these same 163 sessions.

## 7. Explore the research

| Study | Paper | Notebooks | Results |
|---|---|---|---|
| Institutional capacity | [Markdown](reports/institutional/RESEARCH_PAPER.md) | [3 notebooks](notebooks/institutional/) | [Tables and figures](results/institutional/) |
| Event-level liquidity | [Markdown](reports/liquidity/LIQUIDITY_STUDY.md) | [1 notebook](notebooks/liquidity/) | [Tables and figures](results/liquidity/) |
| Alpha discovery | [19-page PDF](reports/alpha/RESEARCH_PAPER.pdf) · [Markdown](reports/alpha/RESEARCH_PAPER.md) | [3 notebooks](notebooks/alpha/) | [Tables and figures](results/alpha/) |

The original nine-page [opening-range paper](reports/FINAL_REPORT.pdf) is also retained. For the full project narrative, see the [main branch](https://github.com/ananya-sampat/nvda-intraday-research/tree/main).

## 8. Running the project

Python 3.12 is recommended.

```bash
git clone --branch institutional-research https://github.com/ananya-sampat/nvda-intraday-research.git
cd nvda-intraday-research
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-final.txt
python -m pip install -e . --no-deps
```

The released aggregate tables, figures and saved notebooks can be inspected without purchasing market data. Exact historical replay requires the licensed inputs and private checkpoints described in the reproduction guides.

```bash
python examples/synthetic_signal.py
python -m pytest -q
python scripts/verify_alpha_discovery.py
```

The synthetic example demonstrates signal logic only, not historical profitability. The historical validation includes accounting checks on 2,143,041 liquidity-study child fills and 2,312,599 newly simulated alpha-study child fills. The alpha study reconciled 5,442 contract rows including the archived ten-minute reference. These are not independent observations. See the [validation guide](reports/alpha/VALIDATION.md) for the scope of the checks.

[Public edition guide](reports/PUBLICATION.md) | [Capacity reproduction](reports/institutional/REPRODUCIBILITY.md) | [Liquidity reproduction](reports/liquidity/REPRODUCIBILITY.md) | [Alpha reproduction](reports/alpha/REPRODUCIBILITY.md)

## Tools and methods

**Programming:** Python, NumPy, Pandas, SciPy, scikit-learn, PyArrow, Matplotlib

**Market data:** Databento XNAS.ITCH MBP-1

**Quantitative methods:** Volatility estimation, ridge regression, chronological model fitting, block bootstrap, simultaneous inference, forecast evaluation

**Trading:** Parent-child execution, market microstructure, order book imbalance, liquidity participation, transaction cost and impact modeling

---

All trading results are historical counterfactual simulations, not live returns or a recommendation to allocate capital. Raw licensed market data and private execution ledgers are not distributed with this research.
