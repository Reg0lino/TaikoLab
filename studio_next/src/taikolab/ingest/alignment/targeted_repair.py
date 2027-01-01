"""Bounded source-relative local alignment using the importer's existing drum detector.
No new transcription, no global warp, and no changes to manually anchored imports.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import datetime
import hashlib
import json
from pathlib import Path
import numpy as np

MODES=("targeted_compare","targeted_geometry","targeted_drift")
CLASSES=("kick","snare")


def detector_times(hits):
    return tuple(sorted(set(round(float(h.time_sec),5) for h in hits
                            if h.drum_class==k and np.isfinite(h.time_sec) and h.time_sec>=0))
                 for k in CLASSES)


def score(pred,observed):
    """One-to-one class matching at 35ms, with 20ms as a tie-breaker."""
    close=matched=0
    for target,actual in zip(pred,observed):
        j=0
        for t in sorted(target):
            j=bisect_left(actual,t-.035,j)
            if j<len(actual) and actual[j]<=t+.035:
                matched+=1
                close+=abs(actual[j]-t)<=.020
                j+=1
    return int(matched),int(close)


def event_lists(bars,hits):
    src=np.asarray([b[0] for b in bars])
    out=[[] for _ in bars]
    points=sorted(set((round(float(h.time_sec),5),CLASSES.index(h.drum_class))
                      for h in hits if h.drum_class in CLASSES and np.isfinite(h.time_sec)))
    last=None;group=-1
    for t,k in points:
        if t!=last:group+=1;last=t
        i=int(np.searchsorted(src,t,side="right")-1)
        if 0<=i<len(bars) and t<bars[i][1]-1e-8:
            out[i].append((t,k,group%3==2))
    return out


def project(events,a,b,source,grid,mode=None,knots=None):
    pred=[[],[]]
    for i in range(a,b):
        for t,k,held in events[i]:
            if mode is not None and held!=mode:continue
            t2=(float(np.interp(t,*knots)) if knots is not None else
                grid[i-a]+(grid[i-a+1]-grid[i-a])*(t-source[i])/(source[i+1]-source[i]))
            pred[k].append(t2)
    return pred


def stats(events,a,b,source,grid,observed,knots=None):
    out={}
    for label,mode in (("train",False),("held",True),("all",None)):
        pred=project(events,a,b,source,grid,mode,knots)
        m,c=score(pred,observed)
        out[label]={"expected":sum(map(len,pred)),"matched35":m,"matched20":c}
    return out


def geometry(source,grid):
    rat=np.diff(grid)/np.diff(source)
    refs=[]
    for i in range(len(rat)):
        near=[rat[j] for j in range(max(0,i-5),min(len(rat),i+6)) if j!=i]
        refs.append(float(np.median(near)) if len(near)>=3 else float(rat[i]))
    ref=np.array(refs)
    return rat,ref,(rat/ref<.72)|(rat/ref>1.35)


def windows(flags,events,source,grid,observed,knots,protect,mode):
    n=len(flags);groups=[]
    for i in np.flatnonzero(flags):
        i=int(i)
        if groups and i-groups[-1][-1]<=1:groups[-1].append(i)
        else:groups.append([i])
    out=[]
    for g in groups:
        # A compensated pair needs only its own endpoints; solitary anomalies
        # need immediate neighbors to redistribute the excess duration.
        a,z=g[0],g[-1]+1
        if len(g)==1:a=max(protect,a-1);z=min(n,z+1)
        if out and a<out[-1][1]:
            pa,pz,pg=out.pop();out.append((pa,max(z,pz),pg+g))
        else:out.append((a,z,g))
    if mode in ("targeted_compare","targeted_drift"):
        weak=[]
        for a in range(protect,n-3,4):
            z=a+4
            if source[a]<knots[0][0] or source[z]>knots[0][-1]:continue
            if any(a<y and z>x for x,y,_ in out):continue
            old=stats(events,a,z,source,grid[a:z+1],observed,knots)["all"]
            if old["expected"]>=16 and old["matched35"]/old["expected"]<.55:
                weak.append((old["matched35"]/old["expected"],a,z))
        # Weak transcription is not proof of drift. Bound optional work.
        out.extend((a,z,[]) for _,a,z in sorted(weak)[:8])
    return sorted(out)


def candidate_search(events,a,z,source,base,observed,ref,flagged):
    sd=np.diff(source[a:z+1]);total=base[-1]-base[0]
    proportional=base[0]+np.r_[0,np.cumsum(sd)]/sum(sd)*total
    proportional[-1]=base[-1]
    target=sd*total/sum(sd)
    def valid(g):
        d=np.diff(g)
        return (np.max(np.abs(g-base))<=.90+1e-7 and np.all(d>=np.maximum(.31,.62*target))
                and np.all(d<=1.55*target))
    def merit(g):
        if not valid(g):return -1e9
        matched, close = score(project(events,a,z,source,g,False),observed)
        d=np.diff(g)
        # Moderate source tempo prior; the held-out notes never choose a solution.
        return matched+.35*close-.8*np.sum(np.abs(np.log(d/target)))-.1*np.sum(np.abs(g-base))
    seeds=[base.copy()]
    if flagged:
        seeds.extend(base+(proportional-base)*w for w in (.5,.8,1.0))
    g=max(seeds,key=merit).copy()
    if merit(g)<=-1e8:return None
    for _ in range(2):
        changed=False
        for j in range(1,len(g)-1):
            old=g[j]
            centers=[old,base[j],proportional[j]] if flagged else [old,base[j]]
            choices=set(round(c+d,6) for c in centers for d in np.arange(-.18,.181,.03))
            choices.add(old)
            best,bestv=old,merit(g)
            for c in sorted(choices,key=lambda x:abs(x-old)):
                g[j]=c;v=merit(g)
                if v>bestv+1e-8:best,bestv=c,v
            g[j]=best;changed|=abs(best-old)>1e-7
        if not changed:break
    return g


def replace_region(km,ka,lo,hi,source,new):
    # Insert exact region endpoints and discard only interior knots.
    keep_left=km<lo-1e-8;keep_right=km>hi+1e-8
    return np.r_[km[keep_left],source,km[keep_right]],np.r_[ka[keep_left],new,ka[keep_right]]


def refine(knots_m,knots_a,bars,drums,real_drums,duration,protected_through,mode):
    km=np.asarray(knots_m,dtype=float);ka=np.asarray(knots_a,dtype=float)
    report={"mode":mode,"regions":[],"applied_boundaries":0}
    if mode not in MODES or len(bars)<5 or len(km)<2 or np.any(np.diff(km)<=0) or np.any(np.diff(ka)<=0):
        return km,ka,{**report,"reason":"Unsupported or non-monotonic source map"}
    starts=np.asarray([b[0] for b in bars]);ends=np.asarray([b[1] for b in bars])
    if np.any(abs(ends[:-1]-starts[1:])>.0001) or np.any(ends<=starts):
        return km,ka,{**report,"reason":"Non-contiguous authored source grid"}
    source=np.r_[starts,ends[-1]];grid=np.interp(source,km,ka)
    left=source<km[0];right=source>km[-1]
    grid[left]=ka[0]+(source[left]-km[0])*(ka[1]-ka[0])/(km[1]-km[0])
    grid[right]=ka[-1]+(source[right]-km[-1])*(ka[-1]-ka[-2])/(km[-1]-km[-2])
    if np.any(np.diff(grid)<=0):
        return km,ka,{**report,"reason":"Source boundary extrapolation or non-monotonic grid"}
    events=event_lists(bars,drums);observed=detector_times(real_drums)
    if min(map(len,observed))<12:
        return km,ka,{**report,"reason":"Insufficient kick/snare detector evidence"}
    _,refs,flags=geometry(source,grid)
    report["geometry_bars_1based"]=[int(i)+1 for i in np.flatnonzero(flags)]
    protect=max(2,protected_through+1)
    selections=windows(flags,events,source,grid,observed,(km,ka),protect,mode)
    for a,z,flagged in selections:
        rec={"bars_1based":[a+1,z],"geometry_bars_1based":[i+1 for i in flagged]}
        report["regions"].append(rec)
        if a<protect or z-a<2 or z-a>8 or source[a]<km[0]-1e-7 or source[z]>km[-1]+1e-7 or grid[a]<0 or grid[z]>duration+.001:
            rec["reason"]="Protected opening, unsupported edge, or region too long";continue
        base=grid[a:z+1].copy()
        old=stats(events,a,z,source,base,observed,(km,ka))
        rec["before"]=old
        both={k for i in range(a,z) for _,k,_ in events[i]}
        if old["train"]["expected"]<8 or old["held"]["expected"]<4 or len(both)<2:
            rec["reason"]="Insufficient withheld/class-diverse events";continue
        g=candidate_search(events,a,z,source,base,observed,refs[a:z],flagged)
        if g is None:
            rec["reason"]="No safe candidate";continue
        new=stats(events,a,z,source,g,observed)
        mov=float(np.max(np.abs(g-base)))
        rel_before=np.diff(base)/np.diff(source[a:z+1])/refs[a:z]
        rel_after=np.diff(g)/np.diff(source[a:z+1])/refs[a:z]
        rec.update(after=new,max_move_ms=round(mov*1000,1),
                   remaining_geometry_bars_1based=[a+i+1 for i,r in enumerate(rel_after) if r<.72 or r>1.35])
        gain=lambda k:new[k]["matched35"]-old[k]["matched35"]
        if mov<.029:reason="No meaningful movement"
        elif gain("all")<2 or gain("train")<1 or gain("held")<(0 if flagged else 1):reason="Class-aware held-out support insufficient"
        elif new["held"]["matched20"]<old["held"]["matched20"]-1:reason="Held-out exact timing regressed"
        elif np.any(((rel_after<.72)|(rel_after>1.35)) & ~((rel_before<.72)|(rel_before>1.35))):reason="New geometry anomaly"
        elif flagged and np.max(abs(np.log(rel_after)))>np.max(abs(np.log(rel_before)))-.10:reason="Source-relative distortion not sufficiently reduced"
        else:
            reason=""
            for i in range(a,z):
                if i in flagged:continue
                x=stats(events,i,i+1,source,base[i-a:i-a+2],observed,(km,ka))["all"]
                y=stats(events,i,i+1,source,g[i-a:i-a+2],observed)["all"]
                if x["matched35"]-y["matched35"]>=2:
                    reason="Neighboring bar lost detector matches";break
        if reason:rec["reason"]=reason;continue
        rec["eligible"]=True
        if mode=="targeted_compare":
            rec["reason"]="Valid candidate; diagnostic mode, no changes";continue
        nm,na=replace_region(km,ka,source[a],source[z],source[a:z+1],g)
        if np.any(np.diff(nm)<=0) or np.any(np.diff(na)<=0):
            rec["reason"]="Non-monotonic candidate";continue
        km,ka=nm,na;grid[a:z+1]=g
        rec["accepted"]=True
        report["applied_boundaries"]+=int(np.sum(np.abs(g-base)>.001))
    return km,ka,report


def write_report(song_dir,report):
    root=Path(song_dir).parent.parent/"logs"/"alignment-research"
    folder=root/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_13E2")
    folder.mkdir(parents=True,exist_ok=False)
    (folder/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return folder


def detector_payload(artifact,real_drums):
    times=tuple([t for t in times if t<=artifact.reference_duration_sec+.05] for times in detector_times(real_drums))
    if not any(times):return None
    return {"version":1,"alignment_id":artifact.alignment_id,"audio_sha256":artifact.audio_sha256,
            "duration_sec":artifact.reference_duration_sec,"kick":times[0],"snare":times[1]}


def load_detector(folder,analysis,audio_path):
    path=Path(folder)/"timing_detector.json"
    if not path.is_file():return None,"No saved detector evidence; rebuild once."
    try:
        if path.stat().st_size>8_000_000:return None,"Saved detector file too large."
        data=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data,dict):return None,"Saved detector data invalid."
        if data.get("version")!=1 or data.get("alignment_id")!=analysis.alignment_id:
            return None,"Saved detector identity differs from current analysis."
        if abs(float(data["duration_sec"])-analysis.duration_sec)>.01:
            return None,"Saved detector duration differs."
        with Path(audio_path).open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
        if digest!=data.get("audio_sha256"):return None,"Saved detector audio fingerprint differs."
        peaks=tuple(np.asarray(data[k],dtype=float) for k in CLASSES)
        if any(p.ndim!=1 or not np.isfinite(p).all() or np.any(np.diff(p)<=0)
               or np.any(p<0) or np.any(p>analysis.duration_sec+.05) for p in peaks):
            return None,"Saved detector onset data invalid."
        if min(map(len,peaks))<4:return None,"Saved detector evidence sparse."
        return peaks,f"Verified saved audio detector: {len(peaks[0])} kick, {len(peaks[1])} snare."
    except (OSError,ValueError,KeyError,TypeError) as exc:
        return None,"Saved detector unavailable: "+str(exc)
