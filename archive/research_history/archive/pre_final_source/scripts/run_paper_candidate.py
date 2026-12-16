"""Replay the frozen diagnostic candidate; forward mode refuses previously examined dates."""
from pathlib import Path
import argparse,hashlib,json
from dataclasses import replace
import pandas as pd
from ai_hft import autonomous as base
from ai_hft import autonomous_refinement as rules
from ai_hft.backtest.execution import Execution
from ai_hft.backtest.continuation_audit import arrival_ioc
from ai_hft.backtest.engine import simulate
from ai_hft.strategy.risk import Risk


def allowed(start,frontier,diagnostic=False):
    if not diagnostic and start<=frontier:raise ValueError('Forward evaluation requires genuinely new dates after the previously examined history frontier.')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--freeze',type=Path,default=Path('results/autonomous-summary/paper_candidate.json'));p.add_argument('--start',required=True);p.add_argument('--end',required=True);p.add_argument('--diagnostic',action='store_true');p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();frozen=json.loads(a.freeze.read_text());allowed(a.start,frozen['previously_examined_through'],a.diagnostic)
    if a.end<a.start:raise ValueError('End precedes start')
    for file,digest in frozen['source_sha256'].items():
        if hashlib.sha256(Path(file).read_bytes()).hexdigest()!=digest:raise ValueError('Frozen source mismatch: '+file)
    paths=base.dataset(Path('data/processed/research'),a.start,a.end)
    if not paths:raise ValueError('No prepared actual sessions for requested dates; no synthetic or old-data fallback')
    a.output.mkdir(parents=True,exist_ok=False)
    if not a.diagnostic:
        claims=Path('results/autonomous-summary/forward_session_claims');claims.mkdir(parents=True,exist_ok=True)
        for day in paths:
            with (claims/(day+'.json')).open('x') as claim:
                json.dump(dict(status='reserved_for_first_forward_evaluation',date=day,output=str(a.output)),claim)
    daily=[];trades=[];execution=Execution(**frozen['execution']);risk=Risk(**frozen['risk']);spec=frozen['specification']
    for day,path in paths.items():
        frame=base.read_features(path);target=base.target_frame(frame,'NVDA')
        # Acceptance does not consume volume context; populate the inherited interface with observed opening aggregates only.
        opened=frame.index[0]-pd.Timedelta(seconds=1);mask=frame.index<=opened+pd.Timedelta(minutes=15)
        rules._CONTEXT[(day,'NVDA')]={'volume':float(frame.loc[mask,'nvda_volume'].sum())}
        side=rules.refined_signals(frame,spec)
        events=pd.read_parquet(path.parents[1]/'events'/day/'NVDA.parquet',columns=['ts_event','ts_recv','action','quote_valid','bid','ask','bid_size','ask_size'])
        quotes=arrival_ioc(events,frame.index,execution)
        t,d=simulate(target,quotes,side,day,spec['horizon'],execution,risk,signal_exits=False,direction_only=True)
        daily.append(d);trades.extend(t)
    pd.DataFrame(daily).to_csv(a.output/'daily.csv',index=False);pd.DataFrame(trades).to_csv(a.output/'trades.csv',index=False)
    (a.output/'provenance.json').write_text(json.dumps(dict(mode='previously_examined_diagnostic' if a.diagnostic else 'new_session_forward',freeze_sha256=hashlib.sha256(a.freeze.read_bytes()).hexdigest(),input_sha256={day:hashlib.sha256(path.read_bytes()).hexdigest() for day,path in paths.items()},deployable=False),indent=2))

if __name__=='__main__':main()
