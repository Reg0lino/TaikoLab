"""Source-anchored rolling triples for already selected Classic phrase bars.

Revoice an ordinary middle triple only when the original backbeat and
eighth-note pulse support it. This is not a second density scheduler.
"""
from collections import Counter

HITS={1,2}
STYLES={"hybrid"}


def _runs(notes):
    runs=[]; length=0
    for n in list(notes)+[0]:
        if n in HITS:length+=1
        elif length:
            runs.append(length);length=0
    return runs


def rolling_candidate(base, generated, plan, candidates, i, seed):
    # Use the same actual sixteenth spacing as Classic. The fast-punk /
    # logical half-pace engine is handled separately, never doubled here.
    size=len(base.notes)
    if (size not in (16,32) or len(generated.notes)!=size
        or (base.numerator,base.denominator)!=(4,4)
        or not 135<=base.bpm<=min(205.,getattr(plan,"groove_triple_max_bpm",235.))
        or getattr(plan,"difficulty",None) not in ("hard","oni","ura")
        or getattr(plan,"groove_triple_style",None) not in STYLES
        or getattr(plan,"free_timing",False) or getattr(base,"free_timing",False)
        or getattr(plan,"low_energy_guitar",False) or getattr(plan,"is_blast_zone",False)
        or any(n not in (0,1,2) for n in base.notes+generated.notes)):
        return None,"unsafe_or_out_of_scope"
    den=getattr(plan,"groove_triple_density",None)
    if not (den>0 if den is not None else (getattr(plan,"max_groove_triples",0) or 0)>0):
        return None,"zero_triples"
    u=size//16
    if any(n for k,n in enumerate(base.notes) if k%u) or any(n for k,n in enumerate(generated.notes) if k%u):
        return None,"mixed_subdivision"
    old=list(base.notes[::u]); new=list(generated.notes[::u])
    # Only reshape a middle triple. Preserve all bursts outside that window;
    # never dismantle a stream, quad or paired burst that intersects it.
    groups=[]; start=None
    for k,n in enumerate(new+[0]):
        if n and start is None:start=k
        if not n and start is not None:
            if k-start>=2:groups.append((start,k-1))
            start=None
    middle=[(a,b) for a,b in groups if a<=11 and b>=5]
    if old==new or len(middle)!=1 or middle[0][1]-middle[0][0]!=2:
        return None,"not_single_middle_triple"
    if middle[0][0]<4 or middle[0][1]>12:
        return None,"crossing_burst"
    if any(r>=3 for r in _runs(old)):
        return None,"authored_burst"
    def source(slot):
        c=candidates.get((i,slot*u))
        return getattr(c,"source","")
    if any(source(k) in ("drum:tom","drum:crash") for k in (4,6,7,8,10,12)):
        return None,"source_accent"
    # Match the familiar backbeat with a kick pulse immediately after it.
    if old[4]!=2 or old[12]!=2 or old[6]!=1 or old[8]!=1 or old[5] or old[7] or old[9] or old[11]:
        return None,"not_rolling_pocket"
    if source(4) not in ("","drum:snare") or source(12) not in ("","drum:snare"):
        return None,"backbeat_identity"
    if any(source(k) not in ("","drum:kick") for k in (6,8)):
        return None,"kick_identity"
    # Preserve already-generated outer phrases, and restore the source
    # backbeat in the middle. Do not create a connected quad at the boundary.
    trial=new[:]
    trial[4:13]=old[4:13]
    if trial[3] or (trial[13] and not new[12]):
        return None,"boundary_burst"
    trial[7]=1
    if not trial[10]:
        trial[10]=1
    comp=getattr(plan,"groove_triple_complexity",0.)
    if plan.difficulty!="hard" and comp>=.35:
        variants=((1,1,1),(1,2,1),(1,1,2)) if comp>=.60 else ((1,1,1),(1,2,1))
        trial[6:9]=variants[seed%len(variants)]
    old_count=sum(bool(n) for n in new)
    count=sum(bool(n) for n in trial)
    # A connecting pulse can add one hit to an already-selected phrase;
    # do not thin harder phrases or fight a deliberately reduced density.
    extra=int(getattr(plan,"density_scale",1.)>=.999)
    if count>old_count+extra or count<old_count-1:
        return None,"note_budget"
    dur=base.end_sec-base.start_sec
    if dur<=0 or dur/16*1000<max(55.,getattr(plan,"min_gap_ms",55.))-1e-6:
        return None,"physical_spacing"
    # Account for the actual plan's density rather than inventing extra hits.
    if count>max(old_count,int(getattr(plan,"max_nps",12.)*dur+.5)):
        return None,"nps_budget"
    if trial==new:return None,"already_rolling"
    if any(trial[k]!=new[k] for k in list(range(4))+list(range(13,16))):
        return None,"outer_phrase"
    result=[0]*size
    for k,n in enumerate(trial):result[k*u]=n
    return result,None


def apply_rolling_triples(before,after,plans,candidates,protected=(),memory=None):
    changed=0; rejected=Counter(); out=list(after); changed_bars=[]
    for i,(base,generated,p) in enumerate(zip(before,after,plans)):
        if i in protected or base.notes==generated.notes:continue
        # Deterministic alternating opportunities, keeping the old pool in play.
        phase=memory.reference.get(i,i) if memory is not None else i
        if phase%4==0:continue
        trial,reason=rolling_candidate(base,generated,p,candidates,i,phase)
        if trial is None:rejected[reason]+=1;continue
        out[i]=generated.model_copy(update={"notes":trial})
        changed+=1
        changed_bars.append(i+1)
    return out,dict(changed=changed,bars=changed_bars,rejections=dict(rejected))
