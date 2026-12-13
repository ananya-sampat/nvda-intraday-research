# Discussion note · Signal quality after scaling

**Does scaling expose an execution problem or a forecasting problem?** Both. The original 93 small orders averaged USD 1,922. A ten-minute simulated parent averaged USD 1.904 million across 120 orders, about 991 times as much. Longer execution changed admission, the shares held and the distribution of entry prices. The five-minute version actually earned more over the full history. The next question was whether information visible at confirmation could distinguish persistent moves from costly false starts.

## What would change the conclusion?

**A stronger forecast needs to beat a simple counterfactual.** On the same 79 later sessions the net-return ridge model raised profit per dollar from 13.53 to 29.89 bp. It missed enough profitable days to underperform the reference in dollars after a daily impact charge. Its squared prediction error was 9.1% higher than that of an expanding mean. Even the gross-return model's USD 321.50 average daily advantage had simultaneous 95% bounds of −USD 1,475 to +USD 2,118. A month- and side-matched random subset equaled or exceeded its result in 35.5% of draws.

**The short advantage needs observations from another regime.** Each side had 60 accepted signals. November shorts alone earned about USD 117,205 of the total short contribution of USD 185,170 before extra impact. Month and state controls left little precision. Removing longs now would turn realized sample composition into a new strategy.

**Order fragmentation can masquerade as alpha.** At USD 100,000, almost the entire improvement from consolidating small entry requests disappears when the per-child fee floor is removed from both replays. At USD 2 million the same rule sacrifices deployable size. An actual fee agreement can resolve this uncertainty more directly than another prediction model.

**A testable mechanism remains.** An opening move sustained against heavier opposing depth may signal persistent demand or supply. The alternative is that conditioning on the first successful break selected an unusual price path. Specifying the four-minute measure throughout gave a 7.31% reduction in squared error. Picking each month's strongest historical predictor yielded 2.53%. The [wider comparison](SELECTION_AUDIT.md) includes zero in both simultaneous intervals. The effect did not clearly transfer to different times or to CRWV. A fixed forecast on a new calendar can test that distinction. Even 252 sessions might have limited power. The [analytical planning note](PROSPECTIVE_PRECISION.md) explains why.

## Three exhibits to examine

[Paired profit differences](../../results/alpha/figures/03_paired.png) show why the cash benchmark and the five-minute reference answer different questions. [Commission attribution](../../results/alpha/figures/08_commissions.png) isolates the economic source of a size effect. [Forecast timing](../../results/alpha/figures/06_forecast.png) shows how the most interesting result changes when nearby windows are included.

The [paper](RESEARCH_PAPER.md) and [prospective protocol](PROSPECTIVE_PROTOCOL.md) separate a research hypothesis from a capital decision. All historical periods are exploratory.
