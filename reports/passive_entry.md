# CRWV passive-entry feasibility

Earlier marketable-entry tests suggested that spread costs were a major obstacle. A natural alternative was to investigate whether resting orders could reduce that cost. This report examines what the available top-of-book data can establish about passive placement, and why order-level information is needed to evaluate actual queue fills. See the [subsequent MBO study](passive_mbo.md).

The downloaded files support a pre-fill quote check and a spread-cost
sensitivity. Historical passive fills, queue position, and passive net
returns require order-level data. The DBN audit found **170 XNAS.ITCH files,
all MBP-1 and none MBO**. The original marketable-entry experiments and
their results remain archived.

## What the existing data shows

For each original liquidity-shock reversal signal from April through
September, the audit took the decision-time same-side Nasdaq BBO as the
proposed limit. It sampled the last available book state at decision plus
100 ms using the later of exchange and receive time. This is a placement
diagnostic before portfolio, risk, order-type, or fill checks.

| Window | Candidates | Same price at arrival | Would be marketable at arrival | Other resting price | Stale or invalid |
| --- | ---: | ---: | ---: | ---: | ---: |
| April–July development | 2,860 | 2,401 (83.95%) | 31 | 428 | 0 |
| August–September validation | 1,633 | 1,415 (86.65%) | 21 | 197 | 0 |

MBP-1 reports venue best prices, displayed aggregate sizes and trades.
Visible depth can shrink from execution, cancellation or repricing.
A print at the limit may execute earlier displayed interest, hidden
interest, or liquidity outside the strategy's eligible continuous-trading
window. The file does not provide the resting order IDs to allocate
these changes to an order's queue. Same-price arrival therefore measures
eligibility to join the touch. It supplies no estimate of fill probability.
[Databento MBP-1 schema](https://databento.com/docs/schemas/mbp-1) ·
[Databento Nasdaq normalization](https://databento.com/docs/datasets/xnas-itch)

The table below reprices the **same 50 completed marketable validation
trades** at the opposite entry quote at each original fill time and
removes modeled entry slippage. Size, fees, and exit cash flows are held
fixed. This isolates the mechanical value of entry spread and slippage.
Actual passive orders face different arrival and fill times, different
inventory, missed trades and adverse selection. The repricing is a
conditional accounting sensitivity, not a passive backtest or an upper
bound on a different trade sample.

| Validation month | Actual marketable net | Fixed-sample entry repricing savings | Arithmetic residual |
| --- | ---: | ---: | ---: |
| August | −$3.15 | $4.33 | $1.19 |
| September | −$14.01 | $14.77 | $0.75 |
| Total | **−$17.16** | **$19.10** | **$1.94** |

The arithmetic leaves $1.94 across 50 fills before accounting for any
change to the fill sample or prices at exit. The observed data cannot
establish an improvement in expected net trade returns.

## Experimental execution module

The isolated-candidate replay joins the displayed tail of the
decision-time limit after the configured send latency. It rejects prices
that would cross or no longer sit at the same-side Nasdaq BBO on arrival.
The default entry lifetime is three seconds from arrival, with 100 ms
cancel latency and a $0.005-per-share fee. The default assumes no maker
rebate. Partial fills contribute only their simulated share quantities.
The original volatility sizing, spread, exposure, session and optional
daily loss checks run before the order is submitted.

For Nasdaq, an execution of displayed quantity can appear as grouped
trade, fill and cancel records. The simulator uses cancels to update
resting quantity, and credits executions against later same-price displayed
orders only after all initial displayed orders ahead have left the queue.
It ignores Trade-only prints and conservatively gives no fill credit for
a different execution price or an execution away from the current touch.
Replacements normalized as cancel plus new add lose their initial position
in this model. Past price-time priority of reserve, special order types
and exchange repricing can be incompletely observed. Live book resets,
flagged gaps, incomplete input and ambiguous crossing while an order could
be outstanding invalidate the replay.
[Nasdaq ITCH normalization](https://databento.com/docs/datasets/xnas-itch) ·
[Nasdaq order types and priority](https://listingcenter.nasdaq.com/rulebook/nasdaq/rules/nasdaq-equity-4)

A partial fill starts the inventory and holding clocks. The 20 bp stop,
30 bp target and 900-second timeout use the first fill's pre-event BBO
midpoint as the reference. Stop or target signals during the entry window
request cancellation. Additional fills may arrive before cancellation
becomes effective. Remaining inventory exits by crossing the same
latency-aware marketable quote grid, with the original modeled fee,
slippage and displayed-depth constraints. The replay records exit rejects,
signed 1/5/30-second fill-to-mid markouts and unresolved inventory. It does
not assign an artificial liquidation mark as a realized fill.

This module and CLI replay one flat-account opportunity at a time. A
portfolio study requires sequencing competing opportunities, preserving
unfilled and partial inventory with shared daily risk, and comparing
performance per submitted opportunity as well as per fill. Synthetic
fixtures test the component mechanics. Validation with actual MBO,
including book reconciliation against MBP-1, is still pending.

## Precisely what to obtain

Start with a CRWV-only pilot from study dates such as April 1,
August 3 and September 17, 2026. For the complete comparison, obtain CRWV
from April 1 through September 30, 2026 for the same 126 regular sessions.
The existing NVDA MBP-1 is sufficient for optional causal signal features.
Request the following for raw-symbol CRWV on **Databento XNAS.ITCH**.

- **MBO DBN.** Preserve `ts_event`, `ts_recv`, `publisher_id`, `instrument_id`,
  `channel_id`, `sequence`, `action`, `side`, fixed-point `price`, `size`,
  `order_id`, and `flags`. Keep SDK DBN metadata and dated symbol mappings.
  Preserve original row order and event boundaries. Include pre-session
  lifecycle from the known-empty book or a verified complete snapshot and
  every subsequent update through the regular close. Capture any preceding
  UTC shard needed to initialize the book. A 09:30-only slice cannot
  initialize pre-existing orders. Check for bad-time, gap and reset flags.
  A sequence jump in a symbol-filtered export alone is not proof of a packet
  gap. Preserve feed-condition and capture provenance.
- **Status, statistics and definitions.** Match CRWV's `status` and relevant
  `statistics` for continuous trading, halts/resumes, auction boundaries and
  early closes. Keep the definition and date-effective symbol mapping to
  verify the instrument and price increment. A header date interval
  establishes requested coverage. Verify actual completeness and compare
  reconstructed BBO and depth with MBP-1 before scoring fills.
- **Costs and routing.** Document the applicable broker and Nasdaq fee
  schedule, order type, post-only handling, borrow constraints, and an
  independent protected-quote source if modeling routing or repricing.
  A Nasdaq-only displayed replay cannot settle those questions.

[Databento MBO field definitions](https://databento.com/docs/schemas/mbo) ·
[Snapshot coverage and limitations](https://databento.com/docs/conventions/mbo-snapshot)

After validating the pilot, compare the two mechanisms on identical
causal candidates, with no-fill opportunities, fill ratios, partial fills,
markouts, clustered P&L, and stressed placement/cancel latency reported.
Keep October–November excluded from selection. Reserve a later untouched
session set for confirmation after the strategy and simulator are frozen.

## Reproduce

```bash
python scripts/inspect_passive.py --output results/backtests/passive-readiness-reproduction
pytest
```

The canonical `results/backtests/passive-readiness` archive contains
`headers.csv`, `quote-eligibility.csv`, `fixed-sample-economics.csv` and
`run.json`. When verified CRWV MBO is available, the
`scripts/replay_passive.py --help` command describes the isolated replay.
Match an exact reversal-signal timestamp and supply contiguous MBO parts.
The coverage flag records an operator attestation. It does not replace
data and status validation.
