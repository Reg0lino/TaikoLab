"""Source-backed compound meter groove planner."""
from math import lcm
from .groove_aware import strict_source_at

def _legacy_meter_pockets(*args, **kwargs):
    return {"eligible": 0, "changed": 0, "bars": []}

# Pulse-aware, additive-only compound groove planner.
COMPOUND_METERS={(3,4),(6,8),(9,8),(12,8)}
COMPOUND_STYLES={"pockets","hybrid","full_phrases","universal","groove_aware","groove_expanded","groove_blocks"}


def compound_claims(measures, plans, difficulty):
    """Reserve only bars whose triple settings opt into the new engine."""
    if difficulty not in ("hard","oni","ura"):
        return set()
    return {i for i,(m,p) in enumerate(zip(measures,plans))
            if (m.numerator,m.denominator) in COMPOUND_METERS
            and p.groove_triple_style in COMPOUND_STYLES
            and (p.groove_triple_density or 0)>0}


def _pulse_pockets(measure, slot, plan, evidence, difficulty, phase):
    """Complete real, anchored 16th-note pockets without deleting the source beat."""
    n,d=measure.numerator,measure.denominator
    native=n*16//d
    width=4 if d==4 else 6
    length=lcm(len(measure.notes),native)
    duration=measure.end_sec-measure.start_sec
    if length>4096 or duration<=0 or not slot.grid_size or duration/native*1000<plan.min_gap_ms:
        return None,0
    stride=length//native
    notes=[0]*length
    for j,c in enumerate(measure.notes):
        notes[j*length//len(measure.notes)]=c
    core={}
    for j,c in evidence:
        if j*length%slot.grid_size==0 and int(c.note_type) in (1,2,3,4):
            k=j*length//slot.grid_size
            core[k]=1 if int(c.note_type) in (1,3) else 2
    cap=min(plan.groove_triple_max_hits//3,1 if difficulty=="hard" else 2)
    density=plan.groove_triple_density or 0
    if density<.70:cap=min(cap,1)
    budget=int(plan.max_nps*duration+1e-8)-sum(bool(c) for c in notes)
    if cap<1 or budget<1:return None,0
    total=0
    for _ in range(cap):
        proposals=[]
        for pulse in range(native//width):
            # Prefer later pulses; maintain an audible opening and leave recovery.
            for pos in range(pulse*width,(pulse+1)*width-2):
                ix=[(pos+j)*stride for j in range(3)]
                codes=[notes[j] for j in ix]
                missing=[j for j in ix if not notes[j]]
                anchored=[j for j in ix if notes[j] in (1,2,3,4) and j in core]
                if not missing or len(missing)>2 or not anchored or len(missing)>budget:
                    continue
                if any(c not in (0,1,2,3,4) for c in codes):
                    continue
                if len(missing)==2 and (difficulty=="hard" or density<.70 or not any(j in core for j in missing)):
                    continue
                # Never invent a pulse downbeat; a missing start needs source evidence.
                if any(j%(width*stride)==0 and j not in core for j in missing):
                    continue
                if len(anchored)+sum(j in core for j in missing)<2:
                    continue
                # Require real breathing room before and after the three-hit run,
                # also on finer/ternary chart grids.
                left=max(0,ix[0]-stride);right=min(length,ix[-1]+stride+1)
                if any(notes[j] and j not in ix for j in range(left,right)):
                    continue
                if any(notes[j] and abs(j-k)*duration/length*1000<plan.min_gap_ms-1e-6
                       for k in missing for j in range(length)):
                    continue
                score=4*sum(j in core for j in missing)+len(anchored)*2-len(missing)+pulse*.15
                # Consistent preference for end-of-pulse pickup on response bars.
                score+=.10*(pos%width if phase%2 else -(pos%width))
                proposals.append((score,pos,ix,missing,anchored))
        if not proposals:break
        _,_,ix,missing,anchored=max(proposals,key=lambda x:(x[0],x[1]))
        for j in missing:
            if j in core:notes[j]=core[j]
            else:
                nearest=min(anchored,key=lambda k:abs(k-j))
                notes[j]=1 if notes[nearest] in (1,3) else 2
        total+=len(missing);budget-=len(missing)
    return (notes,total) if total else (None,0)


def apply_meter_pockets(measures, slots, plans, fused, overrides, difficulty, protected, baseline, trace):
    claims=compound_claims(measures,plans,difficulty)
    # Keep the previous behavior for other meters. Managed compound bars no
    # longer go through the old standalone-pocket pass.
    stats=_legacy_meter_pockets(measures,slots,plans,fused,overrides,difficulty,
                                set(protected)|claims,baseline,trace)
    stats.update(compound_claimed=len(claims),compound_changed=0,compound_added=0,
                 recovery_bars=0,compound_bars=[],meter_rejections={})
    if not claims:return stats
    blocked=set(protected)
    if overrides:
        bounds={t for sec in overrides.sections for t in (sec.start_sec,sec.end_sec)}
        blocked.update(i for i,m in enumerate(measures) if any(m.start_sec<t<m.end_sec for t in bounds))
        for key in overrides.note_edits:
            parts=key.split(":",2)
            if len(parts)==3 and parts[0]==difficulty and parts[1].isdigit():
                blocked.add(int(parts[1]))
    active_roll=False
    for i,m in enumerate(measures):
        if active_roll or any(c>=5 for c in m.notes):blocked.add(i)
        for c in m.notes:
            if c in (5,6,7,9):active_roll=True
            elif c==8:active_roll=False
    evidence={}
    for (i,j),c in fused.items():
        if c.source in ("drum:kick","drum:snare"):
            evidence.setdefault(i,[]).append((j,c))
    last=None;phase=0
    def reject(reason):
        stats["meter_rejections"][reason]=stats["meter_rejections"].get(reason,0)+1
    for i,(m,s,p) in enumerate(zip(measures,slots,plans)):
        key=(id(p.source_section),m.numerator,m.denominator,p.groove_phrase_cadence,i in claims)
        phase=phase+1 if key==last else 0
        last=key
        if i not in claims:continue
        if (i in blocked or m.free_timing or p.free_timing or p.is_blast_zone or p.gp_tremolo or p.gp_accent
            or p.follow_mode not in ("drums","hybrid") or m.bpm>p.groove_triple_max_bpm
            or tuple(m.notes)!=baseline[i] or strict_source_at((m.start_sec+m.end_sec)/2,p,overrides)):
            reject("protected_or_source_policy");continue
        stats["eligible"]+=1
        density=p.groove_triple_density or 0
        # Four-bar call/response; 8-bar setting uses four source recovery bars.
        # Even maximum settings keep at least one half of each phrase unmodified.
        if p.groove_phrase_cadence=="call_resp_8bar":
            active=phase%8<4 and density >= (.20,.50,.35,.70)[phase%4]
        else:
            active=phase%4 in (1,3) and density >= (.25 if phase%4==1 else .55)
        if not active:
            stats["recovery_bars"]+=1;continue
        notes,added=_pulse_pockets(m,s,p,evidence.get(i,[]),difficulty,phase)
        if notes is None:
            reject("no_safe_anchored_pocket");continue
        m.notes=notes
        trace.setdefault(i,{})["engine"]="compound_pulse_pockets"
        stats["changed"]+=1;stats["bars"].append(i+1)
        stats["compound_changed"]+=1;stats["compound_added"]+=added
        stats["compound_bars"].append(i+1)
    return stats
