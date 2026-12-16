"""Third adaptive wave: session flow persistence, pullbacks and fixed-time inventory release."""
from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import argparse,json,time,hashlib
import numpy as np
import pandas as pd
from ai_hft import autonomous as base

HYPOTHESES={
 'early_momentum_30':(1800,'Information accumulated during the first half hour continues through the next half hour; unlike a shock gate, sample every sufficiently directional open.'),
 'early_momentum_60':(3600,'Opening information diffusion persists over one hour rather than a 30-minute shock path.'),
 'opening_pullback':(1800,'Temporary opposing inventory pressure within an established opening trend provides a continuation entry after price turns back toward the trend.'),
 'midday_reversal':(3600,'Morning inventory demand unwinds near the lunch liquidity lull; fade the immediately preceding hour at noon.'),
 'late_full_reversal':(1200,'Closing inventory reduction reverses the entire intraday stock move, not just the first half hour.'),
 'baseline_long30':(1800,'No directional information: long at 10:00 for 30 minutes provides a same-clock drift baseline.'),
}


def specifications():
    out=[]
    for symbol in ['NVDA','CRWV']:
        for rule,(h,hypothesis) in HYPOTHESES.items():
            out.append(dict(id=symbol+'_'+rule,symbol=symbol,rule=rule,horizon=h,hypothesis=hypothesis,family='baseline' if rule.startswith('baseline') else 'session_flows',parameters=dict(minimum_opening_move_bps=10,stop_bps=80,target_bps=160,max_trades_per_session=1)))
    out.append(dict(id='CRWV_opening_catchup',symbol='CRWV',rule='opening_catchup',horizon=3600,hypothesis='CRWV incompletely reflects an NVDA opening move of at least 20bp: follow NVDA only when CRWV moves at less than half its signed magnitude; session-scale information diffusion, not cointegration.',family='cross_asset_opening',parameters=dict(nvda_minimum_bps=20,response_fraction=.5,stop_bps=80,target_bps=160)))
    return out


def session_signals(frame,spec):
    d=base.features(frame,spec['symbol']);mid=d.mid;local=d.index.tz_convert('America/New_York')
    elapsed=(d.index-frame.index[0]+pd.Timedelta(seconds=1)).total_seconds()/60
    side=pd.Series(np.nan,index=d.index,dtype=float);rule=spec['rule']
    opening=d.loc[(elapsed>=1)&(elapsed<=30)]
    early=np.log(opening.mid.iloc[-1]/opening.mid.iloc[0]) if len(opening)==30 and opening.fresh.all() else np.nan
    if rule.startswith('early_momentum'):
        if abs(early)>=.001:side.loc[elapsed==30]=np.sign(early)
    elif rule=='baseline_long30':side.loc[elapsed==30]=1.
    elif rule=='opening_pullback':
        trend=np.sign(early) if abs(early)>=.001 else np.nan
        minute_move=np.log(mid).diff()
        gate=(elapsed>=35)&(elapsed<=150)&(trend*d.ret5<=-.001)&(trend*minute_move>0)
        side.loc[gate]=trend
    elif rule=='midday_reversal':
        ret=np.log(mid).diff(60);gate=(local.hour==12)&(local.minute==0)&ret.abs().ge(.001)
        side.loc[gate]=-np.sign(ret.loc[gate])
    elif rule=='late_full_reversal':
        if len(opening) and opening.fresh.iloc[0]:
            ret=np.log(mid/opening.mid.iloc[0]);gate=(local.hour==15)&(local.minute==30)&ret.abs().ge(.001)
            side.loc[gate]=-np.sign(ret.loc[gate])
    elif rule=='opening_catchup':
        leader=base.features(frame,'NVDA').loc[opening.index]
        nr=np.log(leader.mid.iloc[-1]/leader.mid.iloc[0]) if len(leader)==30 and leader.fresh.all() else np.nan
        if abs(nr)>=.002 and np.isfinite(early) and np.sign(nr)*early<=.5*abs(nr):side.loc[elapsed==30]=np.sign(nr)
    else:raise ValueError(rule)
    side=side.where(d.fresh & (side.index<frame.index[-1]-pd.Timedelta(seconds=spec['horizon']+base.RISK.liquidation_seconds)))
    good=side.dropna()
    if len(good):side.loc[side.index!=good.index[0]]=np.nan
    return side.reindex(frame.index)


def evaluate(task):
    base.signals=session_signals
    return base.evaluate_day(task)


def stage(out,paths,specs,name,deadline,workers):
    iterator=iter((day,str(path),specs,name,str(out)) for day,path in paths.items() if not (out/'checkpoints'/name/(day+'-daily.csv')).exists())
    with ProcessPoolExecutor(max_workers=workers) as pool:
        running={}
        while time.monotonic()<deadline:
            while len(running)<workers:
                try:task=next(iterator)
                except StopIteration:break
                running[pool.submit(evaluate,task)]=task[0]
            if not running:break
            f=next(as_completed(running));day=running.pop(f);f.result();print(name,day,flush=True)
    return base.aggregate(out,name)


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('results/autonomous-v3'));p.add_argument('--budget-seconds',type=int,default=500);p.add_argument('--workers',type=int,default=2)
    a=p.parse_args();out=a.output;out.mkdir(parents=True,exist_ok=True);started=time.monotonic();deadline=started+a.budget_seconds
    specs=specifications();dev=base.dataset(Path('data/processed/research'),'2026-04-01','2026-07-31');val=base.dataset(Path('data/processed/research'),'2026-08-03','2026-09-30')
    config=dict(specifications=specs,adaptive=True,prior_waves=['autonomous-v1','autonomous-v2'],source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),budget_seconds=a.budget_seconds,chronology='Development April-July; August-September reused exploratory validation; October-November not read; no independent confirmation')
    if (out/'run_config.json').exists() and json.loads((out/'run_config.json').read_text())['source_sha256']!=config['source_sha256']:raise ValueError('Changed source; choose new output directory')
    (out/'run_config.json').write_text(json.dumps(config,indent=2))
    d,t,m=stage(out,dev,specs,'screen',deadline,a.workers);base.register(out,specs,'screen',m)
    ranking=[]
    if d.date.nunique()==len(dev):
        for spec in specs:
            if spec['family']=='baseline':continue
            rows=m.loc[m.recipe.eq(spec['id'])];all_=rows.loc[rows.period.eq('all')].iloc[0];months=rows.loc[rows.period.ne('all')]
            if all_.trades>=10 and not all_.unresolved_sessions:ranking.append((bool((months.net_pnl>0).all()),months.net_pnl.min(),all_.net_pnl,spec['id']))
        chosen=[r[-1] for r in sorted(ranking,reverse=True)[:4]]
        frozen=[s for s in specs if s['id'] in chosen or s['family']=='baseline']
        (out/'frozen_diagnostics.json').write_text(json.dumps(dict(chosen=frozen,ranking=ranking),indent=2))
        if frozen and time.monotonic()<deadline:
            d,t,m=stage(out,val,frozen,'event',deadline,a.workers);base.register(out,frozen,'event',m)
    (out/'checkpoint.json').write_text(json.dumps(dict(status='finished_available_stages',elapsed_seconds=time.monotonic()-started,forward_validation=False),indent=2))

if __name__=='__main__':main()
