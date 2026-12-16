"""One-command bounded resumption of the recorded research library; no hidden background jobs."""
from pathlib import Path
import argparse,hashlib,json,subprocess,sys,time


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--budget-seconds',type=int,default=1200);p.add_argument('--workers',type=int,default=2)
    args=p.parse_args();start=time.monotonic();deadline=start+args.budget_seconds
    out=Path('results/autonomous-summary');out.mkdir(parents=True,exist_ok=True)
    source={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(Path('src/ai_hft').rglob('*.py'))}
    manifest=out/'resume_source.json'
    if manifest.exists() and json.loads(manifest.read_text())!=source:raise ValueError('Sources changed since checkpointed run: archive results/autonomous-* before starting a distinct version; never mix changed rules into old checkpoints.')
    manifest.write_text(json.dumps(source,indent=2))
    stages=[('results/autonomous-v1','scripts/run_autonomous.py'),('results/autonomous-v2','scripts/run_autonomous_refinement.py'),('results/autonomous-v3','scripts/run_autonomous_sessions.py'),('results/autonomous-capacity','scripts/run_autonomous_capacity.py')]
    for folder,script in stages:
        remaining=int(deadline-time.monotonic())
        if remaining<=0:print('Budget reached. Checkpoints retained.');break
        if (Path(folder)/'checkpoint.json').exists():
            status=json.loads((Path(folder)/'checkpoint.json').read_text())
            expected=126 if folder.endswith('capacity') else 42
            stage='capacity' if folder.endswith('capacity') else 'event'
            if len(list((Path(folder)/'checkpoints'/stage).glob('*-daily.csv')))==expected:
                print(folder,'already completed; retaining checkpoint',flush=True);continue
        command=[sys.executable,script]
        command+=['--budget-seconds',str(remaining),'--workers',str(min(args.workers,2))]
        if not folder.endswith('capacity'):command+=['--output',folder]
        subprocess.run(command,check=True)
    if all(len(list((Path(folder)/'checkpoints'/('capacity' if folder.endswith('capacity') else 'event')).glob('*-daily.csv')))==(126 if folder.endswith('capacity') else 42) for folder,_ in stages):
        from ai_hft.autonomous_report import emit
        emit()
    (out/'execution_status.json').write_text(json.dumps(dict(active_processes_after_exit=0,elapsed_seconds=time.monotonic()-start,budget_seconds=args.budget_seconds,independently_validated=False),indent=2))

if __name__=='__main__':main()
