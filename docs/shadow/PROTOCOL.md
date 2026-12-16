# Proposed amendment for prospective timing v2

**Implementation freeze only. Enrollment requires separate owner approval.** The [original protocol](../../reports/PROSPECTIVE_TIMING_PROTOCOL.md), private enrollment, models, results, and queue-forecast experiment remain intact. No v1 day, reconstructed session or retrospective score can be promoted into v2. A v2 enrollment would be a separate experiment with its own calendar and independent receipts.

## Question and scope

Does waiting after a confirmed NVDA breakout increase mean daily net simulated P&L after the square-root impact deduction? The two primary paired contrasts are five-minute delay minus original ORB, and LSMC entry only minus original ORB. Immediate entry with the signal-time deadline and cash are controls. The [execution specification](EXECUTION.md) fixes the strategy clocks, inputs and costs. There is no learned exit, news filter, date veto or discretionary sizing. The only live instrument is `XNAS.ITCH/NVDA`.

All April–December development history through December 11, 2026 has been examined. November events may have influenced which ideas were proposed, even where a particular fit used only earlier data. A chronological split does not erase that selection. We leave every observed episode intact and do not attribute any price path to a corporate event on timing alone. The two-contrast adjustment below applies only to v2. It cannot correct the wider historical search.

## Changes from v1

| Issue | v2 treatment |
|---|---|
| One-day calendar construction | Use a padded XNAS calendar and resolve the requested session, its prior embargo date and any early close explicitly. |
| Non-serializable arrays and missing states | Encode arrays and NumPy scalars as strict JSON primitives and mark missing observations as null. Invalid accounting values cannot be written as valid scores. |
| Split decision, outcome and model writes | Journal every decision before later events. Commit outcomes, next-training labels and terminal seal together. Store numeric model parameters by month with immutable inputs and deterministic recomputation. |
| Training-cost description | Preserve the fitted per-training-day ORB cost in each step label. The earlier median-hurdle wording is superseded here. |
| Retrospective data availability | Drive timers and orders on observed events and real delivery clocks. A separate slow-feed stress replay measures sensitivity. |
| Audit independence | Bind enrollment, session start, strategy decisions, order commitments and close or failure to an independent signature chain. Only live evidence is eligible. |

## Freeze and enrollment

1. Require zero primary reconciliation differences for all previously scored sessions and complete the separate delay-stress rehearsal. Compare raw DBN decoding on one full and one short session. Run the full tests. A private freeze binds the source, dependencies, instrument-neutral policy ID, model procedure, execution versions and protocol. Private freeze hashes and training-path records are not distributed in this checkout.
2. A custodian independently retains the approved freeze hash and signer fingerprint. The owner must authorize this specific implementation and the witness before `register`. The operator separately confirms market-data rights. No service is opened by the offline freeze. An already enrolled v1 study provides no such approval.
3. At registration the client calculates the initial numerical model and commits that hash, training signature, signer, implementation and full UTC calendar to the external witness. The first date must be strictly **after** the New York date of the independent receipt. The calendar must agree on both sides of receipt. A midnight disagreement invalidates registration. Retain the returned enrollment digest externally. A prior registration or an ambiguous witness response requires reconciliation, never a silent restart.
4. Include the first 252 consecutive scheduled full 6.5-hour XNAS sessions under the pinned calendar. Skip scheduled holidays and half days. Unexpected closures, missing inputs and failures remain in their original calendar slots. Do not extend the sample. Every date starts with five flat, separate accounts. The illustrative reserve is $2.5 million per path, parent request ceiling $2 million and sizing budget $25,000. Profits do not increase later size.
5. Fit only from previously completed eligible records, expanding at the month boundary and excluding the immediately preceding XNAS session. Lag impact inputs separately. Require current-month models to agree with their hashed training rows. A change in economics, feed, code, runtime, success criteria or registered calendar requires a separately approved revision before any further confirmatory claim. There is no automatic rollover.

## Admission, failure and recovery

The first provider connection must begin before the scheduled open. The engine requires symbol mapping and a positive trading state. It suppresses short entry during an observed restriction. If the restriction starts while a short is active, it requests cancellation of remaining entry orders and a cover. This operational rule is additional to the historical simulation, which lacks a status stream. Filtered venue sequence jumps alone do not imply missing messages. It deduplicates repeated identities at a capture time and quarantines backward arrivals, integrity flags, slow-reader warnings, queue loss, clock errors, halts, disconnects and unverified coverage. A reconnect invalidates the old mapping and quote. A fresh status and book can support risk reduction. A broken date cannot resume opening trades or become eligible by backfilling.

The [operational limits](../../configs/shadow/v2.json) include a 100,000-record callback queue, 500 ms processing bound, 250 ms clock tolerance, five-second feed and coverage bounds, two-second maximum quote age, 75,000-share ceiling, $10 million exposure backstop, 15,000 child-order ceiling and $125,000 live marked-loss stop. These supplement the original trading rules. Entry requests retain the smaller $2 million sizing ceiling. The session stop requests cancellation and risk reduction where valid quotes remain. Expiry, partial cancellation, no fill, close attempts and unresolved inventory remain explicit. The dashboard is operational and cannot initiate an order.

A normal no-signal day or no-fill day with complete evidence earns zero. An unobserved, incomplete or failed date is missing for all comparisons. Unresolved positions, incomplete seals or a missing local ledger with an existing external head block certification until independently reconciled. Never publish a successful outcome from unresolved evidence. Local forensic reconstruction reports exposure only. The process cannot resume a crashed live day or mint replacement receipts. Preserve its state, record the incident, and resume on a later scheduled date only if the admission checks succeed.

## Independent custody

The [receiver](../../tools/shadow/witness_server.py) must run under separate control on a remote host. The research operator must have neither signer access nor write access to its archive. The custodian supplies an independently checked P-256/SHA-256 public PEM fingerprint and a trusted HTTPS origin. The service requires Python, OpenSSL, a protected signing key separate from the TLS key, a trusted TLS certificate, and a high-entropy bearer token of at least 32 characters supplied through the private environment. Keep the receiver behind restricted ingress, protect its clock, rate-limit requests, and retain independent write-once backups. The included receiver is a reference service, with no claim of audited hosted time or hardware attestation.

The custodian can use this command after authorization on the independent host.

```sh
umask 077
python tools/shadow/witness_server.py --database "$RECEIPT_DB" --signer "$SIGNER_KEY" \
  --tls-cert "$TLS_CERT" --tls-key "$TLS_KEY" --bind "$PRIVATE_INTERFACE" --port 9443
```

Only the opaque stream ID, ordinal, event class, chain hash, preceding receipt digest and sent time leave the host. A fresh nonce binds head checks. At startup, the verifier reconstructs every prior event and receipt digest, checks the sequence, timing and predecessor links, and requires the independent custodian to sign the exact resulting head with a fresh nonce. Each proof commits to its predecessor's full signed bytes. Live acquisition, close certification and final scoring also verify each individual signature. The receiver signs its arrival time and the envelope, rejects forks and future or stale requests, and retains the signed sequence. Local SQL triggers prevent ordinary event changes. Each signed hash covers the complete local prefix, including intervening risk checks and fills. An exact retry returns the same receipt. The close anchors the outcome and training hashes.

Wait for a verified receipt before consuming later events. The general receipt timeout is 1,500 ms. A bundle containing submitted IOCs must also be acknowledged before the earliest 500 ms arrival. A slow witness can therefore invalidate an otherwise tradeable day. A signature proves a digest existed by the witness timestamp under the stated trust and clock assumptions. It cannot prove which physical feed the host received, eliminate a compromised signer or establish exchange execution. Retain the independent archive, DBN capture, callback clocks and local ledger together for inspection.

## Terminal inference

Run the [final scorer](../../scripts/shadow_final.py) only after scheduled session 252 closes. Use the common complete five-policy panel. Keep original calendar positions. For timing candidate $j$, define $D_{jt}=P^{Y=0.5}_{jt}-P^{Y=0.5}_{\mathrm{ORB},t}$. Resample both columns together using contiguous blocks of five **scheduled** sessions with complete contrasts. Concatenate randomly selected blocks with replacement and truncate to the paired count. Use 10,000 draws with seed 141226.

The inherited simultaneous procedure uses the fixed observed scale $s_j=\mathrm{sd}(D_j)/\sqrt n$. Each draw contributes the maximum over the two absolute deviations of bootstrap means from observed means, divided by $s_j$. Take the higher empirical 95th percentile $c$ and report $\bar D_j\pm c s_j$. The fixed scale is held constant in each draw. Dependence enters through the paired block resampling. Missingness concentrated around disruptions can still bias estimates.

A candidate is **inconclusive** with fewer than 240 paired dates, fewer than 60 dates in any of the four consecutive 63-session blocks, fewer than 50 filled and closed trades, unresolvable accounting, no valid five-day blocks or a degenerate contrast. With adequate evidence it **passes** only if all four tests below hold. Otherwise it **fails**.

- Cumulative absolute candidate P&L after $Y=0.5$ is strictly positive.
- Cumulative paired improvement is positive and the simultaneous lower bound on mean daily improvement exceeds zero.
- At least three chronological blocks have positive absolute P&L.
- The largest positive block contributes at most half of the sum of positive block P&Ls.

Report both comparisons regardless of sign. Secondary diagnostics include the $K=25$ scenario, base costs, traded-day holding times, deployment, Sharpe, drawdown, cost tolerance, direction, top-five share of positive dollars and the matched-deadline control. Compare first-step LSMC forecasts against the net training proxy on eligible days, with zero-forecast RMSE as a reference. None can override a primary result. Interim operational P&L is never a selection criterion.

## Future cross-sectional replication

This is a design boundary. No additional instrument is enrolled. Before opening another sample, specify a point-in-time liquid US equity universe using only lagged eligibility and volume, include subsequent losses of eligibility and delistings in the audit, and freeze how missing data and corporate actions are handled. Keep all symbols chosen by that rule. Exclude NVDA from the independent replication contrast.

Use a dedicated engine, book, receipt stream and monthly training history per instrument. Apply the same input definitions, penalty, embargo, sizing, stops, deadline and execution assumptions under the same policy fingerprint. Refit coefficients only by the common expanding rule. Do not choose a ticker-specific threshold or favorable subset. Measure symbol-specific liquidity and report unexecutable opportunities. Verify borrow and market permissions separately. Define any shared-capital experiment in advance, since independent shadow portfolios cannot be combined into a financed book by summing returns.

Prespecify equal symbol weights and resample whole dates jointly across stocks to retain shared shocks. Register the new comparison family before observing outcomes. Shared news, different tick sizes, spread regimes and selection of the original hypothesis can still limit generalization. The ability to reuse software across stocks leaves signal transfer an open empirical question.
