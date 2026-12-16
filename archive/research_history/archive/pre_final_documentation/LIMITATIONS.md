# Limitations

- Nasdaq TotalView-ITCH observes Nasdaq liquidity and trading. Quotes are venue
  BBO. Consolidated prices, routing, other-venue liquidity and consolidated
  market controls require a separate source with independent timestamps.
- MBP-1 exposes one displayed level. Historical book state can change before
  a hypothetical order is matched, and simulated orders do not interact with
  subsequent observed order flow. Depth participation and slippage bound a
  scenario. Depth beyond the best quote, market impact and queue information
  remain unknown.
- The simulator uses Databento capture time and modeled processing and order
  latency. Waiting for a new quote within 500 ms is a specific execution
  assumption. The requested sizes are small and simulated capacity depends on
  the visible quote at arrival. Zero modeled latency is optimistic.
- Simulated shorts assume borrow and locate availability. Locate fees, borrow
  charges and price-test constraints are unavailable. A long-only case shows
  the dependence on the ability to short.
- Gaps, unreliable timestamps and stale quotes suppress orders. Dedicated
  status data is needed to name or classify a halt. An unavailable closing
  fill remains unresolved in the audit log.
- A model's predicted midpoint movement can be directionally informative
  while crossing costs erase executable profits. Dependent labels, repeated
  candidate comparisons, a short sampling period and regime variation limit
  interpretation. A daily bootstrap cannot establish stationarity.
- Symbol mappings and same-session identity checks come from the historical
  feed. This run has no independent corporate-action history. Returns reset
  at session boundaries. The reports use unadjusted venue prices.
