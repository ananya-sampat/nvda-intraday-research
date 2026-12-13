# Research log

## Starting record

The clean capacity milestone is commit `95570f7297384d51d314f7a76bbd8a006c048746` on `research/institutional-capacity`. Its original, stressed, and common-sample results have different denominators. The source tables identify 93 original round trips, $1,921.60 mean entry and $256.30 net. At 1,000× the frozen IOC averages $3,151.11 and earns $80.71. The quarter-depth, two-sided decision-bound five-minute parent averages $544,297.80 and earns $64,785.02. The arrival-only front-loaded parent averages $1,558,081. The illustrative square-root impact coefficient 0.5 yields $45,407.11 for the conservative policy on 158 eligible dates. Research proceeds using separate paths for all new outputs.

## L1 • Observed opportunity

The denominator of interest is historical volume in the window after each accepted decision. Measure every signal, including rejected original IOC attempts. Examine both sides of the book and the corresponding liquidation decision in the archived conservative parent. Count eligible trade records once. Use full regular-session trade prints for context, including the final second omitted from the original decision grid. Window volumes are retrospective denominators. They never authorize an earlier order.

## L2 • Comparisons specified before evaluating new P&L

Hold the signal and risk ceiling fixed. Compare request caps on two sides versus the executable side; then change depletion evidence from sampled snapshots to all same-price quote updates. Compare one-second, subsecond and event-triggered routing with a single outstanding child. Use a marketable limit set at decision time and check both decision and arrival depth. Test persistent depletion against partial and full replenishment, quote freshness, latency and the cost of fragmenting orders. Include fixed participation and longer entry windows. Evaluate a predeclared $2 million target under the existing risk ceiling. An unavailable print or missing quote cannot create a fill.

All 163 sessions are reused. Paired, block-resampled sensitivity results describe mechanisms. They cannot independently validate an execution policy or the breakout alpha.

## L3 • Diagnosis after the first complete replay

All 120 signals filled some quantity in the reference simulation. A direction-only decision cap in the *original* simulator raised mean entry from $544,298 to $976,744. In the new router a $2 million target produced $1.76 million mean entry, with 844 filled children per round trip on average. The $100,000 target lost money with child minimum commissions. Exit took a mean 220 seconds and had no volume governor. These observations motivate two follow-up policies: accumulate a 44-share minimum entry request (the fee crossover, with a five-second deadline exception), and cap exit releases at 10% of prints observed since exit intent for up to 300 seconds before resuming urgent liquidation. Each changes one mechanism. Neither will be promoted based on its historical P&L.

## Recovery and scope of completed computation

After the connection interruption, the runner sessions had both exited successfully. The observation and replay logs ended at 163/163. The saved replay had exactly 26 policy results for each of 120 signal sessions and empty ledgers on the other 43 dates. No positions remained open. Commits `0400e9a` and `44212c5` preceded the interruption. Commit `3cf8538` preserves the already-executed routing follow-ups. Publication, accounting validation and study documentation were still pending. Resumption used the existing ledgers in place. The matched-resolution count was a new observation-only diagnostic.

## L4 • Independent measurement of aliasing

Holding the five-minute windows and executable side fixed, compare same-price size increases at one second, 500 ms, 250 ms, 100 ms, 10 ms and every quote event. Cross-check the event total against the original signal-window observation checkpoint. One-second snapshots retained a median 0.56% of gross event-level added shares and 10 ms snapshots retained 22.37%. Rapidly canceled quotes and repeated displays account for part of this disparity. We consequently report both the observable difference and the much smaller deployment effect in the controlled replay.

## L5 • Economic stress and disposition

The $2 million batching follow-up saved fees but lost about $594,168 of average deployment versus the reference. At $100,000 the same crossover-based rule improved historical net from −$1,890 to +$12,790. The exit-governed case preserved entry fills, lowered upper-tail exit participation and modestly increased time to flat. The persistent-debit bound materially reduced size and the full-renewal bound added little to intermediate deployment. All 26 policies and their settings are in the registry, including the negative small-parent result.

The failure to infer profitability is economic as well as statistical. A $25 million reserve failed the assumed 3% annual hurdle before incremental impact. The 25 bp participation-cost scenario turned pooled reference net negative. A short-only variant would be selected on precisely the history used to identify the directional imbalance, so no new signal was tested. The next informative observation is actual execution cost against the 8.41 bp threshold. The full paper records the capital stress, timing and data priorities.
