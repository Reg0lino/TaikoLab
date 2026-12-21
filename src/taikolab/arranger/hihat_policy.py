"""Independent hat inclusion without changing other drum thresholds."""
from collections import defaultdict
from fractions import Fraction

CORE={"kick","snare","tom","crash"}

def allowed_hat_indices(hits,slots,locate,mode):
    if mode in ("legacy","full"): return None
    if mode=="ignore": return set()
    # Count distinct source onsets rather than simultaneous kick/crash hits.
    cores=defaultdict(set)
    hats=defaultdict(list)
    for i,h in enumerate(hits):
        if h.drum_class not in CORE|{"hihat"}: continue
        loc=locate(h.time_sec,slots)
        if loc is None: continue
        m,j=loc
        if h.drum_class in CORE: cores[m].add(j)
        else: hats[m].append((i,j,h))
    allowed=set()
    for m,items in hats.items():
        s=slots[m]
        if s.grid_size<=0: continue
        span=Fraction(4*s.numerator,s.denominator)
        beat=Fraction(3,2) if s.denominator==8 and s.numerator>=6 and s.numerator%3==0 else Fraction(1)
        if mode=="adaptive" and len(cores[m])<=1:
            # Preserve genuine hat-only introductions/breaks.
            allowed.update(i for i,_,_ in items)
            continue
        bins={}
        for i,j,h in items:
            phase=span*Fraction(j,s.grid_size)/beat
            position=phase%1
            is_open=h.pitch==46
            if mode=="accents":
                if not(is_open or position==0 and h.velocity>=.65): continue
            elif not (is_open or position==Fraction(1,2) or s.denominator==8 and position in (Fraction(1,3),Fraction(2,3))):
                continue
            # Keep only one hat per metric beat in a busy groove.
            rank=(is_open,h.velocity,-j,-i)
            k=int(phase)
            if k not in bins or rank>bins[k][0]: bins[k]=(rank,i)
        allowed.update(i for _,i in bins.values())
    return allowed
