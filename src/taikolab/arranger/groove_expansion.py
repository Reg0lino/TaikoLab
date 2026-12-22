"""Source-anchored creative expansion on the existing playable grid.

No barline, tempo, grid-length or timestamp changes. Expansion is opt-in.
"""
from collections import Counter,defaultdict
from statistics import median
from .groove_memory import match_score
from .groove_connectivity import fast_step, connect_expansion

HITS={1,2,3,4}
CORE={"kick","snare"}
MAX_SYNTHETIC={"hard":1,"oni":2,"ura":3}


def _cells(rows,size):
    result=defaultdict(set)
    for frac,h in rows:
        if h.get("source")!="tab": continue
        j=round(frac*size)
        if 0<=j<size and abs(frac*size-j)<=.30:
            result[j].add(h["drum_class"])
    return result


def _core_candidate(c,classes):
    return bool(c and c.source in ("drum:kick","drum:snare")
                and c.source.split(":",1)[1] in classes)


def _color(c):
    value=int(getattr(c,"note_type",2 if c.source=="drum:snare" else 1))
    return 2 if value in (2,4) else 1


def _steps(core,dt,p,family):
    """Derive physical spacing from repeated source intervals, not MIDI BPM."""
    gaps=Counter(b-a for a,b in zip(core,core[1:]))
    # An unusual isolated gap is not evidence of a subdivision.
    observed=[g for g,n in gaps.items() if n>=2]
    if not observed:return []
    steps=set(observed)
    if family in ("fast_driving","midtempo_rock"):
        steps.update(g//2 for g in observed if g%2==0)
    elif family=="gallop":
        # A gallop's short spacing is the motif; its long gap is recovery.
        steps={min(observed)}
    else:return []
    minimum=max(.055,p.min_gap_ms/1000,15/max(1.,p.groove_triple_max_bpm))
    return sorted(g for g in steps if minimum-1e-7<=g*dt<=.19)


def expanded_candidate(m,p,i,candidates,rows,length,phase,hat_full,family,preferred=None):
    """Return a safe modified note list or None. Never move existing strikes."""
    from .groove_aware import _motif
    if p.difficulty=="hard" and length>3:return None
    if length<=4 and length>p.groove_triple_max_hits:return None
    if p.groove_triple_max_bpm<=0:return None
    size=len(m.notes)
    dur=m.end_sec-m.start_sec
    if size<16 or size%16 or dur<=0:return None
    dt=dur/size
    notes=m.notes
    if any(n not in {0,1,2,3,4} for n in notes):return None
    cells=_cells(rows,size)
    source_core=sorted(j for j,classes in cells.items() if classes&CORE)
    active=[j for j,n in enumerate(notes) if n in HITS]
    mapped={j:candidates.get((i,j)) for j in range(size)}
    anchors={j for j in active if _core_candidate(mapped[j],cells[j])}
    if len(anchors)<2:return None
    fixed=set()
    for j in active:
        c=mapped[j]
        cls=c.source if c else ""
        if (j==0 or notes[j] in (3,4) or not c
            or cls not in ("drum:kick","drum:snare","drum:hihat","drum:ride")
            or cells[j]&{"crash","tom"}
            or ("snare" in cells[j] and j%(size//8)==0)
            or (hat_full and cls=="drum:hihat")
            or (p.ride_cymbal_mode=="full_kat" and cls=="drum:ride")):
            fixed.add(j)
    limit=int(round(p.max_nps*dur))
    if getattr(p,"density_scale",1.)<.999:
        limit=min(limit,len(active))
    cycle=8 if p.groove_phrase_cadence=="call_resp_8bar" else 4
    response=phase%cycle>=cycle//2
    turnaround=phase%cycle==cycle-1
    target=.68 if response else .30
    options=[]
    for step in _steps(source_core,dt,p,family):
        if not fast_step(m,step):continue
        for start in sorted(anchors):
            idx=tuple(start+k*step for k in range(length))
            if idx[-1]>=size or start<1.6*step or size-idx[-1]<1.6*step:continue
            existing=set(idx)&set(active)
            backed={j for j in idx if _core_candidate(mapped[j],cells[j])}
            # At least two actual playable anchors for triples and larger;
            # streams must be supported throughout, not anchored by one kick.
            needed=1 if length==2 else max(2,(length+1)//2)
            if len(existing&anchors)<min(2,needed) or len(backed)<needed:continue
            if length>=3 and idx[-1] not in backed and not turnaround:continue
            added=[j for j in idx if not notes[j]]
            if not added:continue
            synthetic=[j for j in added if j not in backed]
            # A source strike excluded by the mapper is not a synthetic slot;
            # do not override user sensitivity or a rejected source hit.
            if any((cells[j]&CORE) and j not in backed for j in added):continue
            synthetic_cap=MAX_SYNTHETIC[p.difficulty]+int(p.difficulty=="hard" and length==2)
            if len(synthetic)>synthetic_cap:continue
            if any(j%(size//4)==0 or cells[j]&{"tom","crash"} or
                   (hat_full and "hihat" in cells[j]) or
                   (p.ride_cymbal_mode=="full_kat" and "ride" in cells[j])
                   for j in synthetic):continue
            # For gallops keep the long gap. Only a phrase-ending extension
            # by one short subdivision may add a genuinely new attack.
            if family=="gallop" and synthetic and (
                    not turnaround or len(synthetic)>1 or synthetic[0]!=idx[-1]):
                continue
            # Never incorporate a cymbal-only strike as a core anchor. An
            # existing movable cymbal in the group can be removed by the
            # thinning fallback; it cannot be silently recolored here.
            if any(j not in anchors for j in existing):continue
            neighbors=[j for j in active if j not in idx and
                       (idx[0]<j<idx[-1] or min(abs(j-idx[0]),abs(j-idx[-1]))*dt<max(.055,p.min_gap_ms/1000)-1e-7)]
            if len(neighbors)> (2 if p.difficulty=="hard" else 1) or any(j in fixed for j in neighbors):
                continue
            # Protect recovery at both ends without moving hits. Existing
            # chart notes outside this window are left entirely untouched.
            if len(active)+len(added)-len(neighbors)>limit:continue
            working=list(notes)
            protected=set(fixed)
            for j in neighbors:working[j]=0
            for j in added:
                if j in backed:
                    working[j]=_color(mapped[j])
                    if "snare" in cells[j] and j%(size//8)==0:protected.add(j)
                else:
                    working[j]=1 if notes[start] in (1,3) else 2
            colors=_motif(working,idx,protected,p)
            if colors is None:continue
            for j,n in zip(idx,colors):working[j]=n
            def can_connect(j):
                if j in fixed or notes[j] or family=="gallop":return False
                if cells[j]&{"crash","tom"}:return False
                if any(abs(j-k)*dt<max(.055,p.min_gap_ms/1000)-1e-7
                       for k,n in enumerate(working) if n in HITS):return False
                if _core_candidate(mapped[j],cells[j]):return True
                if cells[j]&CORE or j%(size//4)==0:return False
                if hat_full and "hihat" in cells[j]:return False
                if p.ride_cymbal_mode=="full_kat" and "ride" in cells[j]:return False
                return len(synthetic)<synthetic_cap
            connected_notes=connect_expansion(working,idx,step,turnaround,can_connect)
            if connected_notes is None:continue
            for j,(a,b) in enumerate(zip(working,connected_notes)):
                if not a and b:
                    if _core_candidate(mapped[j],cells[j]):connected_notes[j]=_color(mapped[j])
                    added.append(j)
            working=connected_notes
            if sum(n in HITS for n in working)>limit:continue
            # Verify the proposal against physical spacing on all newly
            # occupied cells; pre-existing short gaps elsewhere aren't touched.
            occupied=[j for j,n in enumerate(working) if n in HITS]
            if any((b-a)*dt<max(.055,p.min_gap_ms/1000)-1e-7 and
                   (a in added or b in added) for a,b in zip(occupied,occupied[1:])):
                continue
            if any(working[j]!=notes[j] for j in fixed):continue
            # Prefer source-supported subdivisions, minimal removals, and
            # stable call/response placement in the repeated source phrase.
            rank=(match_score(preferred,notes,working),len(backed)/length,start%(size//8)==0,-len(neighbors),-abs((start+idx[-1])/2/size-target),
                  -len(synthetic),-start)
            options.append((rank,working))
    return max(options,key=lambda x:x[0])[1] if options else None
