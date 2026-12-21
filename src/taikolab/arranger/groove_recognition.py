"""Conservative, read-only 4/4 backbeat recognition.

Beat phase is evidence of a groove, not permission to move chart notes.
All boundary reassignment here is recognition-only; the arranger still uses
the original source rows and the existing output grid.
"""
from collections import Counter
from dataclasses import dataclass
from statistics import median

CORE = {"kick", "snare"}


@dataclass(frozen=True)
class Feature:
    family: str
    kick: frozenset
    snare: frozenset
    backbeat: tuple
    cells: tuple


def recognition_rows(bars, rows, diagnostics):
    result = [[] for _ in bars]
    shifted = 0
    for i, (bar, group) in enumerate(zip(bars, rows)):
        for f, hit in group:
            if (hit.get("source") == "tab" and hit.get("drum_class") in CORE
                and i+1 < len(bars) and round(f*32) == 32
                and (1-f)*(bar.end-bar.start) <= .025
                and abs(bars[i+1].start-bar.end) <= .001
                and (bar.numerator,bar.denominator) == (bars[i+1].numerator,bars[i+1].denominator)
                and abs(bars[i+1].bpm/bar.bpm-1) <= .10):
                result[i+1].append((0.,hit))
                shifted += 1
            else:
                result[i].append((f,hit))
    diagnostics["recognition_only_early_downbeats"] = shifted
    return result


def backbeat(snare, bpm):
    """Find a stable, musically plausible snare lattice, allowing one ghost.

    32 bins/bar: quarter=8, half=16, whole=32. A one-snare phase is only
    useful on a very fast notated grid; the repeated bars supply confidence.
    """
    options=[]
    for step in (8,16,32):
        if step==32 and bpm<220:
            continue
        for phase in range(0,step,4):
            expected=set(range(phase,32,step))
            matched=expected & snare
            coverage=len(matched)/len(expected)
            precision=len(matched)/len(snare)
            if coverage>=.75 and precision>=2/3 and len(snare-matched)<=1:
                options.append((coverage*precision,len(matched),-step,-phase,(step,phase)))
    return max(options)[-1] if options else None


def feature(bar, rows, rejected):
    def reject(reason):
        rejected[reason]+=1
        return None
    if (bar.numerator,bar.denominator)!=(4,4):
        return reject("non_4_4")
    if bar.bpm<100:
        return reject("below_100_bpm")
    hits=[(f,h["drum_class"]) for f,h in rows if h.get("source")=="tab"]
    if any(c=="tom" for _,c in hits):
        return reject("tom_fill")
    core=[(f,c) for f,c in hits if c in CORE]
    if {c for _,c in core}!=CORE:
        return reject("missing_kick_or_snare")
    if sum(abs(f*32-round(f*32))<=.40 for f,_ in core)/len(core)<.85:
        return reject("off_straight_grid")
    if any(not 0<=round(f*32)<32 for f,_ in core):
        return reject("edge_collision")
    kick=frozenset(round(f*32) for f,c in core if c=="kick")
    snare=frozenset(round(f*32) for f,c in core if c=="snare")
    cells=tuple(sorted(kick|snare))
    dur=bar.end-bar.start
    if len(cells)<(3 if bar.bpm>=220 else 4) or not 2.5<=len(cells)/dur<=15:
        return reject("core_density")
    pulse=backbeat(snare,bar.bpm)
    if pulse is None:
        return reject("no_backbeat")
    # Avoid recognizing only a simultaneous snare/kick lattice.
    if len(kick-snare)<2:
        return reject("missing_independent_kicks")
    gaps=[b-a for a,b in zip(cells,cells[1:])]+[32+cells[0]-cells[-1]]
    if median(g*dur/32 for g in gaps)<.065:
        return reject("fast_physical_spacing")
    # Repeated short-short-long or short-long-short figures, rather than
    # a single chance grouping near the turnaround.
    cyclic=gaps+gaps[:2]
    gallops=sum(a==b and 1.6*a<=c<=3.1*a for a,b,c in zip(cyclic,cyclic[1:],cyclic[2:]))
    family=("gallop" if gallops>=2 or (bar.bpm>=220 and len(cells)==3 and gallops==1) else
            "midtempo_rock" if bar.bpm<155 or len(cells)/dur<3.8 else "fast_driving")
    return Feature(family,kick,snare,pulse,cells)


def similar(a,b):
    if not a or not b or a.family!=b.family or a.backbeat!=b.backbeat:
        return False
    # Backbeats carry phase; kick variations are expected between bars,
    # but require at least two shared kick positions and 50% overlap.
    shared=len(a.kick & b.kick)
    return shared>=2 and shared/len(a.kick|b.kick)>=.50


def repeated_end(features,start,end,period):
    """Match a one- or two-bar motif to fixed reference phases.

    Fixed references prevent gradual drift into unrelated patterns.
    """
    if start+2*period>end or any(f is None for f in features[start:start+period]):
        return start
    stop=start+period
    while stop<end and similar(features[start+(stop-start)%period],features[stop]):
        stop+=1
    return stop if stop-start>=max(4,period*2) else start
