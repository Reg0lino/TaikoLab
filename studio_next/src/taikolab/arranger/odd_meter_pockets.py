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


def _compound_sections(analysis, measures, warped):
    """Use time-located GP hints on a matching performed grid."""
    if analysis is None or warped:
        return {}
    from .section_motifs import section_identity
    from .musical_tempo_audit import _bars, _gp_markers
    try:
        data=analysis.model_dump(mode="json",include={"midi_measure_spans","gp_hints"})
        bars=_bars(data)
        if len(bars)!=len(measures) or any(
            abs(b.start-m.start_sec)>.001 or abs(b.end-m.end_sec)>.001
            for b,m in zip(bars,measures)):
            return {}
        markers,unresolved=_gp_markers(data,bars)
        if unresolved:return {}
        result={}
        for j,marker in enumerate(markers):
            start=marker["bar"]-1
            end=markers[j+1]["bar"]-1 if j+1<len(markers) else len(bars)
            family=section_identity(marker["label"])
            if family:
                result.update((i,(start,family)) for i in range(start,end))
        return result
    except (AttributeError,ValueError,TypeError,KeyError,IndexError):
        return {}


def _compound_signature(measure, slot, evidence):
    if not slot.grid_size:return frozenset()
    native=measure.numerator*16//measure.denominator
    return frozenset((round(j*native/slot.grid_size),c.source)
                     for j,c in evidence
                     if 0<=j<slot.grid_size and
                     abs(j*native/slot.grid_size-round(j*native/slot.grid_size))<=.25)


def _pulse_pockets(measure, slot, plan, evidence, difficulty, phase, preferred=(), repeat=0):
    """Complete real, anchored 16th-note pockets without deleting the source beat."""
    n,d=measure.numerator,measure.denominator
    native=n*16//d
    width=4 if d==4 else 6
    length=lcm(len(measure.notes),native)
    duration=measure.end_sec-measure.start_sec
    if length>4096 or duration<=0 or not slot.grid_size or duration/native*1000<plan.min_gap_ms:
        return None,0,(),0
    stride=length//native
    notes=[0]*length
    for j,c in enumerate(measure.notes):
        notes[j*length//len(measure.notes)]=c
    core={}
    for j,c in evidence:
        if j*length%slot.grid_size==0 and int(c.note_type) in (1,2,3,4):
            k=j*length//slot.grid_size
            core[k]=1 if int(c.note_type) in (1,3) else 2
    density=plan.groove_triple_density or 0
    # High requested Ura complexity allows one extra anchored pocket,
    # provided the normal hit budget and separation checks still pass.
    advanced_ura=difficulty=="ura" and density>=.85 and plan.groove_triple_complexity>=.65
    cap=min(plan.groove_triple_max_hits//3,1 if difficulty=="hard" else 3 if advanced_ura else 2)
    if density<.70:cap=min(cap,1)
    budget=int(plan.max_nps*duration+1e-8)-sum(bool(c) for c in notes)
    if cap<1 or budget<1:return None,0,(),0
    total=0
    chosen=[]
    varied=0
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
                    # A real kick/snare anchor and two already-playable hits
                    # suffice for a single insertion on high-density Ura.
                    # Never relocate/recolor existing or source-backed hits.
                    if not (advanced_ura and len(missing)==1 and len(anchored)==1
                            and sum(c in (1,2,3,4) for c in codes)==2):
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
                # Rhyme with earlier compatible phases, but only among safe proposals.
                if pos in preferred:score+=100
                proposals.append((score,pos,ix,missing,anchored))
        if not proposals:break
        _,pos,ix,missing,anchored=max(proposals,key=lambda x:(x[0],x[1]))
        chosen.append(pos)
        for j in missing:
            if j in core:notes[j]=core[j]
            else:
                nearest=min(anchored,key=lambda k:abs(k-j))
                notes[j]=1 if notes[nearest] in (1,3) else 2
                # Only synthetic hits may vary. Source-backed hits stay intact.
                # Repeat phases keep their rhythm; Hard stays monochrome here.
                complexity=max(0.,min(1.,plan.groove_triple_complexity))
                balance=max(0.,min(1.,plan.groove_don_kat_balance))
                chance=complexity*(.25 if difficulty=="oni" else .50)
                token=(repeat*37+phase%4*17+pos*13+j//stride*7)%100
                if difficulty in ("oni","ura") and pos in preferred and repeat>0 and token<chance*100:
                    color=2 if (token*43)%100<balance*100 else 1
                    varied+=int(color!=notes[j])
                    notes[j]=color
        total+=len(missing);budget-=len(missing)
    return (notes,total,tuple(chosen),varied) if total else (None,0,(),0)


def apply_meter_pockets(measures, slots, plans, fused, overrides, difficulty, protected, baseline, trace, *, analysis=None, warped=False):
    claims=compound_claims(measures,plans,difficulty)
    # Keep the previous behavior for other meters. Managed compound bars no
    # longer go through the old standalone-pocket pass.
    stats=_legacy_meter_pockets(measures,slots,plans,fused,overrides,difficulty,
                                set(protected)|claims,baseline,trace)
    stats.update(compound_claimed=len(claims),compound_changed=0,compound_added=0,
                 recovery_bars=0,compound_bars=[],meter_rejections={},
                 motif_matches=0,motifs_reused=0,motif_fallbacks=0,motif_colors_varied=0,
                 motif_entries=0,gp_motif_bars=0,motif_reused_bars=[])
    # An additive second chance on ordinary 4/4 only if the legacy
    # pockets/hybrid pass left the bar untouched. Do not claim these bars
    # ahead of the legacy engine; preserve its successful phrases.
    ura_extra={i for i,(m,p) in enumerate(zip(measures,plans))
               if difficulty=="ura" and (m.numerator,m.denominator)==(4,4)
               and p.groove_triple_style in ("pockets","hybrid")
               and (p.groove_triple_density or 0)>=.85
               and p.groove_triple_complexity>=.65}
    stats.update(ura_extra_candidates=len(ura_extra),ura_extra_changed=0,ura_extra_added=0,
                 ura_extra_bars=[],ura_extra_rejections={})
    if not claims and not ura_extra:return stats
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
    from .section_motifs import section_identity
    gp_sections=_compound_sections(analysis,measures,warped)
    stats["gp_motif_bars"]=sum(i in gp_sections for i in claims)
    memory={}
    last=None;phase=0;segment=0
    def reject(reason):
        stats["meter_rejections"][reason]=stats["meter_rejections"].get(reason,0)+1
    for i,(m,s,p) in enumerate(zip(measures,slots,plans)):
        gp=gp_sections.get(i)
        section=p.source_section
        key=(id(section),gp[0] if gp else None,m.numerator,m.denominator,p.groove_phrase_cadence,i in claims)
        if key==last:phase+=1
        else:phase=0;segment+=1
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
        # Authored section boundaries reset phase. Unknown labels are only
        # reused within the same contiguous run, never across unrelated sections.
        family=section_identity(getattr(section,"label",None)) or (gp[1] if gp else None)
        period=8 if p.groove_phrase_cadence=="call_resp_8bar" else 4
        bucket=(family or ("local",segment),m.numerator,m.denominator,phase%period,
                p.groove_phrase_cadence,p.groove_triple_style,p.follow_mode)
        sig=_compound_signature(m,s,evidence.get(i,[]))
        candidates=memory.get(bucket,[])
        compatible=[]
        for old_sig,old_bpm,positions,uses in candidates:
            if len(sig)<2 or old_bpm<=0 or abs(m.bpm/old_bpm-1)>.15:continue
            shared=sig&old_sig
            if len(shared)/len(sig|old_sig)>=.70 and {t for _,t in shared}=={"drum:kick","drum:snare"}:
                compatible.append((len(shared)/len(sig|old_sig),positions,uses,old_sig,old_bpm))
        match=max(compatible,key=lambda v:v[0]) if compatible else None
        preferred=match[1] if match else ()
        if match:stats["motif_matches"]+=1
        notes,added,positions,varied=_pulse_pockets(m,s,p,evidence.get(i,[]),difficulty,phase,
                                                  preferred,match[2]+1 if match else 0)
        if notes is None:
            if match:stats["motif_fallbacks"]+=1
            reject("no_safe_anchored_pocket");continue
        reused=bool(set(positions)&set(preferred))
        if reused:
            stats["motifs_reused"]+=1
            stats["motif_reused_bars"].append(i+1)
            old=(match[3],match[4],match[1],match[2])
            candidates[candidates.index(old)]=(old[0],old[1],old[2],old[3]+1)
        elif match:stats["motif_fallbacks"]+=1
        if not match and len(sig)>=2 and len(candidates)<16:
            memory.setdefault(bucket,candidates).append((sig,m.bpm,positions,0))
            stats["motif_entries"]+=1
        stats["motif_colors_varied"]+=varied
        m.notes=notes
        trace.setdefault(i,{})["engine"]="compound_pulse_pockets"
        if reused:trace[i]["compound_motif_reused"]=True
        stats["changed"]+=1;stats["bars"].append(i+1)
        stats["compound_changed"]+=1;stats["compound_added"]+=added
        stats["compound_bars"].append(i+1)
    # Secondary Ura pass: fixed two response positions per local four-bar
    # group. Preserve recovery and never replace notes or change grids of
    # other bars. Source/section and manual-edit protections are shared.
    extra_phase=0
    previous=None
    def extra_reject(reason):
        reasons=stats["ura_extra_rejections"]
        reasons[reason]=reasons.get(reason,0)+1
    for i,(m,s,p) in enumerate(zip(measures,slots,plans)):
        gp=gp_sections.get(i)
        key=(id(p.source_section),gp[0] if gp else None,m.numerator,m.denominator,
             p.groove_phrase_cadence,i in ura_extra)
        extra_phase=extra_phase+1 if key==previous else 0
        previous=key
        if i not in ura_extra:continue
        if extra_phase%4 not in (1,3):
            extra_reject("recovery");continue
        if (i in blocked or m.free_timing or p.free_timing or p.is_blast_zone
            or p.gp_tremolo or p.gp_accent or p.low_energy_guitar
            or p.follow_mode not in ("drums","hybrid") or m.bpm>p.groove_triple_max_bpm
            or tuple(m.notes)!=baseline[i]
            or strict_source_at((m.start_sec+m.end_sec)/2,p,overrides)):
            extra_reject("protected_or_existing_phrase");continue
        notes,added,_,_=_pulse_pockets(m,s,p,evidence.get(i,[]),difficulty,extra_phase)
        if notes is None:
            extra_reject("no_safe_anchored_pocket");continue
        m.notes=notes
        trace.setdefault(i,{})["engine"]="ura_anchored_extra_pockets"
        stats["ura_extra_changed"]+=1
        stats["ura_extra_added"]+=added
        stats["ura_extra_bars"].append(i+1)
        stats["changed"]+=1
        stats["bars"].append(i+1)
    # Existing caller logs only when eligible is nonzero.
    stats["eligible"]+=len(ura_extra)
    return stats
