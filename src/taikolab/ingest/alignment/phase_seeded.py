"""Narrow, class-aware realignment around an independently chosen phase seed."""
from __future__ import annotations
import numpy as np
from .targeted_repair import score

def refine_seed(src,base,seed,seed_m,seed_a,bars,drums,observed,warp,*,lock_first=False,lock_last=False):
    """Fit only small deviations from the seed, using two thirds of source attacks.

    Output offsets are expressed relative to the phase seed. The remaining
    source attacks are never used to choose a path. Existing final phase guards
    must still validate the resulting full warp before it can be committed.
    """
    src=np.asarray(src,dtype=float);base=np.asarray(base,dtype=float);seed=np.asarray(seed,dtype=float)
    n=len(src)-1
    empty=np.zeros(len(src),dtype=float)
    report={"status":"fallback","boundaries":int(len(src)),"max_corridor_ms":120}
    if n<4 or n>1200 or len(bars)!=n or np.any(np.diff(seed)<=0) or np.any(np.diff(base)<=0):
        return empty,{**report,"reason":"Unsupported seed geometry"}
    points=sorted({(float(h.time_sec),0 if h.drum_class=="kick" else 1) for h in drums
                   if h.drum_class in ("kick","snare") and np.isfinite(h.time_sec) and src[0]<=h.time_sec<src[-1]})
    # Simultaneous attacks share a train/holdout assignment.
    events=[[] for _ in range(n)];group=-1;last=None
    for t,k in points:
        if t!=last:group+=1;last=t
        i=int(np.searchsorted(src,t,side="right")-1)
        phase=(t-src[i])/(src[i+1]-src[i])
        events[i].append((float(warp(t,seed_m,seed_a)),phase,k,group%3==2))
    counts=[sum(x[3]==hold for row in events for x in row) for hold in (False,True)]
    if counts[0]<24 or counts[1]<12 or min(map(len,observed))<8:
        return empty,{**report,"reason":"Insufficient independent detector samples"}
    # At faster tempi the search corridor shrinks with the quarter-note pulse.
    # Never let a local fit wander far enough to choose a different beat phase.
    pulse=np.diff(base)*np.array([b[4]/(4*b[3]) for b in bars])
    cap=np.minimum(.120,.38*pulse)
    limits=np.r_[cap[0],np.minimum(cap[:-1],cap[1:]),cap[-1]]
    lattice=[np.arange(-int(x/.01+1e-7),int(x/.01+1e-7)+1,dtype=float)*.01 for x in limits]
    if lock_first:lattice[0]=np.array([0.])
    if lock_last:lattice[-1]=np.array([0.])
    report["actual_corridor_ms"]=round(float(max(limits))*1000,1)
    prior=lambda v: .15*abs(v)/.12
    prev=-np.array([prior(v) for v in lattice[0]])
    backs=[]
    for i,row in enumerate(events):
        left,right=lattice[i],lattice[i+1]
        train=[x for x in row if not x[3]]
        phases=np.array([x[1] for x in train],dtype=float)
        times=np.array([x[0] for x in train],dtype=float)
        kinds=np.array([x[2] for x in train],dtype=int)
        masks=(kinds==0,kinds==1)
        best=np.full(len(right),-np.inf);pred=np.full(len(right),-1,dtype=int)
        duration=seed[i+1]-seed[i];original=base[i+1]-base[i]
        # Bounded duration change and smooth corrections; don't create a new
        # stretched/compressed measure while trying to improve detector matches.
        for lidx,l in enumerate(left):
            if not np.isfinite(prev[lidx]):continue
            for ridx in np.flatnonzero((duration+right-l>=.82*original)&(duration+right-l<=1.18*original)&
                                      (abs(right-l)<=min(.12,.12*original)+1e-8)):
                r=right[ridx]
                if train:
                    t=times+l+(r-l)*phases
                    m,c=score([t[mask] for mask in masks],observed)
                    merit=m+.80*c
                else:
                    merit=0.
                # A sparse/silent bar is moved only to connect nearby supported
                # corrections. Prefer the original seed when scores tie.
                value=prev[lidx]+merit-prior(r)-.45*abs(r-l)/.12
                if value>best[ridx]+1e-9:
                    best[ridx]=value;pred[ridx]=lidx
        if not np.isfinite(best).any():
            return empty,{**report,"reason":"No legal continuous path within seed corridor"}
        prev=best;backs.append(pred)
    k=int(np.argmax(prev));path=[float(lattice[-1][k])]
    for i in range(n-1,-1,-1):
        k=int(backs[i][k]);path.append(float(lattice[i][k]))
    delta=np.array(path[::-1])
    def audit(hold):
        old=[[],[]];new=[[],[]]
        for i,row in enumerate(events):
            for t,ph,k,isheld in row:
                if isheld!=hold:continue
                old[k].append(t);new[k].append(t+delta[i]*(1-ph)+delta[i+1]*ph)
        before=score(old,observed);after=score(new,observed)
        return {"expected":sum(map(len,old)),"seed35":before[0],"refined35":after[0],
                "seed20":before[1],"refined20":after[1]}
    train=audit(False);held=audit(True)
    report.update(train=train,heldout=held,max_adjustment_ms=round(float(max(abs(delta)))*1000,1),
                  boundaries_changed=int(np.sum(abs(delta)>.001)))
    # A fit selected with training hits must also improve unseen hit timing.
    # Do not use a refined path that merely exchanges exact hits for coarse hits.
    if report["boundaries_changed"]==0:
        return empty,{**report,"reason":"Seed already optimal in narrow corridor"}
    if (train["refined35"]<train["seed35"]-max(1,train["expected"]*.01) or
            train["refined20"]<=train["seed20"]):
        return empty,{**report,"reason":"Training detector did not improve"}
    if (held["refined35"]<held["seed35"]-max(1,held["expected"]*.02) or
            held["refined20"]-held["seed20"]<max(1,held["expected"]*.015)):
        return empty,{**report,"reason":"Held-out detector did not improve sufficiently"}
    return delta,{**report,"status":"refined","reason":"Narrow fit improved training and held-out exact timing"}
