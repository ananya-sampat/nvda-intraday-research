# From a confirmed break to a flat position

The strategies share a direction rule. They differ in whether they accept an opportunity, when they start an order and which clock governs the time exit. A **basis point** (bp) is 0.01%. All dollar amounts are USD. A simulation uses a separate copy of liquidity and cash for each policy.

## One opportunity per date

I observe the Nasdaq best bid $b_t$ and ask $a_t$ that have arrived by a decision time. The midpoint is $m_t=(a_t+b_t)/2$. A usable quote is positive, two-sided, uncrossed and at most two seconds old. A trade print alone cannot refresh it.

1. Take **all 15** minute-end midpoints at 09:31, …, 09:45 New York time. Let $H$ and $L$ be their maximum and minimum. Reject an incomplete range or one narrower than $10^4\log(H/L)=10$ bp.
2. From 09:46 through 11:30 find the first strict break above $H$ or below $L$. Set direction $d$ to $+1$ or $-1$ and boundary $B$ to $H$ or $L$, respectively.
3. At the next minute endpoint $\tau$, require $d(m_\tau-B)>0$. A missing or failed confirmation ends the opportunity. I never scan the rest of the day for a replacement.

| Policy | Decision to start buying or selling | Latest ordinary time trigger |
|:--|:--|:--|
| Original institutional ORB | Immediately on confirmation | First fill + 30 minutes |
| Gross and net ridge | Immediately, only if the score passes | First fill + 30 minutes |
| Five-minute delay | Start at $\tau+5$ minutes | Confirmation + 30 minutes |
| Entry-only LSMC | First exercise decision from minute 0 to 10 | Confirmation + 30 minutes |
| Immediate control | Immediately on confirmation | Confirmation + 30 minutes |
| Cash | Never | None |

A five-minute **parent** means up to five minutes of accumulation, so the delayed strategy can still be entering ten minutes after confirmation. The ten-minute historical reference starts immediately and extends accumulation to ten minutes. Ridge and the ten-minute reference belong to the four-rule forward evaluation. The [V2 shadow comparison](docs/shadow/PROTOCOL.md) tracks the original five-minute rule, fixed delay, entry-only LSMC, the immediate control and cash.

## Size the request, then trade what the book permits

The [small strategy](configs/final_strategy.json) used 25,000 of capital, 25 of sizing risk, 75 shares and 10,000 of exposure as limits. Its immediate-or-cancel (IOC) check required the order to fit in the available book. The mechanical 1,000× experiment scaled financial limits while keeping the depth fraction fixed.

For the later institutional policies, let $\sigma_1$ be the root mean square of up to 30 one-minute log changes through confirmation, requiring at least ten usable changes. I keep the risk quantity from confirmation and check a separate request ceiling at the actual start $s$.

$$
D=\max(0.008,\sqrt{30}\,\sigma_1),\qquad
Q=\left\lfloor\min\left(75{,}000,\frac{10^7}{m_\tau},
\frac{25{,}000}{m_\tau D},\frac{2{,}000{,}000}{m_s}\right)\right\rfloor .
$$

With no risk estimate I request zero. **2.5 million** is a reserve assigned to each path for comparison. **2 million** caps the request valued at the start midpoint. Executed notional and marked exposure can move above or below this amount. **25,000** controls sizing, equal to 1% of the reserve. Gaps and liquidation delays can take a realized loss beyond that amount. The [aggregate capacity results](results/evidence/capacity.csv) are separate from the size calculation. There is no broker margin estimate.

### How the order reaches the book

For the five-minute order the cumulative release fraction is

$$
F(u)=1-\frac{\sinh(2(1-u))}{\sinh(2)},\qquad
u=\min\{1,(t-s+0.5)/300\},
$$

with elapsed time in seconds. This front-loads the request. At a decision I use only the released shares still needed, capped by 5% of eligible venue volume already observed since the start, net of entry fills. The entry spread must be at most 8 bp. I submit against at most 25% of the displayed ask for a buy or bid for a sell.

At **500 ms** the child encounters the then-available book. Reject unavailable, stale or out-of-collar liquidity. The 2 bp adverse collar is measured from the touch at submission, before slippage. Fill only the accessible shares and cancel the rest. A retry needs an eligible update. Each side and price carries a record of prior consumption across price revisits. A repeated quote gives no new credit. In the reference assumption a same-price decline of 40 shares restores $0.5\times0.25\times40=5$ shares of credit. Order identities are unobservable in MBP-1. This is one model of replenishment.

### Exits and cash

The first fill's **arrival midpoint** anchors the 80 bp stop and 160 bp target. One-second marks trigger exits. A trigger stops new entry submissions, though a child already in flight may still arrive. Unwinding uses the latency, collar and depth checks without the entry participation schedule. The time trigger starts liquidation. It cannot guarantee the final price or instant completion. A close safeguard begins 91 seconds before the close in V2. Any unclosed inventory or outstanding order at the close invalidates the observation.

For signed shares $q_j$ and executable arrival touch $p_j$, the simulated cash price is $f_j=p_j(1+10^{-4}\operatorname{sign}q_j)$. On each filled child,

$$
\Delta C_j=-q_j f_j-\max(0.35,0.008\lvert q_j\rvert).
$$

Shorts incur annualized 10% borrow until cover on FIFO lots, using a 365.25-day year. Institutional midpoint gross is $-\sum_j q_jm_j$ on flat round trips. Executed prices already include spread crossing and adverse slippage. Deducting them again would double-count costs.

### A worked order fragment

These numbers are illustrative. Suppose the opening range is 199.40 to 199.90. A break at 199.96 confirms one minute later at 200.00. With $D=0.01$ the risk term allows 12,500 shares. The immediate policy requests 10,000. Suppose release and observed volume allow at least 100 shares, and the ask displays 400. The side limit permits 100. At arrival the ask is still 200.01 and within the collar. The cash price including slippage is 200.030001.

Suppose no more entry is possible. When the time exit arrives, the bid is 200.81 with enough accessible depth. The simulated sell price is 200.789919. These two fills generate $100(200.789919-200.030001)=75.9918$ before commissions and $75.9918-2(0.80)=74.3918$ after them. Neither an impact overlay nor short borrow enters this long example.

## Ridge selects, LSMC waits

### Two ways to forecast the same trade

The twelve features cover breakout strength, range width, projected volatility, spread, relative volume, order-flow imbalance, same-price replenishment, signed prints, microprice displacement, confirmation velocity, CRWV momentum and the overnight gap. The [feature definitions and limits](reports/alpha/FEATURES.md) explain the construction. Trade direction in the pressure feature comes from comparing prints with earlier quotes. It is an estimate. CRWV is an input, never a leg of these trades.

At a new month use eligible earlier sessions, exclude the immediately preceding session, impute training medians and standardize on that fold. With at least 30 paired training outcomes, [ridge](src/ai_hft/alpha/evaluation.py) fits

$$
\min_{\alpha,\beta}\sum_i(y_i-\alpha-x_i^\top\beta)^2+20\lVert\beta\rVert_2^2.
$$

Let $R=10^4d(m_{\tau+1800}/m_\tau-1)$ be the 30-minute markout and $Z$ the actual simulated net basis points on entry notional after the earlier square-root charge. Gross ridge uses $\widehat R-\overline{(R-Z)}_{\rm train}$. The gap includes the different exit path as well as costs. Net ridge uses $\widehat Z$. Submit only if the score exceeds $0.1\,\mathrm{rv30}$, where $\mathrm{rv30}=10^4\sqrt{30}\,\sigma_1$. A direction forecast by itself cannot justify a trade.

### A stopping decision in real time

At $k=0,\ldots,10$ minutes after confirmation observe elapsed minutes, signed distance from the boundary, signed last-minute return, five-minute volatility from second marks, spread and bid–ask size imbalance. A separate fit at each step makes the time coordinate constant within that fit. I use monthly expanding training, one session of embargo, at least 60 eligible training signals, training-only median imputation and standardization, and ridge penalty 10.

For each completed training day let $Y_k$ be the signed barrier-or-deadline midpoint return from step $k$ less **that day's** original ORB base costs per entry dollar, in bp. This proxy uses the same daily cost for each hypothetical start. The older median-hurdle description was inaccurate. The [V2 specification](configs/shadow/v2.json) records the implemented convention. No cost realized today can enter today's state.

The [backward fits](src/ai_hft/optimal_stopping.py) estimate immediate value $\widehat E_k$ from $Y_k$. Starting with $V_{10}=\max(0,Y_{10})$, regress $V_{k+1}$ on $x_k$ for continuation $\widehat C_k$ and propagate

$$
V_k=\max\{0,Y_k,\widehat C_k(x_k)\}.
$$

This is an approximation. Using realized training rewards and in-sample fitted continuation inside a maximum can be optimistic. The online action uses only predictions. Enter if $\widehat E_k>\max(0,\widehat C_k)$. Otherwise wait. At minute ten continuation is zero, so abandon a nonpositive opportunity. A missing state also waits until expiry.

**Example.** At confirmation, estimated entry of 3 bp versus continuation of 4 bp means wait. At minute one, 2 bp versus 1 bp means enter. On a different path with no earlier exercise and a terminal value of −2 bp, abandon and hold cash. “Enter” starts the router. There is no guaranteed execution at the decision midpoint.

The analogy to a Bermudan option is the discrete exercise calendar and backward regression. Here I am estimating a trading reward under the physical distribution of returns with costs and limited liquidity. There is no replicating portfolio, risk-neutral measure or arbitrage-free option price.

## Impact and rejected alternatives

I run two separate stresses. The square-root scenario uses $Y=0.5$, lagged volatility and lagged Nasdaq volume, applied incrementally to cumulative quantity per leg. The participation scenario deducts $25\sqrt{Q/V}$ bp on each leg's notional. Its entry-volume denominator starts at confirmation even for a delayed policy, making this stress potentially lenient on the delay. See [exact formulas](docs/shadow/EXECUTION.md) and the [sampling reconciliation](docs/RESULTS.md).

A 75th-percentile volatility or spread veto and a two-state Gaussian hidden Markov filter both removed winners and lost money on the reused sample. The hidden state was weakly associated with subsequent returns. A separate exit regression called for liquidation on a negative predicted five-minute continuation from eligible minute checks between five and 29. It shortened exposure and lost 94,922 dollars on the fixed-deadline comparison. The [timing study](notebooks/04_optimal_entry.ipynb) therefore leaves this policy out of the proposed prospective comparison. None of the remaining policies has an independently established trading edge.
