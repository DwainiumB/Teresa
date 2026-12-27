"""Equal-time, fixed-worker benchmark of the unified Kinoko optimizer."""
from pathlib import Path
from types import SimpleNamespace
from collections import defaultdict
from datetime import datetime
from contextlib import redirect_stdout
from time import perf_counter
import argparse, csv, hashlib, json, random, shutil, statistics, sys, traceback
import optimizer
import adaptive
from contextlib import ExitStack
from cpu_engine import CpuEngine, KSW, search_session
from gamefiles import HERE
import islands
import rolling
import driving
from refine import verified_input,verify
from names import COURSES, VEHICLES, CHARACTERS
from rkg import parse_rkg

ROOT=Path(HERE)

class Deadline(Exception):
    pass

class Budget:
    def __init__(self, seconds, ghost, ms, exact_ms):
        self.exact_ms=exact_ms
        self.frames=0
        self.path,self.ms=ghost,ms
        self.stage=self.winner="input"
        self.start=perf_counter()
        self.end=self.start+seconds

    def check(self):
        if perf_counter()>=self.end:
            raise Deadline

    def offer(self,path,ms,exact_ms):
        self.check()
        if (ms,exact_ms)<(self.ms,self.exact_ms):
            self.exact_ms=exact_ms
            self.path,self.ms,self.winner=path,ms,self.stage

def trial(a, folder, ghost, ms, seed, mode):
    folder.mkdir()
    cycles=0
    with ExitStack() as stack, (folder/'search.log').open('x') as log, redirect_stdout(log):
        if mode == 'adaptive':
            planner = adaptive.Allocator()
            fp = stack.enter_context((folder/'allocation.csv').open('x', newline=''))
            writer = adaptive.trace(fp)
        stack.enter_context(search_session())
        initial=verified_input(ghost,ms).exact_ms
        budget=Budget(a.seconds,ghost,ms,initial)
        if mode == 'adaptive':
            from sections import Sections
            budget.sections = Sections(stack.enter_context((folder/'sections.csv').open('x',newline='')))
        CpuEngine.budget=budget
        try:
            while True:
                budget.check()
                config=SimpleNamespace(inputs=[str(budget.path)],mode=mode,effort='quick',
                    top_ghosts=1,beam=a.beam,workers=a.workers,passes=getattr(a,"passes",None) or 1,samples=a.samples,
                    seed=seed+cycles*100003,wide=a.wide,gates=getattr(a,"gates",True),physics=getattr(a,"physics",True),**rolling.options(a),**islands.options(a),limit=a.limit,last=getattr(a,"last",0),dedup=a.dedup,
                    out=folder/f'cycle-{cycles}')
                if mode == 'adaptive':
                    config.seed = seed
                    adaptive.execute(config,budget,planner,writer,optimizer.run)
                    fp.flush()
                else:
                    optimizer.run(config,budget)
                cycles+=1
        except Deadline:
            pass
        finally:
            CpuEngine.budget=None
    elapsed=perf_counter()-budget.start
    final=folder/'verified.rkg'
    shutil.copyfile(budget.path,final)
    verify(final,budget.ms,budget.exact_ms)
    return dict(input_exact_ms=initial,finish_exact_ms=budget.exact_ms,saved_exact_ms=initial-budget.exact_ms,
                finish_ms=budget.ms,saved_ms=ms-budget.ms,winning_stage=budget.winner,
                cutoff_stage=budget.stage,cycles=cycles,elapsed_s=round(elapsed,4),
                frames=budget.frames,verified=True)

def stamp(ms):
    return f'{ms//60000}:{ms%60000/1000:06.3f}'

def gain(row):
    return float(row.get('saved_exact_ms') or row['saved_ms'])

def summarize(folder):
    folder=Path(folder)
    options=json.loads((folder/'config.json').read_text())['args']
    with (folder/'results.csv').open(newline='') as fp:
        rows=list(csv.DictReader(fp))
    valid=[r for r in rows if r['verified']=='True']
    if not valid: raise ValueError('No verified results')
    seeds=options['seeds']
    groups=defaultdict(dict)
    for r in valid:
        groups[r['mode'],r['track'],r['vehicle'],r['case']][int(r['seed'])]=r
    seconds=[float(r['elapsed_s']) for r in valid]
    report=['# Kinoko optimizer benchmark','',
        f"{len(valid)} of {len(rows)} logged trials passed independent Kinoko replay. Each trial had {options['seconds']} seconds and {options['workers']} workers. Observed duration including shutdown ranged from {min(seconds):.3f} to {max(seconds):.3f} seconds. Only verified improvements offered before the deadline counted.",'',
        f"Beam width {options['beam']}, {options['dedup']} selection, {options['samples']} proposals per window, correction limit {options['limit']}, wide recovery {options['wide']}. One pass per local stage. Each completed cycle restarted from its best result with a new seed.",'',
        'Savings use fractional crossing times when available. Input and best times use the official RKG clock. Input ghosts vary in route, character and quality. These results measure optimizer gains on these ghosts and cannot isolate vehicle effects.','']
    for mode in options['modes']:
        runs=[r for r in valid if r['mode']==mode]
        if not runs:continue
        saved=[gain(r) for r in runs]
        report.extend([f'## {mode.title()}','',
            f"{sum(v>0 for v in saved)}/{len(saved)} improved. Mean savings {statistics.mean(saved):.6f} ms. Median {statistics.median(saved):.6f} ms. {sum(int(r['cycles'])>0 for r in runs)} completed at least one full cycle.",''])
        columns=['Track','Vehicle','Input']+[f'Seed {s} (ms)' for s in seeds]+['Mean (ms)','Best time']
        report.extend([' | '.join(columns),' | '.join(['---']*len(columns))])
        for (m,track,vehicle,case),entries in sorted(groups.items()):
            if m!=mode: continue
            ms=int(next(iter(entries.values()))['input_ms'])
            gains=[gain(v) for v in entries.values()]
            report.append(' | '.join([track,vehicle,stamp(ms)]+[f"{gain(entries[s]):.6f}" if s in entries else 'missing' for s in seeds]+[f'{statistics.mean(gains):.6f}',stamp(min(int(row['finish_ms']) for row in entries.values()))]))
        report.append('')
    report.append('The CSV contains input identifiers, seed, elapsed time, simulated frames, completed cycles and the stage that delivered the retained time. Verification covers Kinoko only.')
    text='\n'.join(report)
    (folder/'Summary.md').write_text(text,encoding='utf8')
    print(text)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cases',type=Path,default=ROOT/'suite-inputs')
    ap.add_argument('--out',type=Path,default=ROOT/'runs'/datetime.now().strftime('suite-%Y%m%d-%H%M%S-%f'))
    ap.add_argument('--seconds',type=float,default=12)
    ap.add_argument('--seeds',type=int,nargs='+',default=[0,1])
    ap.add_argument('--modes',nargs='+',choices=['auto','beam','refine','recovery','rolling','adaptive'],default=['auto'])
    ap.add_argument('--dedup',choices=['legacy','diverse'],default='diverse')
    ap.add_argument('--wide',action='store_true')
    for k,v in dict(workers=16,beam=16,samples=12,limit=8).items():
        ap.add_argument('--'+k,type=int,default=v)
    islands.arguments(ap)
    rolling.arguments(ap)
    driving.arguments(ap)
    a=ap.parse_args()
    islands.validate(ap,a)
    rolling.validate(ap,a)
    if not 0<a.seconds<float('inf') or min(a.seeds)<0 or min(a.workers,a.beam,a.samples,a.limit)<1:
        ap.error('Use positive budgets and nonnegative seeds')
    if len(set(a.seeds))!=len(a.seeds) or len(set(a.modes))!=len(a.modes): ap.error('Duplicate mode or seed')
    cases=sorted(a.cases.resolve().glob('*.rkg'))
    if not cases: ap.error('No .rkg files in case folder')
    a.out=a.out.resolve()
    a.out.mkdir(parents=True,exist_ok=False)
    print(a.out,flush=True)
    fingerprints={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                  [*cases,*Path(__file__).resolve().parent.glob('*.py'),Path(KSW)]}
    (a.out/'config.json').write_text(json.dumps(dict(args=vars(a),sha256=fingerprints),default=str,indent=2))
    ready={}
    for p in cases:
        h=parse_rkg(p.read_bytes())
        if h['driftAuto'] or h['laps']!=3 or not h['timeMs']: raise ValueError(f'Unsupported input {p}')
        verify(p,h['timeMs'])
        ready[p]=dict(case=p.stem,track=COURSES[h['course']],vehicle=VEHICLES[h['vehicle']],
                      character=CHARACTERS[h['character']],input_ms=h['timeMs'])
    jobs=[(p,s,m) for s in a.seeds for p in cases for m in a.modes]
    random.Random(42).shuffle(jobs)
    results=[]
    fields='case track vehicle character input_ms seed mode workers budget_s finish_ms saved_ms input_exact_ms finish_exact_ms saved_exact_ms winning_stage cutoff_stage cycles elapsed_s frames verified error'.split()
    with (a.out/'results.csv').open('x',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=fields)
        writer.writeheader()
        for i,(p,s,m) in enumerate(jobs,1):
            row=dict(ready[p],seed=s,mode=m,workers=a.workers,budget_s=a.seconds)
            folder=a.out/f'{p.stem}-{m}-{s}'
            try:
                row.update(trial(a,folder,p,row['input_ms'],s,m))
            except (Exception,SystemExit) as e:
                row.update(verified=False,error=str(e))
                (folder/'failure.txt').write_text(traceback.format_exc())
            writer.writerow(row)
            fp.flush()
            results.append(row)
            print(i,len(jobs),folder.name,row.get('saved_ms'),row.get('cutoff_stage'),row.get('error',''),flush=True)
    if any(r['verified'] for r in results): summarize(a.out)
    if any(not r['verified'] for r in results):sys.exit('Incomplete suite. See failure.txt in failed trials.')

if __name__=='__main__': main()
