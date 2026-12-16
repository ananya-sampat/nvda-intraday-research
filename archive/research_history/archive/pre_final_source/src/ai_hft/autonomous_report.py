"""Consolidate every research wave, execution diagnostic, registry and frozen paper candidate."""
from __future__ import annotations
from pathlib import Path
from dataclasses import asdict,replace
import hashlib,json,shutil
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from ai_hft import autonomous as base
from ai_hft.backtest.metrics import summary,block_interval,selection_adjusted_probability

ROOT=Path('results/autonomous-summary')
CANDIDATE='NVDA_orb15_acceptance_risk25'


def md(df,digits=3):
    def fmt(x):
        if pd.isna(x):return '—'
        if isinstance(x,(float,np.floating)):return f'{x:.{digits}f}'
        return str(x).replace('|','/')
    return '\n'.join(['| '+' | '.join(df.columns)+' |','| '+' | '.join(['---']*len(df.columns))+' |']+['| '+' | '.join(fmt(x) for x in row)+' |' for row in df.itertuples(index=False,name=None)])


def emit():
    out=ROOT;out.mkdir(parents=True,exist_ok=True);(out/'figures').mkdir(exist_ok=True)
    registry=[];leaderboard=[];screen_panels=[]
    waves=['autonomous-v1','autonomous-v2','autonomous-v3','autonomous-capacity']
    for wave in waves:
        folder=Path('results')/wave
        registry.extend([{**json.loads(line),'run':wave} for line in (folder/'experiment_registry.jsonl').read_text().splitlines()])
        if (folder/'screen/daily.csv').exists():
            d=pd.read_csv(folder/'screen/daily.csv');screen_panels.append(d[['date','recipe','net_pnl']])
        if (folder/'event/metrics.csv').exists():
            m=pd.read_csv(folder/'event/metrics.csv');all_=m[m.period.eq('all')]
            for candidate,row in all_[all_.scenario.eq('ioc_500ms')].set_index('recipe').iterrows():
                cases=all_[all_.recipe.eq(candidate)].set_index('scenario')
                dev=pd.read_csv(folder/'screen/metrics.csv');dv=dev.loc[dev.recipe.eq(candidate)&dev.period.eq('all')].iloc[0]
                leaderboard.append(dict(candidate=candidate,run=wave,development_net=dv.net_pnl,validation_net=row.net_pnl,validation_trades=row.trades,validation_sharpe=row.sharpe,validation_drawdown_pct=100*row.max_drawdown,latency100_net=cases.loc['ioc_100ms','net_pnl'],latency1000_net=cases.loc['ioc_1000ms','net_pnl'],double_cost_net=cases.loc['double_cost','net_pnl'],ci_daily_low=row.ci_daily_low,ci_daily_high=row.ci_daily_high,independently_validated=False,status='exploratory_only'))
    cap=Path('results/autonomous-capacity/capacity');daily=pd.read_csv(cap/'daily.csv');trades=pd.read_csv(cap/'trades.csv')
    caprows=[]
    for candidate in daily.recipe.unique():
        for period,mask in [('development',daily.date.lt('2026-08-01')),('reused_validation',daily.date.ge('2026-08-01'))]:
            for scenario in daily.scenario.unique():
                d=daily.loc[mask&daily.recipe.eq(candidate)&daily.scenario.eq(scenario)].sort_values('date')
                t=trades.loc[trades.recipe.eq(candidate)&trades.scenario.eq(scenario)&trades.date.isin(d.date)]
                lo,hi=block_interval(d.net_pnl.to_numpy(),base.SEED)
                caprows.append(dict(recipe=candidate,period=period,scenario=scenario,**summary(d,t,base.RISK.capital),ci_daily_low=lo,ci_daily_high=hi))
        c=pd.DataFrame(caprows);c=c[c.recipe.eq(candidate)]
        v=c[c.period.eq('reused_validation')].set_index('scenario');dev=c[(c.period.eq('development'))&c.scenario.eq('ioc_500ms')].iloc[0];r=v.loc['ioc_500ms']
        leaderboard.append(dict(candidate=candidate,run='autonomous-capacity',development_net=dev.net_pnl,validation_net=r.net_pnl,validation_trades=r.trades,validation_sharpe=r.sharpe,validation_drawdown_pct=100*r.max_drawdown,latency100_net=v.loc['ioc_100ms','net_pnl'],latency1000_net=v.loc['ioc_1000ms','net_pnl'],double_cost_net=v.loc['double_cost','net_pnl'],ci_daily_low=r.ci_daily_low,ci_daily_high=r.ci_daily_high,independently_validated=False,status='adaptive_size_diagnostic'))
    pd.DataFrame(caprows).to_csv(out/'capacity_period_metrics.csv',index=False)
    extra=daily[daily.scenario.eq('ioc_500ms')&daily.date.lt('2026-08-01')][['date','recipe','net_pnl']]
    panel=pd.concat(screen_panels+[extra],ignore_index=True)
    selection_adjusted_probability(panel).to_csv(out/'all_experiments_selection_adjustment.csv')
    board=pd.DataFrame(leaderboard).sort_values(['development_net','validation_net'],ascending=False)
    board.to_csv(out/'leaderboard.csv',index=False)
    # Preserve unknown individual legacy choices as source-backed imported summaries; do not invent parameters.
    legacy=[]
    for path in sorted(Path('results/prior/backtests').glob('**/metrics.csv')):
        m=pd.read_csv(path)
        if not {'recipe','period'}.issubset(m):continue
        for recipe,rows in m.loc[m.period.eq('all')].groupby('recipe'):
            legacy.append(dict(experiment_id='legacy:'+str(path)+':'+recipe,origin='inherited_prior_run',hypothesis='See preserved original study report and recipe configuration; no reconstructed hypothesis asserted',strategy_family=recipe.split('_')[0],parameters=dict(recipe_label=recipe,source_summary=str(path)),dataset='Databento prior project',validation_status='previously_examined_history',results=rows.replace({np.nan:None}).to_dict('records'),reason='Prior study history retained; no new independent validation claimed'))
    (out/'legacy_experiment_registry.jsonl').write_text(''.join(json.dumps(x,allow_nan=False)+'\n' for x in legacy))
    (out/'experiment_registry.jsonl').write_text(''.join(json.dumps(x,allow_nan=False)+'\n' for x in registry))
    candidate_daily=daily[daily.recipe.eq(CANDIDATE)].copy();candidate_trades=trades[trades.recipe.eq(CANDIDATE)].copy()
    checks=[]
    for scenario,d in candidate_daily.groupby('scenario'):
        t=candidate_trades[candidate_trades.scenario.eq(scenario)]
        if d.unresolved_shares.ne(0).any():raise ValueError('Unresolved inventory in candidate')
        assert np.allclose(t.net_pnl,t.gross_pnl-t.spread_cost-t.slippage-t.fees-t.borrow_cost,atol=1e-8)
        assert np.isclose(d.net_pnl.sum(),t.net_pnl.sum(),atol=1e-7)
        checks.append(dict(scenario=scenario,accounting='reconciled',unresolved_sessions=0))
    (out/'accounting_audit.json').write_text(json.dumps(checks,indent=2))
    allmetrics=pd.read_csv(cap/'metrics.csv');selected=allmetrics[allmetrics.recipe.eq(CANDIDATE)]
    pooled=selected[selected.period.eq('all')]
    period=pd.DataFrame(caprows);period=period[period.recipe.eq(CANDIDATE)]
    candidate_row=pooled[pooled.scenario.eq('ioc_500ms')].iloc[0]
    before=trades[(trades.recipe.eq('NVDA_orb15_acceptance_risk10'))&trades.scenario.eq('ioc_500ms')]
    after=candidate_trades[candidate_trades.scenario.eq('ioc_500ms')]
    paired=before.merge(after,on=['date','decision_ns','side'],suffixes=('_risk10','_risk25'),how='outer',indicator=True)
    attribution=dict(matched=int(paired._merge.eq('both').sum()),risk10_only=int(paired._merge.eq('left_only').sum()),risk25_only=int(paired._merge.eq('right_only').sum()),warning='Quantity changes affect displayed-depth acceptance and exit paths; differences are not pure commission amortization.')
    (out/'capacity_matching.json').write_text(json.dumps(attribution,indent=2))
    # Paper candidate: freeze exactly what was investigated, explicitly disabled for deployment.
    spec=[r for r in registry if r['experiment_id']==CANDIDATE][0]['parameters']
    source_paths=sorted(Path('src/ai_hft').rglob('*.py'))
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}
    frozen=dict(candidate=CANDIDATE,specification=spec,risk=asdict(replace(base.RISK,risk_per_trade=25)),execution=asdict(replace(base.BASE,latency_ms=500)),deployable=False,best_supported_live_policy='NO_TRADE',purpose='Paper/forward research candidate only; adaptively selected from reused history',previously_examined_through='2026-11-20',new_session_required=True,source_sha256=hashes)
    (out/'paper_candidate.json').write_text(json.dumps(frozen,indent=2))
    # Presentation figures are summaries, not redistributed price/event records.
    main=candidate_daily[candidate_daily.scenario.eq('ioc_500ms')].sort_values('date')
    dates=pd.to_datetime(main.date);equity=25000+main.net_pnl.cumsum();drawdown=(equity/equity.cummax().clip(lower=25000)-1)*100
    fig,axes=plt.subplots(3,1,figsize=(11,9),sharex=True)
    axes[0].plot(dates,equity,label='500 ms IOC; $25 risk/trade');axes[0].axhline(25000,color='grey',lw=.8,label='No-trade baseline');axes[0].set_ylabel('Account equity (USD)');axes[0].legend()
    axes[1].fill_between(dates,drawdown,0,alpha=.4);axes[1].set_ylabel('Daily-close drawdown (%)')
    axes[2].bar(dates,main.net_pnl);axes[2].set_ylabel('Daily net P&L (USD)');axes[2].set_xlabel('2026 session date (all previously examined)')
    for ax in axes:ax.axvline(pd.Timestamp('2026-08-01'),ls='--',color='black',alpha=.5);ax.grid(alpha=.2)
    axes[0].set_title('NVDA opening-range acceptance: positive exploratory P&L, not validated alpha')
    fig.tight_layout();fig.savefig(out/'figures/equity_drawdown.png',dpi=150);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,7));display=board.copy();display=display[~display.candidate.str.contains('baseline')].sort_values('validation_net')
    ax.barh(display.candidate,display.validation_net,color=np.where(display.validation_net>0,'#267568','#af4f42'));ax.axvline(0,color='black',lw=.8)
    ax.set(title='Reused August–September 2026 event-level diagnostics',xlabel='Net P&L at 500 ms IOC (USD)',ylabel='Configuration (not independent discoveries)');fig.tight_layout();fig.savefig(out/'figures/leaderboard.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4.5));pooled.set_index('scenario').net_pnl.plot.bar(ax=axes[0],rot=30);axes[0].set(title='April–September reused history',ylabel='Net P&L (USD)',xlabel='Execution sensitivity')
    for p,g in period.groupby('period'):axes[1].plot(g.scenario,g.net_pnl,'o-',label=p)
    axes[1].tick_params(axis='x',rotation=30);axes[1].set(title='Development versus exploratory validation',ylabel='Net P&L (USD)',xlabel='Execution sensitivity');axes[1].legend()
    for ax in axes:ax.axhline(0,color='grey',lw=.8);ax.grid(axis='y',alpha=.2)
    fig.tight_layout();fig.savefig(out/'figures/execution_sensitivity.png',dpi=150);plt.close(fig)
    gross=candidate_row.gross_pnl;costs=[gross,-candidate_row.spread_cost,-candidate_row.slippage,-candidate_row.fees,-after.borrow_cost.sum(),candidate_row.net_pnl]
    fig,ax=plt.subplots(figsize=(10,4.5));ax.bar(['Midpoint-reference gross','Crossed spreads','Adverse slippage','Commissions/venue fees','Short borrow','Net'],costs,color=['#478c83']+['#bc6758']*4+['#315f8c']);ax.tick_params(axis='x',rotation=20);ax.set(title='April–September 2026: accounting decomposition (fills never use midpoint)',ylabel='USD');ax.axhline(0,color='grey',lw=.8);fig.tight_layout();fig.savefig(out/'figures/cost_decomposition.png',dpi=150);plt.close(fig)
    display_cols=['candidate','development_net','validation_net','validation_trades','double_cost_net','ci_daily_low','ci_daily_high']
    text=f'''# Autonomous Databento research: executable strategies and failed hypotheses

## Executive decision
**No deployable or independently validated alpha was found.** The strongest finished research candidate is **{CANDIDATE}**, a one-minute acceptance filter on a 15-minute NVDA opening-range breakout, with $25 position-risk budget. It earned **${candidate_row.net_pnl:.2f} net** on **{int(candidate_row.trades)} trades** over all 126 reused April–September 2026 sessions at 500 ms IOC, daily-close Sharpe **{candidate_row.sharpe:.2f}**, maximum daily-close drawdown **{100*candidate_row.max_drawdown:.3f}%**, on a fixed $25,000 capital denominator. These are exploratory, adaptively selected results, not a profitable-strategy discovery.

The 95% five-session block-bootstrap interval for its mean daily net is **[${candidate_row.ci_daily_low:.2f}, ${candidate_row.ci_daily_high:.2f}]**, including zero. Its pooled positive net hides a negative June and August. Reused August–September net is positive in base IOC cases but becomes negative under doubled explicit costs. **The supported live policy is no trade.** The executable paper candidate is frozen for evaluation only on genuinely new sessions.

## Research ownership, data and budget
The original HFT project was found outside the writable workspace. This continuation lives in `Documents/Projects/nvda-crwv-hft`; original code, reports and purchased data were preserved. Read-only use of the original MBP-1 cache avoids re-decoding DBN files. No paid API or extra dataset was requested. MBO queue infrastructure and its prior negative feasibility evidence were reviewed; no new passive-fill claim is made from MBP-1.

Three hypothesis waves screened **37 signal configurations (including two drift baselines)**. Four/six shortlisted diagnostics per wave were evaluated with event-level IOC replay. Six additional capacity configurations replayed three rules at $10/$25 risk across all 126 sessions. These six are sizing/confirmation replays, not six independent alpha families. Failed configurations and engineering errors remain archived. Two processes run concurrently, one session per task, with checkpointed bounded stages. The overall research run is capped at 20 minutes; stage durations are in checkpoint files. Finished subprocesses do not imply background research continues.

April–July 2026 are development; August–September are **reused exploratory validation**; October–November are **previously examined history** and were not used for new strategy selection/replay here. No period is called a pristine holdout. The actual parameter search history predates this continuation, so new statistical adjustments cannot erase that snooping.

## Why earlier work failed
The inherited studies tested lead–lag/order-flow Ridge, short liquidity reversal, simulated-path selection, passive MBO entry, dislocation, cointegration and continuation. They lacked reliable net edge, adequate fills, stable equilibrium or robust execution. The previous +$37.83 continuation result failed arrival-state IOC; it depended on which trades received a quote within a waiting window. This continuation uses **backward-as-of arrival-state IOC exclusively** in full replay, never a favorable future quote-wait window. Inherited aggregate experiment records are imported separately, with source paths rather than invented missing parameters.

## Ranked economic hypotheses and staged experiments
Wave 1 tested opening discovery/failure, first-half-hour versus closing momentum/reversal, compression breakouts and aggressive-flow absorption in each stock. Session-level horizons reduce dependence on recovering one tick after paying the spread. Wave 2 adaptively examined relative opening volume, sector confirmation, opening aggressive flow and one-minute acceptance. Wave 3 tested opening continuation/pullbacks, midday inventory reversal, whole-day closing reversal, cross-stock opening catch-up and no-information long baselines. All thresholds were written to run configuration before that wave's computation; later waves were informed by earlier results and are explicitly adaptive.

Screening crosses sampled BBO at a fixed 1-second arrival, without future-update waiting. Screen results are screening estimates, not substitutes for exact event replay. Final diagnostics rebuild quotes from normalized MBP-1 events with the original IOC function. One position and at most one entry intent per day prevent overlapping outcome proliferation. $10/$25 risk variants retain the same exposure cap, stop/target and price/cost assumptions. No rule's gross directional token is represented as a calibrated expected return.

## Executable algorithm
1. Use exact minute endpoints with valid target quotes no older than 2 seconds. Observe 09:31 through 09:45 New York quotes for the opening range; incomplete opening anchors cause abstention.
2. Find the first minute-end close outside that range by 11:30, provided the range is at least 10bp. At the next minute endpoint, enter only if price remains outside the same boundary. No searching for a later favorable quote after an IOC reject.
3. Enter in breakout direction using the Nasdaq ask for buys/bid for sells at modeled arrival; one entry intent per session. Signal availability follows the inherited later-of-exchange/receive clock.
4. Use the minimum of 75 shares, $10,000 exposure, $25 volatility-adjusted risk and 25% displayed decision depth, then verify full-size arrival depth. Stop 80bp, target 160bp, maximum hold 1,800 seconds, session liquidation 90 seconds before close, daily loss cutoff $125. Exits retry a persistent liquidation intention if necessary; unresolved inventory invalidates net results.
5. Base costs: $0.008/share/leg with $0.35 minimum/order, 1bp adverse slippage/leg, crossed venue spread, 10% annualized short borrow prorated by actual holding time. Doubled-cost stress doubles commission/minimum and adverse slippage. These are explicit modeled assumptions, not a claim about a known broker schedule or historical short locates. No midpoint fill or consolidated-liquidity assumption.

At $25 versus $10 risk, signal overlap is {attribution}. Larger size changes depth rejection and exit paths, so pooled improvement is not solely fee amortization. The $25 experiment was adaptive and is not evidence of a newly confirmed edge.

## Leaderboard: every event-level diagnostic
Development numbers from the first three waves are cheap screens; capacity development numbers are full event replay. All evaluation numbers below are event replay. No row is independently validated. Confidence intervals refer to mean daily validation net, including flat sessions; P&L columns are totals in USD.

{md(board[display_cols])}

The machine-readable registry retains every screen result, scenario, trade count, Sharpe/drawdown, cost model, parameters and rejection/advancement reason. `all_experiments_selection_adjustment.csv` uses a joint centered five-day max-statistic bootstrap over this continuation's 43 development portfolios; the tests are descriptive and cannot account for unrecorded historical search. Dependence is resampled jointly by date rather than treating trades as IID. No candidate is promoted based on a raw unadjusted best p-value.

## Candidate performance and failure diagnosis
Pooled April–September 2026:

{md(pooled[['scenario','trades','gross_pnl','net_pnl','fees','spread_cost','slippage','sharpe','max_drawdown','ci_daily_low','ci_daily_high']])}

Development and reused validation kept separate:

{md(period[['period','scenario','trades','net_pnl','ci_daily_low','ci_daily_high']])}

The pooled gross column is a midpoint-reference *accounting benchmark*, never a fill price. Net is from crossed executable quotes minus explicit costs. Fees and small displayed-depth-constrained positions materially reduce expectancy. The screened NVDA compression profit failed reused validation; relative-volume and cross-stock confirmation did not reliably improve the first breakout. Opening-acceptance sizing produced a positive pooled result, but instability across months and negative validation cost stress prevent advancement. Lower-latency or increased size alone is not an alpha explanation.

## Statistical and practical limitations
Confidence intervals include zero; all inference is exploratory. Stage selection, earlier extensive reuse, dependent variants and limited sessions create data-snooping risk. Sharpe is annualized from daily P&L over a short sample and daily-close drawdown understates potential intraday path risk. Independent forward evidence is absent. Nasdaq venue BBO is not NBBO; full-size displayed quotes do not prove a live router could capture liquidity. Impact, short locates, funding access and broker-specific fees remain unverified. Quotes/coverage were prepared by the existing pipeline; no new independent corporate-action feed was obtained. No new MBO queue-fill edge, option-market information or machine-learning improvement is claimed. Thin labels and weak net mechanism evidence do not justify adding a complex model.

## Figures
![Equity and drawdown](../results/autonomous-summary/figures/equity_drawdown.png)

![Leaderboard](../results/autonomous-summary/figures/leaderboard.png)

![Execution sensitivity](../results/autonomous-summary/figures/execution_sensitivity.png)

![Cost decomposition](../results/autonomous-summary/figures/cost_decomposition.png)

## Reproduce and resume
`PYTHONPATH=src python scripts/run_research_loop.py --budget-seconds 1200 --workers 2` runs bounded checkpointed stages and builds this report. Follow README for the cached-data environment. Use `scripts/run_paper_candidate.py` for the frozen candidate; it refuses date ranges at or before the prior-history frontier in forward mode. A diagnostic historical replay must be explicitly labeled. New sessions must be supplied through the existing licensed-data preparation workflow; no additional paid data are requested. There is no live order submission.

## Literature and interpretation
- [Cont, Kukanov & Stoikov: Price Impact of Order Book Events](https://arxiv.org/abs/1011.6402): motivates order-flow/depth mechanisms; explanatory impact is not executable profit.
- [Gould & Bonart: Queue Imbalance as a One-Tick-Ahead Predictor](https://arxiv.org/abs/1512.03492): short-horizon predictability need not pay crossing costs; MBP-1 cannot validate a passive queue.
- [Gao, Han, Li & Zhou: Market Intraday Momentum](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2440866): motivates closing momentum; this study's same-day opening-return adaptation is not an exact replication of their overnight-inclusive market return.
- [Holmberg, Lönnbark & Lundström: Assessing Intraday Opening Range Breakouts](https://doi.org/10.1016/j.frl.2012.09.001): motivates opening price discovery; findings do not transfer automatically to these stocks or this cost model.
- [Bailey & López de Prado: Deflated Sharpe Ratio](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) and [Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf): motivate accounting for the search rather than advertising the largest realized Sharpe. A deflated Sharpe/PBO estimate is not asserted here because the full earlier search count is unknown.

**Conclusion:** the finished algorithm is a research/paper candidate. The data support positive *selected historical net P&L* for some configurations, but not a reliable profitable trading strategy. Preserve the freeze and obtain genuinely new forward outcomes before considering deployment.
'''
    Path('reports/autonomous_research.md').write_text(text)
    (out/'summary.json').write_text(json.dumps(dict(new_signal_configurations=37,capacity_replays=6,independent_validated_candidates=0,best_supported_live_policy='NO_TRADE',paper_candidate=CANDIDATE,pooled_500ms_net=float(candidate_row.net_pnl),pooled_500ms_trades=int(candidate_row.trades),source_hashes=hashes,completed=True),indent=2))
    print('Consolidated registry, leaderboard, paper freeze, figures and research report written.')

if __name__=='__main__':emit()
