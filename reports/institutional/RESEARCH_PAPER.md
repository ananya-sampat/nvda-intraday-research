# From Retail Backtest to Institutional Capacity: NVDA Opening-Range Execution, Impact and Capital

## Abstract

This study asks whether a selected intraday signal can support one thousand times its original allocation. An exact event replay reproduces **163 sessions, 93 trades, $256.30 net and $120.56 modeled transaction costs** over April 1–November 20, 2026. The unchanged full-order IOC strategy does not scale: at 1,000× nominal capital it executes only **$3,151 mean entry notional**, completes **0.081%** of risk-target quantity and earns **$80.71**. Parent-order simulations execute materially more but change the execution policy and trade sample. A stricter front-loaded reference, bounded by both decision-visible and arrival-visible depth, executes **$544,298 mean entry notional** and earns **$64,785** before additional impact on 163 sessions. With an uncalibrated square-root coefficient Y=0.5, it earns **$45,407 on the common 158-session impact sample**. Its conditional 95% interval for mean daily net is **[$-228, $719]**, spanning zero. These are cash-flow scenarios using a sampled one-level venue book, not observed institutional fills or independently established strategy capacity. The central finding is that a dollar-risk multiplier is not a deployment multiplier; accessible replenishment, timing, partial liquidation, statistical uncertainty and the economic cost of reserved capital are separate constraints.

## 1. Research motivation and preservation

The professor's 1,000× question changes the research problem from finding a positive small-account backtest to determining whether a signal can be converted into an economically useful inventory path. A naive multiplication assumes identical fills, trade membership, execution speed and average costs. None is automatic. We distinguish a frozen-strategy capacity test, alternative execution policies, uncalibrated impact scenarios and a capital-allocation assessment.

The extension is isolated on `research/institutional-capacity`. The starting main commit and original tracked-file hashes are in `configs/institutional/original_freeze.json`. The original signal, backtest engine, configuration, published results and notebooks are preserved. Only a new README section and Git exclusion rules are appended. The local origin retains the earlier repository name; no remote configuration was changed, no push or merge occurred and no paid data call was made.

The original 15-minute rule uses **09:31–09:45 minute-end midpoints**, not conventional trade OHLC. A first breakout by minute 120 requires acceptance at the next minute; failed acceptance abandons the session. The $25 risk budget, 75-share/$10,000 caps, 80bp stop, 160bp target, 30-minute horizon and 500ms IOC remain authoritative. Risk and exposure caps scale proportionally only in the isolated capacity experiments. The inherited session liquidation trigger is 91 seconds before close and is not silently changed.

## 2. Data, coverage and baseline audit

Purchased Databento **XNAS.ITCH MBP-1** files contain venue BBO prices/quantities, exchange and capture timestamps, actions, flags, sizes, instrument identifiers and venue sequences. Normalized Parquet preserves those fields. Existing causal one-second features contain traded venue volume and volatility. Availability is the later of exchange and capture time, maximum quote age is two seconds, and arrival quotes use backward as-of matching. Invalidations are retained; the model never waits for a favorable future quote. [Databento's MBP-1 specification](https://databento.com/docs/schemas/mbp-1) describes a one-level event schema, not hidden liquidity or a consolidated national book.

The sample includes all **163 expected sessions**: 126 April–September and 37 October–November through November 20. These are reused development and diagnostic histories, not pristine holdouts. Earlier symbol-resolution warnings remain in the inherited provenance and are not interpreted as fabricated price observations. Original raw and processed inputs are read-only links. New projected arrival-book caches are private, licensed derivatives.

Fresh scale-one replay matches all 93 archived trade memberships, quantities, directions and decision/fill timestamps. Maximum trade-net discrepancy is below 4e-15 dollars. Mean executed entry notional is **$1,921.60**, mean quantity **9.29 shares**, maximum **17 shares**. The 75-share configured limit was therefore not binding in actual original fills. Midpoint-reference gross is $376.86; quoted execution gross is $321.89; spread is $19.25, adverse slippage $35.72, fees $65.10 and borrow $0.49. The reconciliation is gross minus these costs equals $256.30 net; midpoint gross is not a fill assumption.

Earlier cross-stock regressions, reversal, cointegration, passive CRWV MBO and quote-wait-sensitive continuation were reviewed. Increasing size does not itself repair their weak gross signal or unfavorable crossing economics. Their failure records are preserved. We do not reintroduce them without a new capacity mechanism; this extension instead isolates the selected signal's execution bottlenecks.

## 3. Mathematical capacity and risk target

```math
Q_s=\left\lfloor\min\left(75s,\frac{10000s}{m_t},\frac{25s}{m_t\max(0.008,\widehat\sigma_t\sqrt{30})}\right)\right\rfloor.
```

For scale s, signal midpoint m and trailing RMS minute return sigma, the uncapped target is the floor of the minimum of 75s shares, 10,000s/m shares, and 25s divided by m times max(0.008, sigma times sqrt(30)). The frozen model further limits submitted quantity to 25% of the smaller displayed decision side and requires the entire quantity to fit within 25% of arrival-side depth. A failed full-size arrival admission is not replaced by a later favorable entry.

The sizing rule implies a nominal risk-derived notional ceiling of **25s/0.008 = 3,125s dollars**, before volatility or liquidity. Thus $25m allocated does not imply $25m deployed, even with infinite execution capacity: at 1,000× the risk-derived reference ceiling is about $3.125m at the initial mark. Price changes, partial entry and fees make this a sizing identity, not a guaranteed loss cap or a funding requirement.

Desired risk quantity, decision-capped quantity, submitted attempts, unique parent target released, executed entry shares, unfilled target and liquidated shares are distinct. Submitted child-share attempts can exceed a unique parent target because unfilled shares are retried; they are not counted as extra executed inventory. Completion is quantity-weighted executed shares divided by desired shares across signal days, including rejected parents. Liquidation completion is separate.

## 4. Frozen IOC results and the binding constraint

| scale | trades | net_pnl | mean_entry_notional | quantity_completion | net_return | mean_daily_ci_low | mean_daily_ci_high |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 93 | 256.303 | 1,921.598 | 0.607 | 0.010 | -0.193 | 2.717 |
| 2 | 85 | 378.908 | 2,787.483 | 0.398 | 0.00757816 | -0.517 | 4.159 |
| 5 | 78 | 97.176 | 3,126.048 | 0.162 | 0.000777406 | -2.642 | 2.560 |
| 10 | 78 | 80.706 | 3,151.107 | 0.081 | 0.000322826 | -2.705 | 2.459 |
| 25 | 78 | 80.706 | 3,151.107 | 0.032 | 0.00012913 | -2.705 | 2.459 |
| 50 | 78 | 80.706 | 3,151.107 | 0.016 | 6.45652e-05 | -2.705 | 2.459 |
| 100 | 78 | 80.706 | 3,151.107 | 0.00809954 | 3.22826e-05 | -2.705 | 2.459 |
| 250 | 78 | 80.706 | 3,151.107 | 0.00323898 | 1.2913e-05 | -2.705 | 2.459 |
| 500 | 78 | 80.706 | 3,151.107 | 0.00161939 | 6.45652e-06 | -2.705 | 2.459 |
| 1000 | 78 | 80.706 | 3,151.107 | 0.000809665 | 3.22826e-06 | -2.705 | 2.459 |

![Frozen IOC curve](../../results/institutional/figures/01_frozen_ioc_capacity.png)

*Figure 1. Changing allocated capital eventually changes no actual inventory. Conditional intervals refer to mean daily dollars, including idle sessions.*

At and beyond 10× the same 78 trades and dollar P&L recur; nominal capital can rise from $250,000 to $25m without increasing executed notional. Here `net_return` and quantity completion are decimal fractions; intervals are daily USD. The median analytical decision-depth saturation threshold is 1.24×, the 95th percentile 4.70× and maximum 10.56× across the 120 accepted signals. The apparent pooled 2× improvement is not a monotone scalable edge. The matched-trade decomposition in `ioc_decomposition.csv` separates size/fee changes, persistent exit-path differences and lost/new trade membership. Analytic decision saturation thresholds explain where the displayed cap replaces the risk target; arrival depth can reject the resulting full order.

Holding trades fixed and changing only capital produces the allocation-only benchmark: at $25m, the original $256.30 is roughly 0.0010% of allocated capital. Multiplying the original P&L by 1,000 is arithmetic, not an executable result.

![Deployment and completion](../../results/institutional/figures/02_deployment_completion.png)

*Figure 2. Allocated capital, mean entry notional and completed target quantity describe different parts of the capacity problem.*

## 5. Parent execution and the liquidity-information boundary

We test causal TWAP, 1% venue-POV and a front-loaded schedule. TWAP releases cumulative target in proportion to elapsed entry-window time. POV releases no more than 0.01 times the volume observed since the parent signal, excluding future realized volume. The front-loaded schedule releases fraction 1 - sinh(2(1-u))/sinh(2), with u elapsed fraction of the window. It is inspired by the inventory-risk/temporary-impact tradeoff in [Almgren and Chriss](https://www.risk.net/ja/node/2161150), but the dimensionless curvature 2 is an illustrative fixed schedule, not an empirically calibrated optimum. There is no fitted future volume profile or forecast alpha model.

All children use 500ms arrival, crossed venue bid/ask, 1bp adverse slippage, freshness limits and per-price liquidity depletion. The simulator remembers consumed credit by side and price, including price revisits. Unchanged displayed quotes do not refill capacity. An observed positive size increase replenishes only the specified fraction; decreases do not replenish. This conservative endpoint rule misses intrasecond refill, while counterfactual consumption still cannot model how other participants would react to our orders.

The initial parent cases release a causal remainder and permit partial fills against the arrival book. Importantly, arrival size can exceed decision size: that is a different execution assumption from the original full-order IOC. The diagnostic audit quantifies this distinction rather than concealing it. The more conservative decision-bounded references also cap usable arrival depth by the smaller two-sided book known at each child decision, so no fill can exceed that known quantity. This remains an idealized partial router, not a queue or matching-engine reconstruction.

Entry is permanently canceled on any stop, target, timeout or session liquidation. The first actual fill sets the reference midpoint and holding clock; thresholds remain 80/160bp and 1,800 seconds. Entry windows of 180/300 seconds are explicit new execution policies. Both entry and exit can be partial, and exits retry until flat. The shared cash ledger tracks signed inventory, commissions and FIFO short borrowing at the original 10% annual assumption. No unresolved position is marked as a realized profit; such a scenario is invalid for reported net performance.

Two fee conventions are deliberately separate. The benchmark charges max($0.008 per share,$0.35 per child order). Parent-minimum aggregation charges the per-share rate but applies the minimum once per parent leg, an unverified negotiated-contract scenario. The matched POV pair isolates this fee effect. The original study's costs are not retroactively changed.

## 6. Parent results, adaptive diagnostics and economic mechanism

| method | trades | net_pnl | mean_entry_notional | quantity_completion | mean_daily_ci_low | mean_daily_ci_high |
| --- | --- | --- | --- | --- | --- | --- |
| front300_childfees | 120 | 210,435.934 | 1,558,080.734 | 0.611 | -256.384 | 2,408.041 |
| front300_childfees_decisionbound | 120 | 64,785.021 | 544,297.803 | 0.215 | -109.780 | 779.925 |
| front300_childfees_depth10 | 120 | 105,138.321 | 688,394.236 | 0.271 | -205.191 | 1,329.196 |
| front300_childfees_depth10_double | 120 | 71,612.889 | 688,398.136 | 0.271 | -408.391 | 1,113.341 |
| front300_parentfees | 120 | 217,164.782 | 1,558,080.734 | 0.611 | -217.201 | 2,450.129 |
| pov180_childfees | 120 | 96,580.981 | 553,499.599 | 0.219 | -183.040 | 1,212.700 |
| pov180_parentfees | 120 | 101,452.751 | 553,499.599 | 0.219 | -153.787 | 1,240.333 |
| pov180_parentfees_decisionbound | 120 | 50,330.782 | 319,075.454 | 0.126 | -22.560 | 568.179 |
| pov300_parentfees | 120 | 143,798.985 | 859,877.752 | 0.340 | -236.894 | 1,688.299 |
| twap180_childfees | 120 | 159,613.612 | 1,033,795.182 | 0.407 | -158.512 | 1,853.251 |

![Parent capacity](../../results/institutional/figures/03_parent_capacity.png)

*Figure 3. No-additional-impact cash-flow scenarios using the same original signal; they are not the frozen IOC scaled up.*

The initial 300-second parent-minimum case earns $217,165 and reaches $1.56m mean entry notional at 1,000×, but completes only 61% of risk-target shares. The 180-second child-fee POV case reaches about $553k and 22% completion. Allowing more time and non-POV liquidity access raises completion, while changing which price path the parent accumulates. The improvement is not simply minimum-fee amortization.

Subsequent diagnostics were motivated by these differences: 300-second POV isolates the time window; front-loaded child fees isolate the hypothetical parent contract; an accessible-depth haircut to 40% of recorded depth gives effective 10% rather than 25% participation; doubled fees/slippage stress that case. Finally, known-decision-depth bounds address the information-set distinction. All adaptive cases and unsuccessful outcomes remain in the registry. There is no post-hoc optimization of the signal, stop, target or confirmation.

The stricter front-loaded result is **$64,785** on **120** completed parents, mean entry notional **$544,298**, quantity completion **21.5%**. The reduced-access doubled-cost front case earns **$71,613** before additional impact, with **$688,398** mean entry notional. Positive figures remain model-conditional and small relative to the nominal $25m reservation.

![Execution participation](../../results/institutional/figures/07_execution_participation.png)

*Figure 4. Historical venue volume is not consolidated market volume; exit urgency can imply substantially higher participation than the entry POV cap.*

## 7. Impact, costs and implementation shortfall

For each parent leg, use average adverse impact I(Q)=Y sigma (Q/V)^p, with p=1/2 or 1. Y is a scenario coefficient in [0,0.25,0.5,1], not an estimate from these data. The cumulative dollar-cost functional is m Y sigma Q^(1+p)/V^p. Each child pays the incremental change in that functional at its current midpoint. At a constant price, fragments telescope to the same parent cost; slicing cannot erase concave impact. Entry and liquidation are charged separately. The convention describes average execution cost, not an assertion that peak impact equals average impact.

```math
\Delta C_i=\frac{m_iY\widehat\sigma}{\widehat V^p}\left[(Q_{i-1}+q_i)^{1+p}-Q_{i-1}^{1+p}\right],\quad p\in\{1/2,1\}.
```

Only prior-session 20-day mean venue volume and realized volatility enter these scenarios, with a five-observation minimum. The first five dates remain in no-added-impact analysis but cannot support a lagged-volume forecast. All added-impact comparisons, including their zero-impact reference, therefore use the **same 158 sessions**. Mixing 163-date zero-impact P&L with a 158-date stressed figure would conflate dates and costs.

Impact theory motivates concavity but does not identify a universal coefficient or guarantee the square-root form at these durations and participation rates. [Jaisson](https://arxiv.org/abs/1402.1288) derives concave impact under order-flow assumptions; [Farmer et al.](https://arxiv.org/abs/1102.5457) and [Mastromatteo et al.](https://arxiv.org/abs/1311.6262) discuss efficiency and liquidity mechanisms. Here there are no observed investor metaorders, so linear versus square-root curves are sensitivity models, not empirical model selection. The overlays alter cash costs, not the historical book, stop path or other traders' behavior; they do not identify permanent impact or resilience. Stressed intraday drawdown is left unavailable rather than reusing an unstressed mark path as if it were impact-aware.

![Impact scenarios](../../results/institutional/figures/04_impact_scenarios.png)

*Figure 5. Same-date scenario costs, not alternative forecasts. Coefficients above this grid or endogenous liquidity withdrawal remain possible.*

![Cost attribution](../../results/institutional/figures/05_cost_attribution.png)

*Figure 6. Spread, slippage, commissions, borrow and impact reconcile to net. Quoted execution gross already subtracts spread/slippage; impact-adjusted gross subtracts additional impact. Costs must not be deducted twice.*

The fixed-clock shortfall benchmark values desired risk shares at the signal midpoint and a midpoint 1,800 seconds later. Opportunity cost is unfilled shares times that signed midpoint move; delay/path shortfall is the corresponding filled-share benchmark less actual midpoint-reference gross. Total shortfall equals these components plus modeled execution costs. This identity reconciles exactly, but the benchmark is **not a foregone executable strategy**: it deliberately omits the original stop/target path and can assign negative opportunity cost when non-execution avoided a loss.

A secondary fee repricing uses the publicly displayed [IBKR tier-one US stock commission](https://portal.interactivebrokers.com/en/pricing/commissions-stocks.php), $0.0035/share with $0.35 minimum, plus separately labeled zero/$0.003 venue-fee illustrations. Public commission is not an all-in institutional quote, and rebates, routing, regulatory charges, monthly tiers and actual account terms are unverified. The parent-minimum experiment is not represented as that public schedule.

## 8. Chronological stability, uncertainty and capital allocation

April–July is historical development, August–September reused diagnostic validation, and October–November later reused history. All results are saved jointly, separately by April–September/October–November, monthly, by direction, and by lagged liquidity/volatility regimes. Regime thresholds are training-period medians and are held fixed for later dates; no future realized volume is used in schedule decisions. This is causal construction, not proof of an untouched evaluation sample.

| period | sessions | trades | net_pnl | daily_sharpe | mean_daily_ci_low | mean_daily_ci_high |
| --- | --- | --- | --- | --- | --- | --- |
| all | 163 | 120 | 64,785.021 | 1.811 | -109.780 | 779.925 |
| apr_sep | 126 | 97 | 29,472.316 | 1.135 | -205.439 | 702.797 |
| oct_nov | 37 | 23 | 35,312.705 | 3.668 | -309.892 | 2,087.867 |

For the conservative reference, excluding the five largest winning parents leaves **$5,156** net; those parents account for **28.2%** of all winning-parent P&L. This is a deletion sensitivity only; no actual reported return excludes those outcomes. `concentration.csv` retains the same diagnostic for every operating case.

![Period comparison](../../results/institutional/figures/06_period_comparison.png)

*Figure 7. Reused periods have different lengths; aggregate dollars alone do not establish stable expected returns.*

A five-session moving-block bootstrap with 2,000 replications and deterministic seed retains idle sessions. Confidence intervals describe mean daily net conditional on a selected rule, policy and cost model. **The positive modeled maxima do not have a positive pooled lower confidence bound.** There are 416 recorded execution/scenario configurations, including common-sample cost overlays; these are not 416 independent alpha hypotheses. The earlier search history adds further selection uncertainty. No lowest-p-value or highest-Sharpe configuration is promoted as confirmatory evidence.

![Statistical uncertainty](../../results/institutional/figures/08_uncertainty.png)

*Figure 8. Conditional intervals span zero even when dollar point estimates appear substantial. More allocated capital cannot create more independent observations.*

Operational capacity, positive point-estimate capacity, dollar-optimal allocation, Sharpe-optimal allocation and statistically justified allocation answer different questions. The `capital_frontier.csv` table reports the largest tested scale with at least 90% quantity completion, the largest tested positive point estimate and the observed grid maxima. The 90% convention is a research diagnostic, not an optimized threshold. A profitable point at 1,000× is not an estimate of the maximum profitable scale beyond the tested domain.

Capital allocation need not scale proportionally with trade risk. Full-funding requirements, margin, overnight funding and locate availability are not inferred from mean notional. We report observed peak/mean/time-weighted deployment and return divided by mean entry notional, but the latter is a repeated-trade dollar-efficiency ratio, **not a NAV return or a verified funding requirement**. Freed intraday capital may support other strategies; no such portfolio is fabricated here.

![Capital hurdle](../../results/institutional/figures/10_capital_hurdle.png)

*Figure 9. A hypothetical 3% annual hurdle on $25m reserved for 163 sessions is about $485k. This comparison is separate from the execution-cost ledger and is not a current risk-free-rate claim.*

The most favorable no-added-impact point on this tested grid is Front 300s / parent minimum at 1000×, **$217,165**. Its status is a model maximum on reused history, not a recommended allocation. Until independently new evidence and execution calibration exist, the supported **production allocation is zero**; this does not assert that all possible future institutional execution is unprofitable. It distinguishes insufficient evidence from a mathematically impossible market size.

### Chronological allocation diagnostic

A separate adaptive diagnostic freezes a conservative front schedule and Y=.5, then reconsiders capital only at month starts. It requires 60 strictly prior sessions, computes simultaneous one-sided 95% lower mean bounds across scales 100/500/1,000 using joint five-session blocks, and allocates the smallest scale exceeding a hypothetical 3% annual capital hurdle. This corrects scale selection within that gate, not the entire research program. **No month passes the gate; it allocates zero sessions and earns zero trading P&L.** Cash is a policy decision, not an imputed zero stock return. The monthly lower bounds and choices are saved in `allocation_decisions.csv`; this result is an exploratory uncertainty diagnostic, not proof that any universal threshold is optimal.

## 9. Limitations and further evidence

The one-level venue feed cannot reveal deeper liquidity, hidden orders, consolidated routing, our queue position or causal price response to our own order. Positive observed depth differences are not guaranteed accessible replenishment. One-second projection misses intrasecond supply and races; the original per-event arrival reference does not solve that counterfactual. Accessible-depth haircuts and known-book bounds expose sensitivity, but no combination validates a real router. Short borrow remains a modeled 10% rate without locates or stock-loan capacity evidence.

Entry cancellation, partial exits, FIFO borrow and child/parent fees are explicit. All tested scenarios finish flat; an unresolved scenario would invalidate its net results, not be dropped. Intraday marked risk uses sampled quotes and, for parents, does not accrue uncharged borrow between exit fills; it is an observable mark diagnostic, not a complete stressed liquidation risk measure. Spread and adverse slippage are retained even when a separate impact overlay is applied; the overlay is defined as additional adverse cost, not a claim that the original slippage is impact-free in reality.

The next useful evidence is a small NVDA MBO/MBP-10 pilot to validate the replenishment/deeper-depth assumptions, consolidated quotes/trades for routing/participation, broker parent-child execution/TCA for impact and locate costs, and genuinely future sessions after a new freeze. The prioritized exact pilot and data questions are in `ADDITIONAL_DATA.md`. Nothing was purchased or requested through a paid API.

## 10. Conclusions

The frozen IOC cannot produce a 1,000× executed strategy merely by multiplying account parameters. It reaches a small displayed-liquidity ceiling, changes its admitted trade sample and leaves nearly all nominal capital unused. Parent execution can produce economically larger inventory and positive modeled dollar P&L; the outcome depends on available replenishment, execution timing, decision/arrival information and costs. Conservative visible-depth references and impact overlays improve the credibility of the comparison but cannot establish actual institutional capacity from MBP-1 alone.

The original alpha remains selected on short, repeatedly examined history. Conditional uncertainty spans zero, and reserving $25m is economically different from deploying a fraction of it for minutes. The useful result is a reproducible capacity framework and a set of testable execution mechanisms, not a proof that 1,000× profits are attainable.

## References and reproducibility

Primary sources are linked where used: Databento MBP-1 specification; Almgren and Chriss, *Optimal Execution of Portfolio Transactions*; Jaisson, *Market Impact as Anticipation of Order Flow Imbalance*; Farmer et al., *How Efficiency Shapes Market Impact*; Mastromatteo et al., *Agent-Based Models for Latent Liquidity and Concave Price Impact*; and the IBKR public commission schedule. Original strategy-selection and negative-result references remain in the preserved original reports.

Run `python scripts/run_institutional_capacity.py --workers 2` from the repository after installing `requirements-final.txt` and the editable package. No API key is needed for supplied files. Checkpoints refuse source/configuration mismatches. Expensive raw preparation remains outside notebooks; the three new notebooks read saved aggregate artifacts and figures. Licensed raw events, per-order fills and projected quote caches remain Git-ignored. The original pipeline remains independently executable. See `REPRODUCIBILITY.md`, `RESEARCH_LOG.md` and `results/institutional/validation.json` for commands, decisions, commits and checks.
