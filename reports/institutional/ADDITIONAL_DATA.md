# Additional data: prioritized, bounded evidence plan

The existing-data study is complete without further purchases. None of the following was bought or requested through a paid API. Acquisition prices could not be verified from the public dynamic pricing page; dollar estimates are deliberately unavailable. Obtain a written quote or a vendor cost estimate before approval. [Databento pricing](https://databento.com/pricing) and [schema documentation](https://databento.com/docs/schemas/mbp-1) are the starting points, not a promise of a particular license price.

## Priority 1: NVDA Nasdaq depth and replenishment pilot

Request **XNAS.ITCH MBO, raw symbol NVDA**, full UTC daily files for **2026-04-02, 2026-06-01, 2026-08-03, 2026-10-01, 2026-11-05**. These are the first accepted-signal dates in April, June, August, October and November; dates were selected chronologically, not by trade P&L. A five-session pilot is enough to audit the most consequential fill assumptions before considering all 163 dates. Include the initial snapshot, symbology, flags and venue sequence metadata. If full MBO reconstruction is operationally too costly, request **XNAS.ITCH MBP-10 for NVDA on the same dates** as a cheaper modeling pilot, with cost still unverified.

MBO permits an observed order-book reconstruction, cancellation/execution auditing and more defensible identification of displayed replenishment. MBP-10 reveals visible depth beyond the touch and allows a deeper-book sweep stress. Neither reveals hidden liquidity perfectly, actual competing router latency or our counterfactual price impact. Existing CRWV MBO covers another instrument and cannot identify NVDA queue states. The original MBP-1 remains sufficient for the current scenario study; richer NVDA depth is optional for this research version but important before claiming large-order execution accuracy.

## Priority 2: consolidated quotes and trades

For the same five dates, seek **NVDA consolidated NBBO quotes and consolidated trades covering CTA/UTP**, or a licensed set of proprietary venue feeds sufficient to construct synthetic NBBO and consolidated volume. The exact vendor-specific product ID and entitlement must be verified with the vendor; a guessed dataset ID is not supplied. Required fields are bid/ask prices and sizes, trade price/size, exchange/receive timestamps, condition flags and venue identifiers.

This addresses routing opportunities, venue-versus-market participation and whether Nasdaq-only depth is a binding national constraint. One venue's volume cannot be treated as total US market volume. A small matched pilot is sufficient to measure the magnitude of this omission; full-period coverage is optional until it materially changes the conclusions. Acquisition cost is unavailable rather than fabricated.

## Priority 3: broker execution and stock-loan evidence

Obtain a paper/live pilot with **NVDA parent/child order IDs, decision/send/acknowledgment/fill/cancel clocks, quantities, limit prices, route, fills, commissions/exchange charges, and stock-loan locate/borrow terms**. The sample should cover several actual parent sizes and both directions under a predeclared risk limit. A broker/TCA export is the exact dataset required; it is not a Databento schema.

This is essential to calibrate the model's actual impact and timing assumptions. Historical books alone do not reveal which public prints belong to an investor's metaorder. Broker paper fills can still be optimistic; impact requires actual controlled executions, market/participation context and careful identification. No live trading is implemented or authorized by this recommendation. Cost, permissions and risk budget require separate approval.

## Priority 4: genuinely unseen sessions after the extension freeze

Freeze the selected execution contract, risk policy, impact assumptions and source hashes first. Reserve the **next 20 XNAS trading sessions after that final freeze** for prospective NVDA MBP-1 plus a depth pilot where possible. The start/end dates must be generated from the exchange calendar at the actual freeze, rather than pretending old October–November data are new. Do not tune on those sessions. Twenty sessions are a feasibility check, not enough alone to establish stable institutional alpha; expand only under a prespecified protocol.

## Priority 5: broader symbols and longer regimes

Only after the NVDA mechanism and execution model survive validation, consider SMH/QQQ and a small liquidity-stratified stock universe with matching quote/trade/depth coverage. These are optional diversification research inputs, not evidence that the original NVDA rule has more capacity. Earlier CRWV cross-asset failures do not justify purchasing a broad universe without a new hypothesis.

## Adapter design and limits

Signals and risk targeting consume causal decision features; execution consumes timestamped arrival books; fill records feed a separate ledger and cost/impact layer. A richer provider should satisfy those interfaces and preserve event ordering/availability. A new multi-level or order-level fill backend can replace the visible-credit approximation while keeping signals, experiment registry and reporting. The current implementation does not invent deeper levels or a passive queue from MBP-1. Audit each new adapter against the original top-of-book observations and all accounting/timing tests before accepting its results.
