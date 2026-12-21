"""Opt-in beat-anchored creative phrasing; never replace authored core hits."""
from collections import defaultdict
from .phrase_placement import _cadence_weights

STYLE = "musical_hybrid"
HITS = {1,2,3,4}
CORE = {"drum:kick","drum:snare","drum:tom","drum:crash","drum:slam"}
FLEX = {"guitar","vocal","vocal:hook"}
CELLS = {
    2: ("DD","DK"),
    3: ("DDD","DDK","DKK","DKD"),
    4: ("DDDD","DDKK","DKKD","DKDK"),
    6: ("DDDDDD","DDKDDK","DDKKDD","DDDDKK","DKDKDK"),
    8: ("DDDDDDDD","DDKKDDKK","DDKDDKDD","DDDDKKKK","DKDKDKDK","DKKDDKKD"),
}

def _color(n):
    return "D" if n in (1,3) else "K"

def _mirror(s):
    return s.translate(str.maketrans("DK","KD"))

def _patterns(length, comp, hard, offbeat, fast):
    for p in CELLS[length]:
        varied = len(set(p)) > 1
        switches = sum(a!=b for a,b in zip(p,p[1:]))
        if varied and (hard or offbeat or comp < .35):
            continue
        if switches > 1 and comp < .55:
            continue
        if switches >= length-1 and length >= 3 and (comp < .75 or fast):
            continue
        if fast and switches > 1:
            continue
        yield p
        yield _mirror(p)

def _families(p, bpm):
    yield 2,p.groove_double_density
    yield 3,p.groove_triple_density or 0.
    if p.difficulty != "hard" or (p.groove_triple_complexity >= .55 and bpm <= 190):
        yield 4,p.groove_quad_density
    if p.difficulty in ("oni","ura") and p.groove_triple_complexity >= .5:
        yield 6,p.groove_stream_density
        if p.difficulty == "ura" and p.groove_triple_complexity >= .65:
            yield 8,p.groove_stream_density

def _safe_bar(m):
    return (m.numerator,m.denominator)==(4,4) and len(m.notes)>=16 and len(m.notes)%16==0 and not m.free_timing

def _special_bars(measures):
    active=False
    protected=set()
    for i,m in enumerate(measures):
        if active or any(n in (5,6,7,8,9) for n in m.notes):
            protected.add(i)
        for n in m.notes:
            if n in (5,6,7,9): active=True
            elif n==8: active=False
    return protected

def _candidate_color(c):
    return _color(int(c.note_type))

def apply_musical_hybrid(measures, plans, candidates, protected_bars=()):
    """Choose anchored motifs on straight 4/4 grids, adding only offbeat notes.

    Source-backed onsets and phrase endings rank proposals. Creative notes
    are explicit subdivisions around an existing anchor, not audio discoveries.
    Existing strike colors/timing, empty quarter beats, rolls and meter survive.
    Separate family controls select a proportion of eligible bars; one motif
    per bar, no new Hard streams. Existing authored streams stay intact.
    """
    protected=set(protected_bars)|_special_bars(measures)
    weights=_cadence_weights(plans,measures)
    proposals=defaultdict(list)
    for i,(m,p) in enumerate(zip(measures,plans)):
        if (p.groove_triple_style!=STYLE or p.difficulty not in ("hard","oni","ura")
            or i in protected or not _safe_bar(m) or p.free_timing or p.is_blast_zone
            or p.low_energy_guitar or p.density_scale<.999 or m.end_sec<=m.start_sec):
            continue
        duration=m.end_sec-m.start_sec
        bpm=max(m.bpm,240/duration)
        if bpm>p.groove_triple_max_bpm: continue
        step=len(m.notes)//16
        dt=duration/16
        if dt+1e-6<p.min_gap_ms/1000.: continue
        existing={j for j,n in enumerate(m.notes) if n in HITS}
        max_add=max(0,int(round(p.max_nps*duration))-len(existing))
        if not max_add: continue
        for length,density in _families(p,bpm):
            if density<=0: continue
            if length==3 and p.groove_triple_max_hits<3: continue
            # Select the best feasible motif for each family in this bar.
            best=None
            for start in range(0,17-length,2):
                indices=tuple((start+k)*step for k in range(length))
                j0=indices[0]
                anchor=candidates.get((i,j0))
                if j0 not in existing or anchor is None or anchor.source not in CORE|FLEX: continue
                # Start only from a matching audible/source-backed anchor.
                if int(anchor.note_type) not in HITS or _candidate_color(anchor)!=_color(m.notes[j0]): continue
                missing=[j for j in indices if j not in existing]
                if not missing or len(missing)>max_add: continue
                # Never invent a quarter-beat strike; respect rhythmic space.
                if any((j//step)%4==0 for j in missing): continue
                # Prevent a generated burst from merging into adjacent strikes.
                # Include off-resolution neighbours: a 32/48-slot source
                # must not silently turn a proposed triple into a stream.
                if any(j not in indices and indices[0]-step*4/3 <= j <= indices[-1]+step*4/3 for j in existing):
                    continue
                if i and indices[0] == 0:
                    prev=measures[i-1]
                    if any(n in HITS and (len(prev.notes)-j)*4/len(prev.notes)<=1/3
                           for j,n in enumerate(prev.notes)):
                        continue
                if i+1<len(measures) and indices[-1]>=len(m.notes)-step:
                    nxt=measures[i+1]
                    if nxt.notes and nxt.notes[0] in HITS:
                        continue
                # Check every inserted hit against all existing onsets, even
                # subdivisions not on the proposal grid and adjacent bars.
                min_gap=p.min_gap_ms/1000.
                times=[m.start_sec+duration*j/len(m.notes) for j in existing]
                if i:
                    prev=measures[i-1]
                    times.extend(prev.start_sec+(prev.end_sec-prev.start_sec)*j/len(prev.notes)
                                 for j,n in enumerate(prev.notes) if n in HITS)
                if i+1<len(measures):
                    nxt=measures[i+1]
                    times.extend(nxt.start_sec+(nxt.end_sec-nxt.start_sec)*j/len(nxt.notes)
                                 for j,n in enumerate(nxt.notes) if n in HITS)
                if any(abs(m.start_sec+duration*j/len(m.notes)-t)<min_gap-1e-6 for j in missing for t in times): continue
                evidence=0
                fixed={}
                for k,j in enumerate(indices):
                    c=candidates.get((i,j))
                    if j in existing: fixed[k]=_color(m.notes[j])
                    elif c is not None and c.source in CORE|FLEX and int(c.note_type) in HITS:
                        fixed[k]=_candidate_color(c)
                        evidence+=1
                # A stream needs more than a single anchor; a short pickup
                # may be creative if attached to a real note.
                if length>=5 and len(fixed)<3: continue
                if length==4 and len(fixed)<2: continue
                for pattern in _patterns(length,p.groove_triple_complexity,p.difficulty=="hard",start%4!=0,dt<.09):
                    if any(pattern[k]!=v for k,v in fixed.items()): continue
                    switches=sum(a!=b for a,b in zip(pattern,pattern[1:]))
                    # Actual source support outranks a theoretical phrase ending.
                    mixed_pref=min(.10,p.groove_triple_complexity*.12) if switches else 0.
                    rank=(.5*len(fixed)/length + .3*evidence/length + .3*weights[i]
                          + .12*start/16 + mixed_pref + .08*(start%4==0),
                          -len(missing), -start, pattern)
                    item=(rank,i,indices,pattern)
                    if best is None or item>best: best=item
            if best is not None:
                # Six and eight compete for a single stream budget.
                family=6 if length>=5 else length
                proposals[(family,density)].append(best)
    if not proposals: return measures
    selected=[]
    for (family,density),items in proposals.items():
        per_bar={}
        for item in items:
            if item[1] not in per_bar or item>per_bar[item[1]]: per_bar[item[1]]=item
        count=min(len(per_bar),int(len(per_bar)*density+.5))
        selected.extend(sorted(per_bar.values(),reverse=True)[:count])
    if not selected: return measures
    out=[m.model_copy(deep=True) for m in measures]
    touched=set()
    for _,i,indices,pattern in sorted(selected,reverse=True):
        if i in touched: continue
        m=out[i]; p=plans[i]; duration=m.end_sec-m.start_sec
        missing=[j for j in indices if m.notes[j]==0]
        # Recheck interbar gap against already accepted neighbouring motifs.
        allowed=True
        for other in (i-1,i+1):
            if not 0<=other<len(out): continue
            n=out[other]; gap=max(p.min_gap_ms,plans[other].min_gap_ms)/1000.
            for j in missing:
                t=m.start_sec+duration*j/len(m.notes)
                if any(abs(t-(n.start_sec+(n.end_sec-n.start_sec)*k/len(n.notes)))<gap-1e-6
                       for k,c in enumerate(n.notes) if c in HITS):
                    allowed=False; break
        if not allowed: continue
        for j,color in zip(indices,pattern):
            if m.notes[j]==0: m.notes[j]=1 if color=="D" else 2
        touched.add(i)
    return out
