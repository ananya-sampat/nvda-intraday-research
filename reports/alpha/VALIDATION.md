# Evidence and validation

The historical run covers **1 April through 20 November 2026**. Its [machine-readable manifest](../../results/alpha/validation.json) records code hashes, experiment dates, event counts, reconciliation tolerances, outputs and the common research fingerprint. The [reproduction guide](REPRODUCIBILITY.md) describes the two levels of verification.

## What the historical run established

| Check | Result |
|---|---|
| Prior results | Rebuilt the 93-trade IOC cash account from the private ledger. Verified the two institutional references against the earlier simulated orders, subgroup and impact tables, and 25 prior artifact hashes. The original [baseline numbers](../../results/alpha/tables/benchmarks.csv) are preserved. |
| Calendar and feature membership | All 163 scheduled sessions matched. There were 120 accepted NVDA breakouts, 117 eligible impact labels and 55 decisions with chronological predictions. Daily impact inputs first become available after five sessions. |
| Market data | Parquet metadata reported 506,029,637 normalized NVDA rows and 76,377,427 CRWV rows. These counts describe messages, including records outside individual signal windows. Only the relevant event slices enter a decision. |
| Signed quantities | Independent classification and aggregation checked all 568 event windows. The earlier unsigned diagnostic overflow affected 296 ratios. The corrected cache uses signed arithmetic. Two separate session extractions matched all 49 columns of the corrected feature rows. The provisional caches are preserved and excluded. |
| Causality | The replay agreed on direction and time across 538 family opportunities. Signal windows stop at decision. Trade signs use strictly earlier quotes. The historical router checks available information at the decision and again at arrival. Tests perturb future observations and training cutoffs. |
| Independent decision clock | The [quote-only reconstruction](FORWARD_IMPLEMENTATION.md) matched all 163 outcomes and was still unresolved one minute earlier on every date. The 120 accepted decisions used all 28,800 required observations. The 158 pairs of lagged daily inputs matched an independent calculation. |
| Estimation | Each of four monthly fits used a one-session embargo. Training counts were 62, 77, 93 and 108, followed by 15, 17, 14 and 9 scored breakouts. The forward-only coefficients reconcile to a separate 117-label fit. They never entered the historical forecasts. |
| Checkpoints | Five pairs of Parquet and JSON files per session, 815 pairs total. Repeating all four two-date pilot stages preserved the size and modification time of all 1,630 files. No event replay was needed to resume. |
| Accounting | Of 5,322 scenario rows, 3,789 required replay, 840 reused the archived route and 693 shared an identical contract. Another 120 ten-minute references brought the total to 5,442. Replay audited 2,312,599 new child fills. Inventory reached zero before the close on every row. The largest absolute cash and shortfall discrepancies were each below USD 0.00000002. |
| Selection | The search includes 10 initial paired comparisons, 70 full-sample rank diagnostics, 16 forecast contrasts and 56 archived schedule contrasts. These are overlapping experiments. No eligible alternative passed the [promotion conditions](../../results/alpha/tables/promotion.csv). |

## Exceptions retained in the record

An entry decision can precede an exit trigger even when its child arrives after the trigger. There were 47 such in-flight fills across newly simulated contracts. They enter inventory and the liquidation requirement. The engine prevents a newly submitted entry after a trigger. There were 46 unmarked inventory seconds summed across new simulations. These affect exposure integrals, which omit unsupported seconds, and make the affected time averages lower bounds. The five-minute full-size reference has complete marks.

One USD 100,000 clock-trend liquidation lasted about 0.63 seconds and coincided with no qualifying Nasdaq print. Its base cash remains valid. The participation denominator is unavailable, so the full and later K aggregates for that one specification are blank. The table preserves a separately labeled supported subtotal. No imputed zero-cost fill enters the result. See [execution sensitivity](../../results/alpha/tables/execution_sensitivity.csv).

## Public verification

The offline check validates the research fingerprint, source and aggregate hashes, all 305 registry records, the seven numerical tables in the paper and all ten high-resolution figures. It checks notebook execution counts, schema and identical embedded figure bytes. An optional PDF audit checks 19 pages, 19 bookmarks, extracted text and external reference links. All pages were rendered and reviewed. The saved notebooks used isolated IPython processes with public inputs. They contain no child ledgers or raw quotes.

The 146-test repository suite passed, including the mathematical, causality, execution, uncertainty and publication checks. Ruff lint and format checks passed on active source, scripts, tests and the three alpha notebooks. The [aggregate verifier](../../scripts/verify_alpha_discovery.py) reconciled 158 numerical paper cells, 87 additional table values in the README, executive summary, selection audit and precision supplement, and 20,206 numeric registry values against CSVs. It separately checks text, null support and diagnostic table counts.

A separate export of the tracked files, without the licensed inputs or cached ledgers, reproduced all ten PNGs, three executed notebooks and the typeset paper byte for byte on the test machine. It also passed the complete test suite. A feature pilot in that export failed explicitly on missing licensed sessions, as intended. The public build did not estimate new market outcomes.

The [wider forecast audit](SELECTION_AUDIT.md) reproduced the 16 original comparisons before expanding the family. It preserves the original inputs, forecast schedule, decisions and fill paths. Five additional tests check direct univariate ridge fits against the library implementation, exact integer-weight replication, chronological selection and embargo isolation, calendar and monthly-exclusion handling, and linkage to the saved results. The three notebooks now contain 16 executed code cells, 20 displayed tables and all ten original-size exhibits.

Six [forecast receipt checks](../../tests/test_alpha_forward.py) use isolated test fixtures and the historical aggregate audit. They cover both breakout sides, the last eligible break, missing and future data, stop time, mismatched hashes, duplicate files, incorrect outcome identities and incomplete calendars. No prospective market data were used.

The [analytical planning tests](../../tests/test_alpha_precision.py) integrate in two different coordinate systems, check symmetry, reproduce the exact 4.75% reference probability at equal loss with balanced halves, invert the power calculation and match the inputs to public records. These are mathematical checks. They supply no empirical evidence for a prospective outcome.

## Limits of validation

A matched hash proves agreement with the recorded bytes. A balanced account proves internal cash conservation under the simulator. Neither proves that a hypothetical child would have filled, calibrates impact, secures borrow, or erases the consequences of earlier model selection. Every historical observation was available to earlier research. No forward score was collected, no trade was placed, and no order-routing change was made to the preserved reference.
