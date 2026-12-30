"""Lap-aware course checkpoint events, only for worker jobs with probe=2."""
import csv
import numpy as np

EVENT = 18
TIME = 19
STRIDE = 65536
CLOCK = 2                         # how times within a millisecond are made. Saved runs of 1 (no number) are timed again


PERIOD = np.float32(1000)/np.float32(59.94)
OVER = float(PERIOD)-16


def frame_start(n):
    """Race clock at the start of a frame. The game rounds it down to a millisecond."""
    return np.floor(np.asarray(n,np.float32)*PERIOD).astype(np.int64)


def clock_time(base,offset):
    """Like clockTime() in worker/ksw.cc: the time of a crossing `offset` ms into the frame that starts at `base`.

    Two frames that start only 16 ms apart share a long millisecond. It is squeezed evenly into one, so that an
    earlier crossing always gives a lower time, and the time rounded up is still the one the game shows."""
    base,offset=np.asarray(base,float),np.asarray(offset,float)
    n=np.ceil(base/float(PERIOD)-.02)
    first=(offset>16)&(frame_start(n+1)-frame_start(n)==16)
    second=(offset<=1)&(n>0)&(frame_start(n)-frame_start(np.maximum(n-1,0))==16)
    return np.where(first,base+16+(offset-16)/(1+OVER),np.where(second,base+(OVER+offset)/(1+OVER),base+offset))


def to_next(ms,exact):
    """How much earlier, in real ms, a run must finish to show one millisecond less."""
    n=np.ceil((ms-17)/float(PERIOD)-.02)
    long=n>=0 and frame_start(n)==ms-17 and frame_start(n+1)==ms-1
    return (exact-ms+1)*(1+OVER if long else 1)


def events(rows):
    """Copy compact records before the worker reuses its shared rows."""
    result=[]
    for frame in np.flatnonzero(rows[:,EVENT]>0):
        lap,cp=divmod(int(rows[frame,EVENT])-1,STRIDE)
        result.append((lap,cp,int(frame),float(rows[frame,TIME])))
    return result


def report(path,before,after):
    def index(records):
        counts={}
        result={}
        for lap,cp,frame,ms in records:
            counts[lap,cp]=counts.get((lap,cp),0)+1
            result[lap,cp,counts[lap,cp]]=frame,ms
        return result
    left,right=index(before),index(after)
    with path.open('w',newline='') as fp:
        writer=csv.writer(fp)
        writer.writerow('lap checkpoint visit input_frame input_ms best_frame best_ms gain_ms'.split())
        for key in dict.fromkeys([*left,*right]):
            a,b=left.get(key,('','')),right.get(key,('',''))
            writer.writerow([*key,*a,*b,a[1]-b[1] if key in left and key in right else ''])


def anchor(ref,gate,radius):
    # RaceManager records a position crossing on the next simulation row.
    center=gate+1
    start=max(0,center-radius)
    keys=ref[start:center+radius+1,EVENT]
    hits=np.flatnonzero(keys>0)
    if not len(hits):
        return None
    return start+int(hits[np.argmin(abs(hits+start-center))])


def lead(rows,ref,gate,radius,virtual):
    """Use only a unique entry into the same checkpoint on the same lap."""
    at=anchor(ref,gate,radius)
    if at is None:
        return virtual
    lo=max(0,at-radius)
    nearby=rows[:,lo:at+radius+1]
    match=nearby[:,:,EVENT]==ref[at,EVENT]
    times=nearby[np.arange(len(rows)),match.argmax(axis=1),TIME]
    valid=(match.sum(axis=1)==1)&(times>0)&np.isfinite(times)
    return np.where(valid,ref[at,TIME]-times,-np.inf)
