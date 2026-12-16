# When should I enter an NVDA breakout?

I started this project with two companies. Nvidia supplies the GPUs that CoreWeave uses to sell computing capacity. If news moves one stock first, is there time to trade the other? My lead–lag, spread and reversal experiments gave me little reason to put money behind that idea. They did leave me with a better question. **When a price starts moving, how much of the move is left by the time I can build a position?**

I followed that question from a small opening-range trade to event-by-event execution, a failed forward test and a decision about whether to wait. The most useful result was the failure. All four rules I froze lost money on the next fourteen sessions, even before costs. Two later timing rules look better in hindsight. They still need a new test.

[Research paper](paper/nvda.pdf) · [Strategy and worked examples](STRATEGY.md) · [Run the analysis](REPRODUCIBILITY.md) · [Shadow dashboard](docs/shadow/README.md)

## What counts as a breakout?

I take the highest and lowest of **15 minute-end bid–ask midpoints**, from 09:31 to 09:45 New York time. I look for the first close outside that range by 11:30. The next minute must close beyond the same boundary. A failed confirmation ends the opportunity for the day. I buy an upside break or sell a downside break.

In the institutional version, **five minutes** describes the time available to build the position *after* I decide to enter. The original time exit starts 30 minutes after the first simulated fill. An 80 basis point stop or a 160 basis point target can start liquidation sooner. Selling the position takes time too.

## My professor asked what would happen at 1,000 times the size

From April 1 through November 20, 2026, the small strategy completed 93 trades over 163 sessions. It earned a simulated **$256.30** after $120.56 in costs. Its average entry was just $1,921.60. Multiplying the capital and risk limits by 1,000 raised average entry to $3,151.11. I was still asking the entire order to fit at the best displayed price.

I compared the request with volume observed on Nasdaq after each signal. That is a scale diagnostic using future information, not an execution estimate; the feed covers one venue, not consolidated US trading. My data source was Databento; the underlying market feed was Nasdaq TotalView-ITCH (`XNAS.ITCH`, MBP-1).

![Average position size and base net profit under six execution conventions](results/publication/capacity.png)

*The two one-second simulations change the depth constraint. The event simulations also observe changes between seconds. Each row is a separate replay of the same dates.*

The ten-minute schedule reached **$1.904 million per trade, about 991× the original average**. Yet it earned $169,928, less than the five-minute schedule's $178,070. The extra gross dollars failed to cover the extra cost of trading. The five-minute result could absorb only 8.41 more basis points per round trip. The [aggregate capacity and cost table](results/evidence/capacity_impact.csv) shows that a participation-based stress turned the five-minute result negative. The book cannot tell me how the market would have reacted to my orders.

## Could I tell which trades were worth taking?

I fitted two ridge regressions using twelve observations available at confirmation, including order flow, depth imbalance, volatility and CoreWeave's recent move. One forecast the next 30 minutes' price change and allowed for the historical gap between that move and net returns. The other forecast net returns directly.

On 79 previously examined sessions from August 3 through November 20, gross ridge chose 19 of 55 opportunities. Under a square-root impact assumption it earned $126,666 against $101,268 for the five-minute breakout. Removing November left gross ridge with $2,595. Its estimated advantage was also small relative to the uncertainty in paired daily results.

### Then all four frozen rules lost money

I evaluated the rules on **November 23 through December 11, 2026**. These 14 sessions were new to the frozen comparison when I first scored them. They include 11 confirmed signals. Gross below uses arrival midpoints on simulated inventory. Base net includes the spread, slippage, commissions and short borrow. The two impact columns deduct alternative charges separately. All figures are USD, rounded to the nearest dollar.

| Frozen rule | Trades | Gross | Base net | Square root, Y = 0.5 | Participation, K = 25 |
|:--|--:|--:|--:|--:|--:|
| Five-minute ORB | 11 | −44,794 | −52,683 | −58,666 | −62,531 |
| Ten-minute ORB | 11 | −40,615 | −48,584 | −53,772 | −56,718 |
| Gross ridge | 4 | −27,678 | −30,946 | −33,522 | −34,635 |
| Net ridge | 3 | −20,861 | −22,227 | −23,038 | −23,659 |

Net ridge lost less than the original rule. Both impact-adjusted **relative** differences survived the [nine-test Holm correction](results/evidence/forward_inference.csv). The base difference did not. Every trade either selector took lost money.

## What changed after the break?

Eight of the eleven signals moved against the trade by minute five. Eight original positions eventually hit the stop. Those are different measurements. A markout follows the unrestricted price path even if the position has already closed.

![Signed midpoint changes at six horizons, with pointwise block intervals and the forward median](results/publication/reversal.png)

*The comparison here uses all 120 earlier signals from April through November 20. At 30 minutes the later mean had recovered to +27.8 bp while the median was still −7.3 bp.*

Opening volatility and spreads were higher. I tried vetoing trades when either variable was unusually high. I also fitted a two-state hidden Markov model using only earlier observations and filtered its probabilities as data arrived. Both filters lost money on the combined sample. Recognizing a volatile morning told me little about whether the next break would pay.

## What if I waited instead?

I compared a fixed five-minute wait with a least-squares Monte Carlo policy that estimates the value of entering now versus waiting another minute. Both retain the original protective exits. Both start the 30-minute deadline at confirmation. I added an immediate-entry control with that same clock.

The table uses **93 common sessions from August 3 through December 11**, including the failed 14-session test. Each strategy has a separate simulated account. The **$2.5 million reserve** gives returns a common denominator. The **$2 million ceiling** caps the request at the decision midpoint. The **$25,000 risk budget** scales shares down as volatility rises. It cannot cap the loss on a gap or guarantee enough margin.

| Policy | Trades | Base net (USD) | Daily Sharpe, annualized |
|:--|--:|--:|--:|
| Five-minute ORB, original clock | 66 | 85,915 | 1.37 |
| Ten-minute ORB | 66 | 104,090 | 1.70 |
| Gross ridge | 23 | 108,330 | 2.52 |
| Net ridge | 23 | 84,070 | 2.39 |
| Volatility or spread veto | 43 | −4,832 | −0.11 |
| Hidden Markov veto | 15 | −5,508 | −0.18 |
| Immediate, fixed deadline | 66 | 86,047 | 1.37 |
| Wait five minutes, fixed deadline | 66 | 184,693 | 3.55 |
| LSMC entry only, fixed deadline | 34 | 139,794 | 4.73 |
| Learned exit only, fixed deadline | 66 | −94,922 | −3.00 |
| Cash | 0 | 0 | — |

[Common sample](results/evidence/common.csv) · [Timing comparisons](results/evidence/timing_inference.csv) · [Reconciliation of impact estimates](docs/RESULTS.md)

Waiting five minutes improved base net by $1,062 per session against the original clock. The simultaneous 95% interval ran from **−$339 to +$2,463**. No timing improvement survived adjustment across the 23 comparisons. The learned exit cut positions short and lost money. I kept the hard exits.

I had already seen the November reversals when I asked whether to wait. Fitting each month using only the past prevents one kind of leakage. It cannot make me forget why I asked the question.

## Where the project stands

My [shadow system](docs/shadow/README.md) takes one event at a time. The ORB, fixed wait, LSMC entry, immediate control and cash share observations but maintain independent inventory and accounts. Replaying 93 sessions matched **185,305 simulated child fills** across the trading paths. That checks implementation consistency. No broker received an order.

The historical and streaming studies used different sampling frequencies for lagged volatility. On the same 93 dates, the original ORB's square-root result moved from $42,602 to $43,773. [The reconciliation](results/evidence/impact_bridge.csv) holds fills fixed and explains the difference. The base results above are unaffected.

The next test would use 252 new full sessions. V2 still needs live-feed testing, an independently operated receipt service and approved enrollment. **There is no prospective V2 performance.**

### Read the calculations

The four notebooks run from aggregate tables without market credentials. They follow the questions in order.

1. [How much of a breakout can I trade?](notebooks/01_signal_and_execution.ipynb)
2. [Can the book tell me which trades to take?](notebooks/02_features_and_ridge.ipynb)
3. [What failed on the next fourteen sessions?](notebooks/03_forward_and_regimes.ipynb)
4. [Is waiting worth more than entering now?](notebooks/04_optimal_entry.ipynb)

The [paper source](paper/nvda.tex), [data boundaries](data/README.md) and [publication and data-provenance note](docs/PUBLICATION.md) explain what can be reproduced here. Market records, reconstructable price series, private forecasts, fitted models and trade ledgers stay outside this checkout. Permission to redistribute derived aggregate results is not confirmed by the public vendor terms alone; see the provenance note.
