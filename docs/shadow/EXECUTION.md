# From a breakout to a simulated fill

## Information and strategy clocks

Every equity has one event loop, one current best book and a separate model history. Its identity contains only the venue and raw symbol. Both the recorded and live adapters deliver the same immutable event type. The loop observes exchange time $t_e$, Databento capture time $t_c$, local callback time $t_r$ and local processing time $t_p$. It requires

$$
\max(t_e,t_c)\leq t_r\leq t_p.
$$

A decision uses the processed prefix through its scheduled endpoint. Its actual wall time is recorded separately. Live order submission cannot precede local routing. Quotes received while waiting for a receipt cannot change the earlier decision. For a replay with no local clocks, $t_r=t_p=\max(t_e,t_c)$ in the primary comparison. A separate diagnostic adds 100 ms to availability. Historical logs retain actual rehearsal wall times, which carry no contemporaneous evidentiary value.

The writer advances timers strictly before the next event, accepts observations at tied timestamps, resolves IOC arrivals, samples completed seconds and then routes on eligible book changes. An explicit timer also fires during silence. Once a time is closed, a message cannot revise it. A trade contributes to volume once and cannot refresh an old quote. Executable quotes must be two-sided, positive, uncrossed and at most two seconds old. A reset, unknown side of the book or invalid price removes eligibility.

Let $m_t=(a_t+b_t)/2$. The opening range uses the 15 minute endpoints from 09:31 to 09:45 New York time. Require all 15, with $10^4\log(H/L)\ge10$. On the first minute-end break through $B=H$ or $L$ by 11:30 set $d=+1$ or $-1$ respectively. Confirm at the next endpoint $\tau$ only if $d(m_\tau-B)>0$. Failed confirmation consumes the opportunity. No rule uses an earnings date, a news flag or November-specific information.

For entry time $s$, the size is the smaller of the original scaled risk quantity at confirmation and the then-current midpoint request ceiling. With $\sigma$ the RMS of up to 30 one-minute log returns ending at confirmation, requiring at least ten usable returns,

$$
D=\max(0.008,\sqrt{30}\,\sigma), \qquad
Q=\left\lfloor\min\left(75000,
\frac{10000000}{m_\tau},\frac{25000}{m_\tau D},\frac{2000000}{m_s}\right)\right\rfloor .
$$

Missing risk estimates give zero size. At a hypothetical midpoint of 200 dollars and $D=0.008$, the risk term allows 15,625 shares and the request ceiling allows 10,000. Actual cost can differ from the midpoint request as the price moves. A 2.5 million dollar reference reserve is assigned independently to each path. It is a denominator, with no inference about funding or margin.

## Sequential LSMC

At $t_k=\tau+60k$ seconds for $k=0,\ldots,10$, record elapsed minutes, signed distance to $B$, signed one-minute return, trailing five-minute realized volatility, spread and imbalance. If $A_t$ and $B_t^q$ denote ask and bid quantities, the state is

$$
x_k=\left(k,\ 10^4 d\frac{m_t-B}{m_t},\
10^4 d\left(\frac{m_t}{m_{t-60}}-1\right),\
10^4\sqrt{\sum_{j=t-299}^{t}(\Delta\log m_j)^2},\
10^4\frac{a_t-b_t}{m_t},\
\frac{B_t^q-A_t}{B_t^q+A_t}\right).
$$

The five-minute volatility uses 301 sampled mids. A missing state leads to waiting and, at the last minute, abandonment. The live path never calls the future-markout function. Only post-close processing constructs training labels.

For completed eligible training day $i$, let $G_{ik}$ be the signed midpoint markout in bp to the first 80 bp stop, 160 bp target or signal-time deadline at 30 minutes. The archived regression uses the original ORB's same-day simulated cost **within that historical training label**, shared across the 11 steps. With entry notional $N_i$, midpoint P&L $M_i$ and base net P&L $P_i$,

$$
y_{ik}=G_{ik}-10^4 (M_i-P_i)/N_i .
$$

The old description of a median cost hurdle was inconsistent with the fitted code. No second hurdle is applied. Unusable barrier paths and days without a finite cost are ineligible for training. The proxy cannot recover the exact cost of every hypothetical start. The executed portfolio is scored separately.

At each step fit a ridge prediction $\hat E_k$ of $y_{ik}$ on that step's features. For continuation use the archived backward targets

$$
V_{i,10}=\max(0,y_{i,10}), \qquad
\hat C_k=\operatorname{Ridge}_{10}(x_{ik},V_{i,k+1}), \qquad
V_{ik}=\max(0,y_{ik},\hat C_k(x_{ik})).
$$

Here ridge minimizes residual sum of squares plus $10\lVert\beta\rVert_2^2$, with unpenalized intercept. Median imputation, centering and scaling are fitted separately on eligible training rows. Continuation uses in-training fitted values. This approximation can inherit optimism from the maximization. It estimates a physical-measure trading payoff. There is no risk-neutral pricing claim or guarantee of an optimal policy.

Exercise if $\hat E_k>\max(0,\hat C_k)$. Otherwise wait until minute 10, when continuation is zero and a nonpositive estimate means abandon. For example, 3 bp immediate against 4 bp continuation means wait. An estimate of 2 bp against 1 bp at the next minute means enter. These are arithmetic examples. Every actual estimate, state, action, model ID and prefix digest is journaled before later events.

Models expand once per month, excluding the immediately preceding XNAS session and the current month. At least 60 eligible prior signals are needed. The numeric cache preserves the inputs, days, costs, imputer medians, means, scales, slopes and intercepts. A live fit is recomputed and compared with any stored artifact. The model is isolated by instrument. A future cross-sectional study cannot silently use one ticker's volatility, participation, labels or coefficients for another.

## Parent and child execution

Each policy has its own inventory, order sequence, FIFO lots, credit ledger and cash. Sharing an observed book allows a paired counterfactual comparison. Depleting all policies against the same simulated supply would answer a different portfolio question.

The frozen primary route starts its five-minute entry schedule at $s$. At a routing time $t$, measured in seconds, cumulative release is bounded by

$$
u=\min(1,(t-s+0.5)/300),\qquad
Q_{\rm released}=\left\lfloor Q\left(1-\frac{\sinh(2(1-u))}{\sinh(2)}\right)\right\rfloor .
$$

Further cap release by 5% of eligible observed Nasdaq trade volume since the parent began. At most the unfilled released quantity and 25% of the **executable side** can be submitted. Entries require a spread at most 8 bp. A changed quote after the routing interval permits another try. No child waits for a future quote to fill. The 2 bp marketable limit is measured from the submission touch, with no explicit exchange tick-rounding adjustment in this preserved convention.

At the order's scheduled arrival, reject stale, unavailable or out-of-collar liquidity. For side and price $p$, write $L_p$ for visible size, $D_p$ for prior simulated consumption, and $\Delta R_p$ for newly observed decreases at the same displayed price. The maximum accessible quantity is

$$
D'_p=\max(0,D_p-0.5\times0.25\,\Delta R_p),\qquad
q=\min(q_{\rm order},\lfloor\max(0,0.25L_p-D'_p)\rfloor).
$$

Debit the fill and retain the debt across price revisits. A repeated quote creates no credit. For 100 visible shares consumed up to the 25-share cap, a 40-share decline followed by restoration to 100 releases five additional shares. MBP-1 cannot identify which orders were canceled or replaced. Half-credit is an assumption.

| Execution version | Delivery | Acknowledgment / arrival | Operational cancel |
|---|---|---|---|
| `registered-ioc-1` | Recorded availability in rehearsal, actual delivery in live mode | 500 / 500 ms | 100 ms |
| `delay-stress-1` | Recorded availability plus 100 ms | 600 / 750 ms | 150 ms |

Each clock starts at simulated submission except cancellation, which starts at its request. These acknowledgments are modeled. A child progresses from submitted to acknowledged, filled or partially filled with residual cancellation, rejected, canceled or expired. The stress version spaces retries by 750 ms and uses the same historical fits. Delaying observations can change the breakout itself. Comparing these scenarios combines signal and execution effects.

Entry stops at five minutes, or sooner after an exit trigger. For each filled policy, the first fill's **arrival midpoint** anchors the protective barriers. The original maximum hold starts at the first fill. Delay, LSMC and the immediate control exit at $\tau+1800$ seconds at the latest for the time trigger. A trigger initiates liquidation. Already submitted children may still arrive. Exits use the same latency, collar, side-specific depth and depletion rules, without the entry spread/POV schedule. The inherited router stops new submissions whose arrival would be at or after $\tau+3600$ or the close. A final close safeguard starts 91 seconds before the session ends. Any outstanding inventory or order at the close invalidates the observation.

## Cash, costs and impact

For signed fill $q_j$ and arrival touch $p_j$, adverse slippage gives $f_j=p_j(1+10^{-4}\operatorname{sign}(q_j))$. Cash changes by $-q_j f_j-\max(0.35,0.008|q_j|)$ on a fill. A short lot also incurs 10% annual borrow on its execution notional until covered, on a 365.25-day basis. A canceled residual has no extra fee. Closing inventory must be zero. Gross P&L uses arrival midpoints for attribution only. Spread and slippage are already in execution cash flows. The independent audit recomputes quantities, cash, fees, FIFO borrow and gross less every cost.

For $Y=0.5$, the impact deduction sums over fills in each leg. Let $Q_j$ be that leg's cumulative absolute quantity and $\bar\sigma,\bar V$ the arithmetic means of prior daily realized volatility and venue volume from the last 20 completed sessions, minimum five.

$$
I_Y=0.5\frac{\bar\sigma}{\sqrt{\bar V}}
\sum_{j}m_j(Q_j^{3/2}-Q_{j-1}^{3/2}).
$$

The alternative $K=25$ deduction uses executed leg notionals $N_l$, quantities $Q_l$ and measured volumes $V_l$.

$$
I_K=\frac{25}{10^4}\sum_l N_l\sqrt{Q_l/V_l}.
$$

The inherited stress denominator runs from **signal** to last entry, including the wait for a delayed policy, then from trigger to last exit. This convention can understate the delayed policy's participation during actual accumulation. Zero observed volume for a filled leg makes this diagnostic unavailable. Each overlay is deducted separately from base net P&L. Neither is a causal impact estimate. The feed cannot reveal the market's response to an order that was never sent.
