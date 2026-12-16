"""Bounded, checkpointed exploratory rule research on reused Databento history."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from pathlib import Path
import hashlib
import json
import os
import time
import numpy as np
import pandas as pd

from ai_hft.backtest.engine import simulate
from ai_hft.backtest.execution import Execution
from ai_hft.backtest.continuation_audit import arrival_ioc
from ai_hft.backtest.metrics import summary, block_interval, selection_adjusted_probability
from ai_hft.strategy.risk import Risk

OUT = Path('results/autonomous')
BASE = Execution(latency_ms=1000,max_wait_ms=0,fee_per_share=.008,slippage_bps=1.,minimum_order_fee=.35,short_borrow_annual=.10)
RISK = replace(Risk(),stop_bps=80,target_bps=160)
SEED=20261123
RULES = {
 'opening_breakout_15':(1800,'Opening price discovery: first break of a 15-minute range persists.'),
 'opening_breakout_30':(3600,'Longer opening auction digestion: break of 30-minute range persists.'),
 'opening_failure':(900,'Failed opening discovery: return inside the broken 15-minute range reverses.'),
 'early_reversal':(1800,'Individual-stock opening inventory pressure reverses after first half hour.'),
 'late_momentum':(1200,'Late rebalancing demand continues the first half-hour direction.'),
 'late_reversal':(1200,'Individual-stock late inventory unwinding reverses the opening direction.'),
 'compression_breakout':(1800,'A low-volatility compression followed by a range break starts a new trend.'),
 'flow_absorption':(600,'Strong aggressive flow without price progress indicates resistance/absorption; fade flow.'),
}


def specifications():
    return [dict(id=f'{symbol}_{rule}',symbol=symbol,rule=rule,horizon=h,hypothesis=hypothesis,
                 family=rule.split('_')[0],parameters=dict(range_minutes=15 if rule!='opening_breakout_30' else 30,stop_bps=80,target_bps=160,max_trades_per_session=1))
            for symbol in ['NVDA','CRWV'] for rule,(h,hypothesis) in RULES.items()]


def features(frame,symbol):
    """Sample exact minute endpoints; never resample.last through missing quotes."""
    key=symbol.lower();minute=frame.loc[frame.index.second==0].copy()
    mid=minute[key+'_mid'];other='nvda' if key=='crwv' else 'crwv'
    r=np.log(mid).diff()
    diag=pd.DataFrame(index=minute.index)
    diag['mid']=mid
    diag['ret5']=np.log(mid).diff(5);diag['ret30']=np.log(mid).diff(30)
    diag['rv5']=np.sqrt(r.pow(2).rolling(5,min_periods=5).mean())
    diag['rv30_prior']=np.sqrt(r.pow(2).shift(5).rolling(30,min_periods=25).mean())
    diag['prior15high']=mid.shift(1).rolling(15,min_periods=15).max()
    diag['prior15low']=mid.shift(1).rolling(15,min_periods=15).min()
    prefix=frame[key+'_buy_volume'].resample('1min',closed='right',label='right').sum()
    suffix=frame[key+'_sell_volume'].resample('1min',closed='right',label='right').sum()
    known=(prefix+suffix).rolling(5).sum()
    total=frame[key+'_volume'].resample('1min',closed='right',label='right').sum().rolling(5).sum()
    diag['pressure']=(prefix-suffix).rolling(5).sum()/known.where(known>0)
    diag['known_fraction']=known/total.where(total>0)
    diag['rv']=np.sqrt(r.pow(2).rolling(30,min_periods=10).mean())
    diag['fresh']=mid.notna() & minute[key+'_quote_age_ms'].le(2000) & minute[key+'_quote_valid'].eq(True)
    diag['other_ret30']=np.log(minute[other+'_mid']).diff(30)
    return diag


def signals(frame,spec):
    """One entry intent per session, fixed ex-ante rules. Failed fills are not retried."""
    d=features(frame,spec['symbol']);mid=d.mid;local=d.index.tz_convert('America/New_York')
    elapsed=(d.index-frame.index[0]+pd.Timedelta(seconds=1)).total_seconds()/60
    rule=spec['rule'];side=pd.Series(np.nan,index=d.index,dtype=float)
    opening=mid.loc[(elapsed>=1)&(elapsed<=30)]
    opening_return=np.log(opening.iloc[-1]/opening.iloc[0]) if len(opening)==30 and opening.notna().all() else np.nan
    if rule.startswith('opening_breakout') or rule=='opening_failure':
        minutes=30 if rule.endswith('30') else 15
        sample=mid.loc[elapsed<=minutes]
        if len(sample)<minutes or sample.isna().any():return side.reindex(frame.index)
        upper,lower=sample.max(),sample.min()
        width=10000*np.log(upper/lower)
        if width<10:return side.reindex(frame.index)
        after=(elapsed>minutes)&(elapsed<=120)
        if rule=='opening_failure':
            breached=0
            for t,p in mid.loc[after].items():
                if not np.isfinite(p):continue
                if breached and lower < p < upper:
                    side.loc[t]=-breached;break
                if p>upper:breached=1
                elif p<lower:breached=-1
        else:
            side.loc[after & mid.gt(upper)]=1;side.loc[after & mid.lt(lower)]=-1
    elif rule=='early_reversal':
        side.loc[elapsed==30]=-np.sign(opening_return) if abs(opening_return)>=.001 else np.nan
    elif rule in ['late_momentum','late_reversal']:
        # Same-day-only adaptation; does not use unavailable previous close or claim exact literature replication.
        side.loc[(local.hour==15)&(local.minute==30)]=(1 if rule=='late_momentum' else -1)*np.sign(opening_return) if abs(opening_return)>=.001 else np.nan
    elif rule=='compression_breakout':
        gate=(d.rv5 < .7*d.rv30_prior)&(elapsed>=60)&(elapsed<=300)
        side.loc[gate & mid.gt(d.prior15high)]=1
        side.loc[gate & mid.lt(d.prior15low)]=-1
    elif rule=='flow_absorption':
        gate=(d.pressure.abs()>=.5)&(d.known_fraction>=.25)&(d.ret5*d.pressure<0)&(elapsed>=30)&(local.minute%5==0)
        side.loc[gate]=-np.sign(d.pressure.loc[gate])
    else:raise ValueError('Unknown rule '+rule)
    side=side.where(d.fresh)
    side=side.where(side.index < frame.index[-1]-pd.Timedelta(seconds=spec['horizon']+RISK.liquidation_seconds))
    eligible=side.dropna()
    if len(eligible):side.loc[side.index!=eligible.index[0]]=np.nan
    return side.reindex(frame.index)


def target_frame(frame,symbol):
    """Adapt target symbol to the existing single-instrument CRWV engine interface."""
    key=symbol.lower();f=frame.copy()
    if symbol=='NVDA':
        f=f.rename(columns={c:('crwv_'+c[5:] if c.startswith('nvda_') else 'nvda_'+c[5:] if c.startswith('crwv_') else c) for c in f})
    rv=features(frame,symbol).rv
    f['crwv_rv_60s']=rv.reindex(f.index,method='ffill')
    return f


def sampled_ioc(frame,execution):
    """Cheap fixed-1s crossed-BBO screen, never midpoint fill or wait-for-update."""
    arrival=frame.index+pd.Timedelta(milliseconds=execution.latency_ms)
    source=frame.reindex(arrival)
    q=source[['crwv_bid','crwv_ask','crwv_bid_size','crwv_ask_size']].copy()
    q.columns=['bid','ask','bid_size','ask_size'];q.index=frame.index
    good=source.crwv_quote_valid.eq(True).to_numpy() & source.crwv_quote_age_ms.le(2000).to_numpy()
    q.loc[~good,:]=np.nan
    q['arrival']=arrival;q['observed']=arrival.where(good)
    return q


def read_features(path):
    names=['mid','bid','ask','bid_size','ask_size','quote_age_ms','quote_valid','buy_volume','sell_volume','volume','volatility_percentile','ret_1s','spread_bps']
    return pd.read_parquet(path,columns=[f'{s}_{c}' for s in ['nvda','crwv'] for c in names])


def evaluate_day(task):
    day,path,recipes,stage,output=task
    os.environ.setdefault('OMP_NUM_THREADS','1')
    frame=read_features(path)
    daily=[];trades=[]
    for symbol in sorted({s['symbol'] for s in recipes}):
        f=target_frame(frame,symbol)
        if stage=='screen':scenarios={'screen_1000ms':BASE};quote_sets={1000:sampled_ioc(f,BASE)}
        else:
            scenarios={f'ioc_{ms}ms':replace(BASE,latency_ms=ms) for ms in [100,500,1000]}
            scenarios['double_cost']=replace(BASE,latency_ms=500,fee_per_share=.016,slippage_bps=2.,minimum_order_fee=.70)
            scenarios['long_only']=replace(BASE,latency_ms=500,short_allowed=False)
            events=pd.read_parquet(Path(path).parents[1]/'events'/day/(symbol+'.parquet'),columns=['ts_event','ts_recv','action','quote_valid','bid','ask','bid_size','ask_size'])
            quote_sets={ms:arrival_ioc(events,f.index,replace(BASE,latency_ms=ms)) for ms in [100,500,1000]}
        for spec in [s for s in recipes if s['symbol']==symbol]:
            side=signals(frame,spec)
            for scenario,execution in scenarios.items():
                t,info=simulate(f,quote_sets[execution.latency_ms],side,day,spec['horizon'],execution,RISK,candidate=side.notna(),signal_exits=False,direction_only=True)
                tags=dict(recipe=spec['id'],symbol=symbol,stage=stage,scenario=scenario)
                daily.append({**info,**tags,'signals':int(side.notna().sum())})
                for row in t:
                    row.pop('expected_edge_bps',None)
                    trades.append({**row,**tags})
    folder=Path(output)/'checkpoints'/stage;folder.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(daily).to_csv(folder/(day+'-daily.csv'),index=False)
    pd.DataFrame(trades if trades else [],columns=list(trades[0]) if trades else ['date','recipe','scenario','net_pnl']).to_csv(folder/(day+'-trades.csv'),index=False)
    return day


def dataset(root,start,end):
    files={p.stem:p for p in root.glob('**/features/*.parquet') if start<=p.stem<=end and not any(x.startswith('.') for x in p.relative_to(root).parts)}
    return dict(sorted(files.items()))


def aggregate(out,stage):
    daily=pd.concat([pd.read_csv(p) for p in sorted((out/'checkpoints'/stage).glob('*-daily.csv'))],ignore_index=True)
    trades=pd.concat([pd.read_csv(p) for p in sorted((out/'checkpoints'/stage).glob('*-trades.csv'))],ignore_index=True)
    rows=[]
    for (recipe,scenario),d in daily.groupby(['recipe','scenario']):
        for period,dd in [('all',d)]+list(d.groupby(d.date.str[:7])):
            tt=trades.loc[trades.recipe.eq(recipe)&trades.scenario.eq(scenario)&trades.date.isin(dd.date)]
            stats=summary(dd.sort_values('date'),tt,RISK.capital)
            lo,hi=block_interval(dd.sort_values('date').net_pnl.to_numpy(),SEED)
            rows.append(dict(recipe=recipe,scenario=scenario,period=period,stage=stage,**stats,ci_daily_low=lo,ci_daily_high=hi))
    metrics=pd.DataFrame(rows)
    folder=out/stage;folder.mkdir(exist_ok=True)
    daily.to_csv(folder/'daily.csv',index=False);trades.to_csv(folder/'trades.csv',index=False);metrics.to_csv(folder/'metrics.csv',index=False)
    panel=daily.loc[daily.scenario.eq('screen_1000ms')].copy()
    if len(panel):selection_adjusted_probability(panel).to_csv(folder/'selection-adjustment.csv')
    return daily,trades,metrics


def register(out,specs,stage,metrics):
    path=out/'experiment_registry.jsonl'
    existing=[json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    existing=[x for x in existing if not (x.get('stage')==stage and x.get('experiment_id') in {s['id'] for s in specs})]
    for spec in specs:
        rows=metrics.loc[metrics.recipe.eq(spec['id'])]
        result=rows.replace({np.nan:None}).to_dict('records')
        base=rows.loc[rows.period.eq('all')].iloc[0]
        reason='Diagnostic only; development/exploratory validation are reused history; new forward sessions required.'
        if not np.isfinite(base.net_pnl):reason='Rejected: unresolved inventory invalidates net performance.'
        elif base.net_pnl<=0:reason='Rejected: negative after-cost net P&L in base diagnostic.'
        elif base.trades<30:reason='Insufficient trade count; exploratory candidate only.'
        existing.append(dict(experiment_id=spec['id'],hypothesis=spec['hypothesis'],strategy_family=spec['family'],parameters=spec,dataset='Databento XNAS.ITCH MBP-1, existing causally prepared cache',stage=stage,training_period='2026-04-01/2026-07-31: no fitted model; fixed rules screened here',evaluation_period='development' if stage=='screen' else '2026-08-03/2026-09-30 exploratory reused validation',status='not_independently_validated',execution=asdict(BASE),risk=asdict(RISK),results=result,reason=reason))
    path.write_text(''.join(json.dumps(x,allow_nan=False)+'\n' for x in existing))


def parallel_stage(out,paths,specs,stage,workers,deadline):
    pending=[]
    for day,path in paths.items():
        saved=out/'checkpoints'/stage/(day+'-daily.csv')
        if saved.exists():continue
        pending.append((day,str(path),specs,stage,str(out)))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        running={};iterator=iter(pending)
        while time.monotonic()<deadline:
            while len(running)<workers:
                try:task=next(iterator)
                except StopIteration:break
                future=pool.submit(evaluate_day,task);running[future]=task[0]
            if not running:break
            done=next(as_completed(running));day=running.pop(done);done.result()
            print(f'{stage}: {day} checkpoint complete',flush=True)
        # Only bounded in-flight work remains; executor joins before returning.
    return aggregate(out,stage)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUT);parser.add_argument('--budget-seconds',type=int,default=1200);parser.add_argument('--workers',type=int,default=2)
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    start=time.monotonic();deadline=start+args.budget_seconds
    specs=specifications();root=Path('data/processed/research')
    config=dict(specifications=specs,seed=SEED,budget_seconds=args.budget_seconds,workers=args.workers,execution=asdict(BASE),risk=asdict(RISK),chronology=dict(development=['2026-04-01','2026-07-31'],exploratory_validation=['2026-08-03','2026-09-30'],previously_examined=['2026-10-01','2026-11-20'],forward='Only genuinely new sessions; none used in this run'),source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    config_path=out/'run_config.json'
    if config_path.exists():
        old=json.loads(config_path.read_text())
        if old['specifications']!=specs or old['source_sha256']!=config['source_sha256']:raise ValueError('Resume source/specification differs; use a new output directory')
    config_path.write_text(json.dumps(config,indent=2))
    dev=dataset(root,'2026-04-01','2026-07-31');validation=dataset(root,'2026-08-03','2026-09-30')
    (out/'data_manifest.json').write_text(json.dumps({day:dict(path=str(p),bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for day,p in {**dev,**validation}.items()},indent=2))
    daily,trades,metrics=parallel_stage(out,dev,specs,'screen',args.workers,deadline)
    register(out,specs,'screen',metrics)
    complete=len(set(daily.date))==len(dev)
    candidates=[]
    if complete:
        for spec in specs:
            m=metrics.loc[metrics.recipe.eq(spec['id'])]
            all_=m.loc[m.period.eq('all')].iloc[0];monthly=m.loc[~m.period.eq('all')]
            if not all_.unresolved_sessions and all_.trades>=15:
                candidates.append((bool((monthly.net_pnl>0).all()),monthly.net_pnl.min(),all_.net_pnl,spec['id']))
        chosen=[x[3] for x in sorted(candidates,reverse=True)[:4]]
        frozen=[s for s in specs if s['id'] in chosen]
        (out/'frozen_diagnostics.json').write_text(json.dumps(dict(chosen=frozen,selection='Rank by positive-every-development-month gate, then worst month, then net; top four diagnostic replays even if gate fails. No independent confirmation.',ranking=candidates),indent=2))
        if frozen and time.monotonic()<deadline:
            vd,vt,vm=parallel_stage(out,validation,frozen,'event',args.workers,deadline)
            register(out,frozen,'event',vm)
    (out/'checkpoint.json').write_text(json.dumps(dict(status='completed_available_stages',elapsed_seconds=time.monotonic()-start,development_complete=complete,forward_validation=False),indent=2))
    print('Research stages finished; no process continues after command exit.',flush=True)


if __name__=='__main__':main()
