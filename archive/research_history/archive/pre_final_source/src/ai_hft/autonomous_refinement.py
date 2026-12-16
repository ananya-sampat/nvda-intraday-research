"""Adaptive second wave: opening discovery filters, all periods remain exploratory."""
from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import argparse,json,time,hashlib
import numpy as np
import pandas as pd
from ai_hft import autonomous as base

ORIGINAL_SIGNALS=base.signals
HYPOTHESES={
 'relative_volume':'Opening breakouts are informative on unusually active sessions: opening 15-minute volume > trailing 20-session median (at least 10 past sessions).',
 'market_confirmation':'Opening discovery shared by NVDA and CRWV is more likely information-driven than a stock-only range break.',
 'auction_pressure':'Opening aggressive flow aligned with breakout direction identifies persistent demand rather than a transient price print.',
 'acceptance':'One full additional minute outside the opening range confirms acceptance rather than a transient first boundary crossing.',
}


def specifications():
    specs=[]
    for symbol in ['NVDA','CRWV']:
        for filter_,hypothesis in HYPOTHESES.items():
            specs.append(dict(id=symbol+'_orb15_'+filter_,symbol=symbol,rule='opening_breakout_15',filter=filter_,family='conditional_opening_discovery',horizon=1800,hypothesis=hypothesis,parameters=dict(range_minutes=15,hold_seconds=1800,filter=filter_,relative_volume_cutoff=1.,minimum_past_sessions=10,stop_bps=80,target_bps=160)))
    return specs


def opening_context(paths):
    records=[]
    for day,path in paths.items():
        f=base.read_features(path);elapsed=(f.index-f.index[0]+pd.Timedelta(seconds=1)).total_seconds()
        mask=elapsed<=900
        for symbol in ['NVDA','CRWV']:
            s=symbol.lower();v=f.loc[mask,s+'_volume'].sum()
            buy=f.loc[mask,s+'_buy_volume'].sum();sell=f.loc[mask,s+'_sell_volume'].sum()
            records.append(dict(date=day,symbol=symbol,volume=float(v),pressure=float((buy-sell)/(buy+sell)) if buy+sell>0 else None,known_fraction=float((buy+sell)/v) if v>0 else None))
    context=pd.DataFrame(records).sort_values(['symbol','date'])
    context['prior_median_volume']=context.groupby('symbol').volume.transform(lambda x:x.shift().rolling(20,min_periods=10).median())
    context['relative_volume']=context.volume/context.prior_median_volume
    return context


_CONTEXT={}

def refined_signals(frame,spec):
    side=ORIGINAL_SIGNALS(frame,spec);active=side.dropna()
    if active.empty:return side
    t=active.index[0];direction=active.iloc[0];symbol=spec['symbol'];day=str(t.date());key=symbol.lower()
    context=_CONTEXT[(day,symbol)]
    if spec['filter']=='relative_volume':
        if not context.get('relative_volume',np.nan)>1:return side*np.nan
    elif spec['filter']=='auction_pressure':
        if not context.get('known_fraction',0)>=.25 or not direction*context.get('pressure',0)>=.1:return side*np.nan
    elif spec['filter']=='market_confirmation':
        other='nvda' if symbol=='CRWV' else 'crwv';d=base.features(frame,'NVDA' if symbol=='CRWV' else 'CRWV')
        elapsed=(d.index-frame.index[0]+pd.Timedelta(seconds=1)).total_seconds()/60
        opening=d.loc[(elapsed>=1)&(elapsed<=15)]
        if len(opening)!=15 or not opening.fresh.all() or direction*np.log(opening.mid.iloc[-1]/opening.mid.iloc[0])<=0:return side*np.nan
    elif spec['filter']=='acceptance':
        delayed=t+pd.Timedelta(minutes=1)
        if delayed not in side.index or delayed>=frame.index[-1]-pd.Timedelta(seconds=spec['horizon']+base.RISK.liquidation_seconds):return side*np.nan
        d=base.features(frame,symbol);elapsed=(d.index-frame.index[0]+pd.Timedelta(seconds=1)).total_seconds()/60
        first=d.loc[elapsed<=15,'mid']
        p=d.loc[delayed,'mid'] if delayed in d.index else np.nan
        if not np.isfinite(p) or not d.loc[delayed,'fresh'] or not (p>first.max() if direction>0 else p<first.min()):return side*np.nan
        side[:]=np.nan;side.loc[delayed]=direction
    return side


def evaluate(task):
    day,path,specs,stage,out=task
    global _CONTEXT
    rows=pd.read_parquet(Path(out)/'opening_context.parquet')
    _CONTEXT={(r['date'],r['symbol']):r for r in rows.to_dict('records')}
    base.signals=refined_signals
    return base.evaluate_day(task)


def stage(out,paths,specs,name,deadline,workers):
    tasks=[(day,str(path),specs,name,str(out)) for day,path in paths.items() if not (out/'checkpoints'/name/(day+'-daily.csv')).exists()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        iterator=iter(tasks);running={}
        while time.monotonic()<deadline:
            while len(running)<workers:
                try:task=next(iterator)
                except StopIteration:break
                running[pool.submit(evaluate,task)]=task[0]
            if not running:break
            future=next(as_completed(running));day=running.pop(future);future.result();print(name,day,flush=True)
    return base.aggregate(out,name)


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('results/autonomous-v2'));p.add_argument('--budget-seconds',type=int,default=600);p.add_argument('--workers',type=int,default=2)
    args=p.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True);start=time.monotonic();deadline=start+args.budget_seconds
    specs=specifications();dev=base.dataset(Path('data/processed/research'),'2026-04-01','2026-07-31');val=base.dataset(Path('data/processed/research'),'2026-08-03','2026-09-30')
    config=dict(specifications=specs,adaptive=True,prior_wave='autonomous-v1',source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),selection='April-July only ranking; August-September reused exploratory; refinements informed by wave1 diagnostics; no pristine holdout',budget_seconds=args.budget_seconds)
    if (out/'run_config.json').exists() and json.loads((out/'run_config.json').read_text())['source_sha256']!=config['source_sha256']:raise ValueError('Changed source; use new output')
    (out/'run_config.json').write_text(json.dumps(config,indent=2))
    context=out/'opening_context.parquet'
    if not context.exists():opening_context({**dev,**val}).to_parquet(context,index=False)
    daily,trades,metrics=stage(out,dev,specs,'screen',deadline,args.workers);base.register(out,specs,'screen',metrics)
    ranking=[]
    if daily.date.nunique()==len(dev):
        for spec in specs:
            m=metrics.loc[metrics.recipe.eq(spec['id'])];a=m.loc[m.period.eq('all')].iloc[0];months=m.loc[m.period.ne('all')]
            if a.trades>=10 and not a.unresolved_sessions:ranking.append((bool((months.net_pnl>0).all()),months.net_pnl.min(),a.net_pnl,spec['id']))
        chosen=[x[-1] for x in sorted(ranking,reverse=True)[:4]];frozen=[s for s in specs if s['id'] in chosen]
        (out/'frozen_diagnostics.json').write_text(json.dumps(dict(chosen=frozen,ranking=ranking),indent=2))
        if frozen and time.monotonic()<deadline:
            vd,vt,vm=stage(out,val,frozen,'event',deadline,args.workers);base.register(out,frozen,'event',vm)
    (out/'checkpoint.json').write_text(json.dumps(dict(elapsed_seconds=time.monotonic()-start,status='finished_available_stages',forward_validation=False),indent=2))

if __name__=='__main__':main()
