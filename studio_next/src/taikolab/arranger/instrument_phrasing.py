"""Local, selected-MIDI-only evidence for instrument pocket choices.
Never changes source notes, time, routing, or the meter.
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from statistics import median

def index_tracks(events,*,all_roles=False):
    groups=defaultdict(list)
    for e in events:
        if all_roles or e[2] in ("bass","keys","guitar"):
            groups[e[5]].append(e)
    result={}
    for tid,rows in groups.items():
        # Chord onsets count as one attack, not an artificial fast run.
        unique=[]
        for e in sorted(rows,key=lambda x:(x[0],-x[3],x[4])):
            if unique and e[0]-unique[-1][0]<=.008:
                continue
            unique.append(e)
        result[tid]=([e[0] for e in unique],unique)
    return result

def describe(index,e,beat,lo,hi):
    times,rows=index.get(e[5],([],[]))
    i=bisect_left(times,max(lo,e[0]-beat*3))
    j=bisect_right(times,min(hi-1e-7,e[0]+beat*3))
    local=rows[i:j]
    gaps=[(b[0]-a[0])/beat for a,b in zip(local,local[1:])]
    changes=[b[4]-a[4] for a,b in zip(local,local[1:])]
    motion=sum(x!=0 for x in changes)/max(1,len(changes))
    same=1-motion
    held=(e[1]-e[0])/beat
    fast=sum(g<=.51 for g in gaps)/max(1,len(gaps))
    stable=bool(gaps) and sum(abs(g-median(gaps))<=.12 for g in gaps)/len(gaps)>=.66
    if held>=1.25:kind="sustain"
    elif len(local)<3:kind="sparse"
    elif len(gaps)>=3 and fast>=.66 and motion>=.66 and e[2] not in ("drums","percussion"):kind="melodic_run"
    elif same>=.55 and stable:kind="repeated_groove"
    elif motion>=.40:kind="moving_riff"
    else:kind="rhythmic_groove"
    return {"kind":kind,"motion":motion,"held":held,"fast":fast,
            "accent":e[3],"events":len(local)}

# Shape scores are preferences, never permission to violate physical limits.
_SHAPE={
    "sustain":{2:-.5,3:-.8,4:-1.0,5:-1.0,6:-1.0,7:-1.0},
    "sparse":{2:.12,3:-.2,4:-.6,5:-.8,6:-.8,7:-.8},
    "repeated_groove":{2:.30,3:.42,4:.12,5:-.2,6:-.3,7:-.4},
    "rhythmic_groove":{2:.18,3:.38,4:.2,5:-.10,6:-.2,7:-.3},
    "moving_riff":{2:.10,3:.32,4:.45,5:.05,6:-.1,7:-.2},
    "melodic_run":{2:.04,3:.18,4:.30,5:.44,6:.42,7:.40},
}

def pocket_bonus(info,role,n,step,beat,anchor_phase):
    kind=info["kind"]
    bonus=_SHAPE[kind].get(n,0.)
    if role=="bass" and kind!="melodic_run":
        bonus+=.12 if n<=3 else -.10
    elif role=="guitar" and kind=="moving_riff":
        bonus+=.08 if n in (3,4) else 0
    elif role=="keys" and kind=="melodic_run":
        bonus+=.08 if n>=4 else 0
    # Prefer a compact extension of a real attack over filling empty space.
    if step/beat<.18 and kind not in ("moving_riff","melodic_run"):
        bonus-=.20
    bonus+=.08*(1-min(1,abs(anchor_phase-round(anchor_phase))*2))
    return bonus

def phrase_colors(info,role,anchor,n,course,pitch_change):
    color=1 if anchor in (1,3) else 2
    other=3-color
    kind=info["kind"]
    if kind in ("repeated_groove","rhythmic_groove","sparse"):
        return [color]*(n-1)
    if kind=="melodic_run":
        # Contiguous hand groups, not pitch-to-color note transcription.
        return [other if (k//2)%2 else color for k in range(1,n)]
    return [other if pitch_change and k==n-1 else color for k in range(1,n)]

def next_pitch_change(index,e,limit):
    times,rows=index.get(e[5],([],[]))
    k=bisect_right(times,e[0]+.008)
    return k<len(rows) and rows[k][0]<limit and rows[k][4]!=e[4]
