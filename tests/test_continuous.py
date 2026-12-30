"""Short real worker tests, including a cooperative stop and a timed restart."""
from paths import CODE, HOME
import csv,json,sys,subprocess,tempfile,time
from pathlib import Path
from refine import verify

def main():
    with tempfile.TemporaryDirectory(dir="runs") as scratch:
        root=Path(scratch)/"test"
        cmd=[sys.executable,"-B",str(CODE/"optimizer.py")]
        src=str(HOME/"suite-inputs/ryf-rta-0-58-648.rkg")
        p=subprocess.Popen(cmd+[src,"--mode","continuous","--out",str(root),"--workers","4","--seed","3"])
        try:
            start=time.monotonic()
            while time.monotonic()-start<10 and p.poll() is None:
                time.sleep(.2)
                if (root/'sections.csv').exists() and (root/'sections.csv').stat().st_size>150: break
            assert p.poll() is None
            (root/'STOP').touch()
            assert p.wait(timeout=10)==0
        finally:
            if p.poll() is None:
                (root/'STOP').touch()
                p.wait(timeout=10)
        def read():
            s=json.loads((root/'checkpoint.json').read_text())
            verify(next(root.glob('*-best.rkg')),s['history'][-1]['ms'])
            return s
        before=read()
        (root/'STOP').unlink()
        subprocess.run(cmd+['--resume',str(root),'--seconds','4'],check=True,timeout=15)
        after=read()
        # A run saved before long milliseconds were timed right is timed again.
        old=json.loads((root/'checkpoint.json').read_text())
        right=[old['history'][i]['exact_ms'] for i in (0,-1)]
        assert old.pop('clock')==2
        for i in {0,len(old['history'])-1}: old['history'][i]['exact_ms']-=.25
        (root/'checkpoint.json').write_text(json.dumps(old))
        subprocess.run(cmd+['--resume',str(root),'--seconds','2'],check=True,timeout=15)
        again=read()
        assert again['clock']==2 and again['history'][0]['exact_ms']==right[0]
        assert again['history'][len(old['history'])-1]['exact_ms']==right[1]
        assert before['options']==after['options']
        assert after['history'][:len(before['history'])]==before['history']
        assert after['frames']>before['frames'] and after['seconds']>before['seconds']
        assert after['sections']['turn']>before['sections']['turn']>0
        calls=list(csv.DictReader((root/'allocation.csv').open()))
        assert [int(r['step']) for r in calls]==list(range(1,len(calls)+1))
        assert not list(root.glob('stage-*'))
        print('Stop, restart, statistics, log continuity and verification passed')
if __name__=='__main__':main()
