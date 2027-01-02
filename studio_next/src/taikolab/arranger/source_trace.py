"""Last-build anchor attribution, not a claim about later manual notes."""
from fractions import Fraction

def generated_source_trace(measures,slots,route,audio_report):
    positions={(i,Fraction(j,slots[i].grid_size)):route.report.get(tid,{}).get("role")
               for (i,j),tid in route.primary.items()}
    audio={x["bar"]-1:Fraction(x["start"],x["grid"]) for x in audio_report.get("bars",[])}
    trace={}
    opened=None
    for i,m in enumerate(measures):
        roles=set()
        if opened:roles.add(opened)
        for j,n in enumerate(m.notes):
            if not n:continue
            f=Fraction(j,len(m.notes))
            role=positions.get((i,f))
            if n in (5,6,7,9) and audio.get(i)==f:role="audio_fill"
            if n in (1,2,3,4,5,6,7,9) and role:roles.add(role)
            if n in (5,6,7,9):opened=role
            elif n==8:opened=None
        if roles:trace[m.measure_idx]=sorted(roles)
    return trace
