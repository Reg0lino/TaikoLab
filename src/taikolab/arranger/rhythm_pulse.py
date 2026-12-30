"""Arrangement-only pulse and physical generated-hit limits."""
from fractions import Fraction
from collections import Counter

HITS={1,2,3,4}

def pulse(p):
    return float(getattr(p,"rhythm_pulse_multiplier",None) or 1.)

def speed_mode(p):
    return getattr(p,"rhythm_speed_mode",None) or "auto"

def ceiling(p, default):
    return float(getattr(p,"burst_speed_ceiling",None) or default)

def metric_grids(m,p,base,phase=0,*,prefer_fast=False):
    """Return regular/double grids of the selected pulse, without changing geometry."""
    q=Fraction(base)*Fraction(str(pulse(p)))
    mode=speed_mode(p)
    factors=(2,) if mode=="double" else (1,2) if mode in ("mixed","auto") else (1,)
    if mode in ("mixed","auto") and prefer_fast:factors=(2,1)
    return [int(q*k) for k in factors if (q*k).denominator==1 and 3<=q*k<=256]

def guard(measures,plans,baseline,trace):
    """Reject unsafe generated ordinary-hit proposals, never trim original hits.
    Rolls/manual edits are outside this guard. Compare exact bar fractions.
    """
    stats={"reverted":0,"bars":[],"reasons":{}}
    rejected=Counter()
    if not any(getattr(p,"burst_speed_ceiling",None) for p in plans):return stats
    while True:
        events=[]
        for i,(m,p,old) in enumerate(zip(measures,plans,baseline)):
            if not m.notes:continue
            source={Fraction(j,len(old)) for j,n in enumerate(old) if n in HITS} if old else set()
            ordinary=all(n in (0,1,2,3,4) for n in (*old,*m.notes))
            dur=m.end_sec-m.start_sec
            for j,n in enumerate(m.notes):
                if n not in HITS:continue
                f=Fraction(j,len(m.notes))
                events.append((m.start_sec+float(f)*dur,i,ordinary and f not in source))
        bad=set()
        for (a,i,na),(b,j,nb) in zip(events,events[1:]):
            for k,new in ((i,na),(j,nb)):
                cap=getattr(plans[k],"burst_speed_ceiling",None)
                if new and cap and b-a<15./cap-1e-6:
                    bad.add(k)
        if not bad:break
        for i in sorted(bad):
            measures[i].notes=list(baseline[i])
            trace.setdefault(i,{})["burst_ceiling_reverted"]=True
            trace[i]["engine"]="unchanged"
            rejected["new_hit_spacing"]+=1
            stats["bars"].append(i+1)
        stats["reverted"]+=len(bad)
    stats["reasons"]=dict(rejected)
    stats["bars"]=stats["bars"][:40]
    return stats
