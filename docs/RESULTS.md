# Results and sample boundaries

The included aggregate tables distinguish experiments with different dates, rules and cost assumptions. They are not daily or trade-level data. “Base net” includes the simulated crossing, commissions, slippage and borrow used in the relevant experiment. The `Y=0.5` square-root and `K=25` participation overlays are alternative impact stresses; they are not calibrated observations of counterfactual impact.

| Window | Sessions | Confirmations | Question | Aggregate evidence |
|:--|--:|--:|:--|:--|
| Apr 1–Nov 20 | 163 | 120 | Does the original order scale under alternative execution models? | [Capacity](../results/evidence/capacity.csv), [cost scenarios](../results/evidence/capacity_impact.csv), [sampling bridge](../results/evidence/impact_bridge.csv) |
| Aug 3–Nov 20 | 79 | 55 | Do the ridge selectors improve trade selection? | [Monthly training counts](../results/evidence/training_counts.csv), [forecasts](../results/evidence/forecasts.csv) |
| Nov 23–Dec 11 | 14 | 11 | How did the frozen rules perform later? | [Window comparison](../results/evidence/windows.csv), [losses](../results/evidence/losses.csv), [paired inference](../results/evidence/forward_inference.csv) |
| Aug 3–Dec 11 | 93 | 66 | Do simple filters or timing rules help on reused dates? | [Common comparison](../results/evidence/common.csv), [timing](../results/evidence/timing.csv), [timing inference](../results/evidence/timing_inference.csv) |

The 79 dates are included in the 163; the 93-session comparison combines the 79 earlier dates with the later 14. All April–December observations were subsequently examined repeatedly. Chronological fitting limits leakage within a model, but it cannot remove research-selection bias. None of these dates is a pristine independent test of later timing or regime hypotheses.

On the additional 14-session period all four frozen rules lost money. Net ridge lost less than the original ORB under the two impact overlays, but the base-cost difference did not pass the prespecified multiplicity adjustment. A relative reduction in losses is not positive absolute profitability.

The historical shadow-system rehearsal is discussed in `docs/shadow/`. Its individual events, fills, and private reconciliation files are not distributed. The dashboard demonstration uses generated data and is labeled synthetic.
