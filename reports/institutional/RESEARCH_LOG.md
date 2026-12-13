# Institutional capacity: research log

## Audit and design, before new outcomes

The existing main branch was clean at audit; the extension uses `research/institutional-capacity` and preserves the original source/configuration/results. The baseline ledger contains 163 scheduled sessions, 93 trades, $256.3026998 net and $120.5573002 modeled spread, slippage, commission and borrow. Actual mean executed entry notional is $1,921.60, rather than exactly $1,900. The configured 75-share cap was never reached in these saved fills (maximum 17). A new independent replay is required before interpreting extension results.

Prior studies rejected short-horizon cross-asset regression, reversal, cointegration, passive CRWV MBO entry and a quote-wait-sensitive continuation result. The prior capacity diagnostic varied $10/$25 risk only. The larger opening-range rule improved minimum-fee amortization but did not establish capacity. None of the reused April–November dates is pristine for this extension.

The local origin still uses the older repository name; the supplied renamed URL was unavailable through the browser. Work proceeds on the identified local repository without changing any remote.

## E01 — Allocation is not deployment

Proportionally increase capital, risk and share/exposure caps across the prespecified 1–1,000 grid, retaining the frozen signal, 25% decision/arrival depth, IOC, stops, target, holding time and costs. Compare desired risk quantity, depth-capped submission and actual fills. Separately change only the denominator for an unchanged-trade allocation benchmark. Hypothesis: displayed depth, not allocated capital, limits actual deployment. All outcomes must include idle/rejected/unresolved sessions.

## E02 — Splitting shifts the capacity bottleneck

Compare causal TWAP/POV and a fixed front-loaded schedule on the same first-breakout signal. Child orders use the same 500ms IOC quotes. Maintain a per-price depletion ledger: unchanged displayed size provides no reusable liquidity, and observed increases replenish only a fraction of the increase. Price revisits retain prior depletion. This one-second conservative projection misses intrasecond refill; it cannot identify actual counterfactual fill probability. Entry stops immediately when an exit is triggered. Entry and liquidation are both partial and risk-controlled. Exit handling never fabricates a closing fill.

Hypothesis: more displayed replenishment permits larger inventory, but minimum fees, delay, incomplete entry and exit risk can consume the edge. Parent-aggregated fee minima are a separate hypothetical contract scenario, not a verified broker offer. A longer 300-second front-loaded variant investigates the fill/delay tradeoff, not a new alpha claim.

## E03 — Impact and uncertainty bound capacity

Apply independently labeled square-root and linear adverse-impact scenarios using only prior-session volume/volatility forecasts. No coefficient can be estimated from these non-executed historical orders. Include a zero-additional-impact reference and Y=0.25/0.5/1. Costs are charged incrementally so fragmentation does not erase concave impact. Impact scenarios do not reconstruct the historical tape or prove market capacity. The first five sessions cannot have a five-day lagged history and remain in no-impact analysis; impact results must identify the available-date subset and compare like with like.

Moving-block confidence intervals include idle sessions and are conditional on the selected historical rule. A positive curve maximum is an exploratory scenario maximum, not independently justified capital allocation. Subsequent hypotheses will be added with their motivations and rejection/advancement decisions.

## Baseline milestone

The fresh 163-session event replay reproduced 93 base trades exactly in quantities and all decision/fill clocks. Maximum absolute trade-net discrepancy versus the archived ledgers was 3.6e-15 dollars. Confirmed net is $256.3026998069 and modeled costs $120.5573001931. The original implementation/configuration hashes match the preserved main-branch files. This verification completed before interpreting the capacity curve or executing parent-order experiments.

The data contain bid/ask prices and quantities, trade size/side/action/flags, exchange and receive times, date-effective instrument identifiers and venue sequences. They expose one displayed level, not ten levels, hidden orders, routing or actual investor executions. The previously purchased CRWV MBO data do not establish NVDA queue states. Raw files are not re-decoded for new execution tests: projected arrival books are cached separately, and all original files remain read-only.

Thirteen new deterministic tests pass for depletion, price revisits, observed refill, zero liquidity, commission minima, impact fragmentation invariance, lagged-history timing, partial fills, unresolved exits, causal order timing, cancellation after a stop, future perturbations and schedule monotonicity. Parent-fee aggregation remains an explicitly hypothetical execution contract scenario; it is not mixed into the original commission model.

## E01 result and next decision

The frozen IOC curve saturates by 10×: 78 trades, about $3,151 mean entry notional and $80.71 pooled net; increasing the nominal capital denominator further changes no executed shares. At 1,000× the filled risk-target fraction is 0.081%. The 2× pooled maximum of $378.91 has a conditional block-bootstrap interval spanning zero. It is an exploratory maximum, not a recommended capital allocation. Larger full-order targets reject a different sample, and quantities can change persistent exit paths; a matched-trade decomposition is required rather than attributing all changes to fees.

## Initial E02/E03 outcomes and adaptive follow-up design

The four parent-order simulations completed all 163 sessions without unresolved inventory. They can deploy much more inventory than the frozen IOC, under the sampled visible-replenishment approximation. At 1,000×, the 300-second front-loaded parent-minimum scenario executes about $1.56m mean entry notional and earns $217k before additional impact, with only 61% target completion. The 180-second 1% POV model executes about $553k and 22% target completion. All conditional pooled no-additional-impact confidence intervals still span zero. These are scenario results, not observed institutional fills or new alpha.

These findings justify four bounded follow-ups, not a new signal search: extend POV to 300 seconds to separate duration from schedule; charge child minima on the same 300-second front-loaded schedule to isolate fee aggregation; haircut accessible displayed depth to 40% of the recorded size (therefore effective 10% participation rather than 25%); and combine that haircut with doubled fees/slippage. Evaluate these at 100×, 500× and 1,000×. No stop, target, confirmation or signal parameter is optimized. These diagnostics were specified after seeing the initial capacity comparison and are explicitly adaptive/exploratory.

Actual venue-volume participation, entry/exit duration, signed post-signal markouts and matched IOC trade membership will be measured to explain the difference. Square-root/linear costs are uncalibrated adverse cash overlays and do not simulate endogenous quote response, permanent impact or strategic liquidity withdrawal. A positive impact-stressed net remains conditional on these limitations.

## E05 — Arrival liquidity versus decision-visible child bounds

The execution audit found a consequential modeling distinction: roughly 41% of fills in the large front-loaded scenario exceed one quarter of the displayed side known at the original child decision, even though every fill respects the later arrival-book/depletion budget. The parent simulator releases a causal parent remainder and assumes partial execution limited by arrival liquidity; this is not the frozen full-order IOC and does not establish that a live child-order router can capture all arriving liquidity.

Retain those preliminary scenarios, and add a conservative adapter imposing both the known two-sided decision-depth bound and the arrival-depth bound, without changing signals or the shared execution engine. Run front-loaded 300-second child-fee and 180-second POV parent-fee variants at 100×, 500× and 1,000×. This is an assumption audit, not a parameter search for higher P&L. Quote records are never modified on disk. These new cases will be the more conservative visible-depth references; the earlier cases remain explicitly conditional arrival-liquidity scenarios.

## Final assumption audit and capital result

The conservative decision-plus-arrival-bounded front-loaded case earns $64,785 on the full 163-session no-additional-impact sample, with about $544,298 mean entry notional and 21.5% target completion at 1,000×. Its Y=.5 square-root overlay earns $45,407 on the common 158-session sample, with mean-daily conditional interval [-$228,$719]. The difference from the more optimistic $210k child-fee front case is economically material. All preliminary scenarios remain in the registry and Git history; none is retrospectively represented as the frozen IOC.

The submitted-share counters are model router requests, not observed exchange messages. Repeated unfilled requests can exceed the unique parent target; they are not extra executed inventory. These simulations do not prove that a broker can attain the partial fills or latency assumptions. Conservative cases additionally bound filled quantity by known decision depth; the stronger remaining requirement is external execution validation, not an invented fill guarantee.

A chronological monthly allocation diagnostic uses sixty strictly prior sessions, joint five-session bootstrap bounds across three fixed scales, and a hypothetical 3% annual allocated-capital hurdle. No monthly decision passes. This is an adaptive, explicitly exploratory capital policy; it is not claimed as a universal optimal rule or an independent holdout test. Production allocation remains unsupported despite positive modeled dollar outcomes.

The completed study contains 52 operational configurations (10 frozen IOC scales, 24 initial parent cases, 12 bounded execution follow-ups, and 6 decision-depth cases), with 416 execution/impact/reference records. The impact coefficients and scenario comparisons are sensitivity calculations, not 416 independent alpha searches. Original negative hypotheses were reviewed but not arbitrarily revived. Additional broad signal search has diminishing value until NVDA depth/replenishment and real execution data can test the dominant modeling uncertainty.
