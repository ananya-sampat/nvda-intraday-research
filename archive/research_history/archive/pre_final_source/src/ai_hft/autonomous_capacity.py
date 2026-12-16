"""Final diagnostic: fixed commission amortization at $10 vs $25 trade risk. No changed fill policy."""
from __future__ import annotations
from dataclasses import asdict,replace
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,json,time
import numpy as np
import pandas as pd
from ai_hft import autonomous as base
from ai_hft import autonomous_refinement as refinement
from ai_hft import autonomous_sessions as sessions
from ai_hft.backtest.engine import simulate
from ai_hft.backtest.continuation_audit import arrival_ioc


def specifications():
    originals=[s for s in base.specifications() if s['id']=='NVDA_opening_breakout_15']+[s for s in refinement.specifications() if s['id']=='NVDA_orb15_acceptance']+[s for s in sessions.specifications() if s['id']=='NVDA_early_momentum_30']
    out=[]
    for item in originals:
        for risk in [10,25]:
            s=dict(item);s['id']+=f'_risk{risk}';s['trade_risk']=risk;s['parent_id']=item['id']
            s['hypothesis']='Capacity sensitivity, not a new alpha: fixed minimum commissions consume a large share of small-position gross expectancy; test dollar risk $10 versus $25 without relaxing latency, slippage, depth or capital constraints. '+s['hypothesis']
            out.append(s)
    return out


def evaluate(task):
    day,path,specs,output=task;frame=base.read_features(path);f=base.target_frame(frame,'NVDA')
    context=pd.read_parquet('results/autonomous-v2/opening_context.parquet')
    refinement._CONTEXT={(r['date'],r['symbol']):r for r in context.to_dict('records')}
    events=pd.read_parquet(Path(path).parents[1]/'events'/day/'NVDA.parquet',columns=['ts_event','ts_recv','action','quote_valid','bid','ask','bid_size','ask_size'])
    qs={ms:arrival_ioc(events,f.index,replace(base.BASE,latency_ms=ms)) for ms in [100,500,1000]}
    scenarios={f'ioc_{ms}ms':replace(base.BASE,latency_ms=ms) for ms in [100,500,1000]}
    scenarios['double_cost']=replace(base.BASE,latency_ms=500,fee_per_share=.016,minimum_order_fee=.7,slippage_bps=2)
    daily=[];trades=[]
    for s in specs:
        if s.get('filter'):side=refinement.refined_signals(frame,s)
        elif s['rule']=='early_momentum_30':side=sessions.session_signals(frame,s)
        else:side=base.signals(frame,s)
        risk=replace(base.RISK,risk_per_trade=s['trade_risk'])
        for label,ex in scenarios.items():
            t,info=simulate(f,qs[ex.latency_ms],side,day,s['horizon'],ex,risk,signal_exits=False,direction_only=True)
            tags=dict(recipe=s['id'],scenario=label,stage='capacity',symbol='NVDA')
            daily.append({**info,**tags})
            for row in t:
                row.pop('expected_edge_bps',None);trades.append({**row,**tags})
    folder=Path(output)/'checkpoints/capacity';folder.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(daily).to_csv(folder/(day+'-daily.csv'),index=False)
    pd.DataFrame(trades if trades else [],columns=list(trades[0]) if trades else ['date','recipe','scenario','net_pnl']).to_csv(folder/(day+'-trades.csv'),index=False)
    return day


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--budget-seconds',type=int,default=400);parser.add_argument('--workers',type=int,default=2);args=parser.parse_args()
    out=Path('results/autonomous-capacity');out.mkdir(parents=True,exist_ok=True);specs=specifications()
    config=dict(specifications=specs,execution=asdict(base.BASE),base_risk=asdict(base.RISK),hypothesis='Changing size can amortize fixed fees but cannot establish new statistical alpha; all dates reused and larger risk reported explicitly.',forward_validation=False)
    (out/'run_config.json').write_text(json.dumps(config,indent=2))
    paths=base.dataset(Path('data/processed/research'),'2026-04-01','2026-09-30');started=time.monotonic();deadline=started+args.budget_seconds
    tasks=iter((day,str(path),specs,str(out)) for day,path in paths.items() if not (out/'checkpoints/capacity'/(day+'-daily.csv')).exists())
    with ProcessPoolExecutor(max_workers=min(args.workers,2)) as pool:
        running={}
        while time.monotonic()<deadline:
            while len(running)<min(args.workers,2):
                try:task=next(tasks)
                except StopIteration:break
                running[pool.submit(evaluate,task)]=task[0]
            if not running:break
            f=next(as_completed(running));day=running.pop(f);f.result();print(day,flush=True)
    d,t,m=base.aggregate(out,'capacity');base.register(out,specs,'capacity',m)
    registry=out/'experiment_registry.jsonl';rows=[json.loads(s) for s in registry.read_text().splitlines()]
    for row in rows:
        row['evaluation_period']='April-September 2026, all previously examined; report development and reused validation separately'
        row['risk']['risk_per_trade']=row['parameters']['trade_risk']
    registry.write_text(''.join(json.dumps(r,allow_nan=False)+'\n' for r in rows))
    (out/'checkpoint.json').write_text(json.dumps(dict(status='finished_available_stages',elapsed_seconds=time.monotonic()-started,completed_sessions=d.date.nunique(),forward_validation=False),indent=2))

if __name__=='__main__':main()
