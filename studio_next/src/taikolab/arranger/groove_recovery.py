"""Difficulty-specific phrase recovery. Never move hits or change the grid."""
from collections import defaultdict

# course: phrase interval, minimum baseline NPS, desired tail gap, removal cap
RULES={"hard":(4,5.0,.22,2),"oni":(8,6.5,.16,1),"ura":(8,9.0,.14,1)}


def recovery_candidate(m,p,i,candidates,rows,phase,hat_full,family):
    if p.difficulty not in RULES or family=="gallop":
        return None  # do not split a recognized gallop figure
    interval,nps,target,cap=RULES[p.difficulty]
    if phase%interval or getattr(p,"gp_tremolo",False):
        return None
    size=len(m.notes)
    dur=m.end_sec-m.start_sec
    if size<16 or size%16 or dur<=0 or any(n not in (0,1,2,3,4) for n in m.notes):
        return None
    dt=dur/size
    active=[j for j,n in enumerate(m.notes) if n]
    if len(active)<5 or len(active)/dur<nps or dur-active[-1]*dt>=target:
        return None
    source=defaultdict(set)
    for frac,h in rows:
        if h.get("source")!="tab":continue
        j=round(frac*size)
        if 0<=j<size and abs(frac*size-j)<=.35:
            source[j].add(h["drum_class"])
    notes=list(m.notes)
    removed=0
    while len(active)>4 and removed<cap and dur-active[-1]*dt<target:
        j=active[-1]
        c=candidates.get((i,j))
        kind=c.source if c else ""
        # Only remove weak mapped tail hits. Keep all backbeats, big
        # notes, downbeats, crashes, toms, unknowns and full cymbal modes.
        if (j<size*3/4 or j%(size//4)==0 or notes[j] not in (1,2)
            or source[j]&{"snare","tom","crash"}
            or kind not in ("drum:kick","drum:hihat","drum:ride")
            or kind.split(":")[1] not in source[j]
            or (kind=="drum:hihat" and hat_full)
            or (kind=="drum:ride" and p.ride_cymbal_mode=="full_kat")):
            break
        notes[j]=0
        active.pop()
        removed+=1
    return notes if removed else None
