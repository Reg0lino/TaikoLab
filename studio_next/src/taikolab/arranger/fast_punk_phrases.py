"""Connected, source-checked 16th-note phrases for fast straight rock/punk.

Only used in opt-in Add Bursts on confirmed runs. Ordinary mapped core
colors may be stylized; authored accents and backbeat *timing* remain fixed.
"""
from .groove_expansion import _cells, _core_candidate
from .groove_memory import match_score

HITS = {1, 2, 3, 4}
CORE = {"kick", "snare"}
MIN_BPM = 180
MAX_BPM = 250


def fast_run(run):
    # Fast notation alone is not musical pace. Ambiguous double-time
    # source grids remain with the established logical-pace engine.
    return run.family in ("fast_driving", "gallop") and MIN_BPM <= run.bpm < MAX_BPM


def _palette(p, phase, group, length):
    # Repeated call/response uses the same color, including whole chains.
    c = p.groove_triple_complexity
    base = 1 if phase % 4 == 1 else 2
    color = base
    if c >= .65 and p.difficulty != "hard" and group % 2:
        color = 3-base
    result = [color]*length
    if length==3 and c>=.75 and p.difficulty!="hard" and phase%4==3:
        result[-1]=3-color
    return result


def _templates(length, phase):
    # Beat 1/3 call; beat 2/4 answer. No double/triple substitution.
    if length==3:
        start=0 if phase%4==1 else 4
        return [((start,3),(start+8,3))]
    if length==2 and phase%4==3:
        # End-of-bar double followed by an isolated punctuation strike.
        return [((11,2),(14,1)),((12,2),(15,1))]
    return []


def compound_candidate(m, p, i, candidates, rows, length, phase, hat_full, preferred=None):
    """Return (notes, group lengths), or None; never edit the source grid.

    Synthetic strikes must sit inside a group with local mapped core support.
    Backbeat/downbeat attacks, rolls, non-drum sources, cymbal accents, toms
    and manual/protected bars cannot be deleted by this stage.
    """
    size = len(m.notes)
    dur = m.end_sec-m.start_sec
    if (length not in (2, 3) or (m.numerator,m.denominator)!=(4,4)
        or not MIN_BPM-8 <= m.bpm < MAX_BPM
        or size < 16 or size % 16 or dur <= 0
        or length > p.groove_triple_max_hits
        or any(n not in (0,1,2,3,4) for n in m.notes)):
        return None
    step = size//16
    dt = dur/size
    minimum = max(.055, p.min_gap_ms/1000, 15/max(1.,p.groove_triple_max_bpm))
    if step*dt < minimum-1e-7 or step*dt > .09:
        return None
    notes = m.notes
    cells = _cells(rows,size)
    if any("tom" in cs for cs in cells.values()) or getattr(p,"gp_tremolo",False):
        return None
    mapped = {j:candidates.get((i,j)) for j in range(size)}
    active = {j for j,n in enumerate(notes) if n in HITS}
    backed = {j for j in range(size) if _core_candidate(mapped[j],cells[j])}
    if len(active & backed)<4:
        return None
    fixed_color = set()
    fixed_time = set()
    for j in active:
        cls = getattr(mapped[j],"source","")
        if (notes[j] in (3,4) or cls not in ("drum:kick","drum:snare","drum:hihat","drum:ride")
            or cells[j]&{"crash","tom"} or cls.split(":")[-1] not in cells[j]
            or (hat_full and cls=="drum:hihat")
            or (p.ride_cymbal_mode=="full_kat" and cls=="drum:ride")):
            fixed_color.add(j)
        if j==0 or "snare" in cells[j] or j in fixed_color:
            fixed_time.add(j)
    limit = int(round(p.max_nps*dur))
    if getattr(p,"density_scale",1.) < .999:
        limit = min(limit,len(active))
    synth_cap = {"hard":3,"oni":4,"ura":5}[p.difficulty]
    # Hard prefers two groups most of the time, three at phrase responses.
    # Oni and Ura may sustain three groups more often within their budgets.
    options=[]
    for groups in _templates(length,phase):
        idxs=[tuple((start+k)*step for k in range(n)) for start,n in groups]
        if any(g[-1]>=size for g in idxs):continue
        desired=set(j for g in idxs for j in g)
        if any(not (set(g)&active&backed) or
               (len(g)==3 and len(set(g)&active&backed)<2 and
                len({j for j in active&backed if g[0]<=j<g[0]+4*step})<2)
               for g in idxs):
            continue
        # Protect all source-defined attacks that the mapper omitted.
        added=desired-active
        if any((cells[j]&CORE and j not in backed) or cells[j]&{"tom","crash"}
               or (hat_full and "hihat" in cells[j])
               or (p.ride_cymbal_mode=="full_kat" and "ride" in cells[j]) for j in added):
            continue
        synthetic=added-backed
        if len(synthetic)>synth_cap or any(j%(4*step)==0 for j in synthetic):continue
        if any(j in active and j not in backed for j in desired):continue
        first,last=min(desired),max(desired)
        # One true subdivision of recovery between linked groups. Remove
        # only weak ordinary mapped hits, never an actual snare or accent.
        # Clear only the immediate group edges, not the intervening
        # beat. The old full-span clearing rejected paired triples
        # whenever a real backbeat occurred between them.
        removed={j for j in active-desired
                 if any(g[0]-step<=j<=g[-1]+step for g in idxs)}
        # Keep a simple pulse between triple groups when source allows.
        if length==3:
            spare={j for j in active-desired-fixed_time-removed
                   if j in backed and "kick" in cells[j] and j%(4*step)==2*step
                   and j//(4*step) not in {g[0]//(4*step) for g in idxs}}
            removed.update(sorted(spare)[:max(0,min(2,synth_cap-len(removed)))])
        if removed&fixed_time or len(removed)>synth_cap:continue
        if any(j not in backed and getattr(mapped[j],"source","") not in ("drum:hihat","drum:ride") for j in removed):continue
        # Trade a few weak offbeat kicks outside the chain for actual
        # bursts when a course's note budget is tight. Never remove a
        # quarter pulse or backbeat, and prefer a recovery tail.
        excess=len(active)+len(added)-len(removed)-limit
        if 0<excess<=min(2,synth_cap-len(removed)):
            weak=[j for j in active-desired-removed-fixed_time
                  if j in backed and "kick" in cells[j] and j%(4*step)!=0]
            weak.sort(key=lambda j:(j>last, min(abs(j-first),abs(j-last))),reverse=True)
            if len(weak)>=excess:removed.update(weak[:excess])
        if len(active)+len(added)-len(removed)>limit:continue
        trial=list(notes)
        for j in removed:trial[j]=0
        for group,g in enumerate(idxs):
            colors=_palette(p,phase,group,len(g))
            for j,color in zip(g,colors):
                trial[j]=notes[j] if j in fixed_color else color
        # Fixed-color accents can override a palette, but never turn a
        # requested double/triple into an orphan or an overlong stream.
        occupied=[j for j,n in enumerate(trial) if n in HITS]
        if any((b-a)*dt<max(.055,p.min_gap_ms/1000)-1e-7 and
               (a in added or b in added) for a,b in zip(occupied,occupied[1:])):
            continue
        if any(trial[j] not in HITS for j in desired):continue
        if any(trial[j] in HITS for g in idxs for j in (g[0]-step,g[-1]+step)
               if 0<=j<size and j not in desired):continue
        if trial==notes:continue
        # Stable GP phase chooses palette and phrase position; remembered
        # motifs are revalidated instead of copied through fills.
        rank=(match_score(preferred,notes,trial),
              -len(removed),len(desired&backed)/len(desired),
              -len(synthetic),-first)
        options.append((rank,trial,tuple(n for _,n in groups)))
    if not options:return None
    _,trial,groups=max(options,key=lambda v:v[0])
    return trial,groups
