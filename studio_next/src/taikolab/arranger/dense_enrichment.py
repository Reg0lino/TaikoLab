"""Phrase-aware opt-in development. Only new hits are changed; timing is fixed."""
from bisect import bisect_left, bisect_right, insort
from collections import Counter
from math import ceil, floor, lcm
from .rhythm_pulse import pulse as arrangement_pulse, speed_mode, ceiling, metric_grids

STYLES = {"dense_meter", "compound_overlay"}
AUTO_STYLES = {"pockets", "hybrid", "universal", "full_phrases", "musical_hybrid"}
HITS = {1, 2, 3, 4}

def controls(p, course, overrides, meter):
    course_rule = (getattr(overrides, "difficulty_overrides", {}) or {}).get(course)
    section = getattr(p, "source_section", None)
    section_rule = (getattr(section, "difficulty_rules", {}) or {}).get(course) or section
    scale = (getattr(course_rule, "density_scale", None) or 1.) * getattr(p, "density_scale", 1.)
    triple = float(p.groove_triple_density or 0.)
    quad = float(p.groove_quad_density or 0.)
    stream = float(p.groove_stream_density or 0.)
    # Only interpret the section's combined quads/streams control in this new path.
    local_quad = getattr(section_rule, "groove_quad_density", None)
    if local_quad is None:
        local_quad = getattr(section, "groove_quad_density", None)
    if local_quad is not None:
        stream = float(local_quad)
    comp = float(p.groove_triple_complexity or 0.)
    double = float(p.groove_double_density or 0.)
    # Old planners suppress non-4/4 doubles. Permit local two-note development
    # only in the explicit new style, and never in 3/4.
    if p.groove_triple_style in STYLES and meter not in {(3,4),(4,4)}:
        d = getattr(section_rule, "groove_double_density", None)
        if d is None: d = getattr(section, "groove_double_density", None)
        if d is None: d = (getattr(overrides, "groove_double_density_by_course", {}) or {}).get(course, 0.)
        double = float(d or 0.)
    if meter == (3,4): double = 0.
    return scale, comp, triple, quad, stream, double

def requested(p, course, overrides, meter):
    if course not in ("hard", "oni", "ura"): return False
    scale, comp, triple, quad, stream, double = controls(p, course, overrides, meter)
    if p.groove_triple_style in STYLES:
        return True
    # No behavior change to normal presets or phrase/groove-specific engines.
    return (p.groove_triple_style in AUTO_STYLES and scale >= 1.8 and comp >= .70
            and max(triple, quad, stream) >= .80)

def _signature(m, events):
    dur=m.end_sec-m.start_sec
    if dur<=0:return frozenset()
    drums=[c for c in events if str(c.source).startswith("drum:")]
    use=drums or events
    return frozenset((min(23,max(0,round(24*(c.time_sec-m.start_sec)/dur))),
                      1 if int(c.note_type) in (1,3) else 2)
                     for c in use)

def _similar(a,b):
    return bool(a and b) and len(a & b)/max(1,len(a | b))>=.72

def _section_overlay(p,course):
    sec=getattr(p,"source_section",None)
    rule=(getattr(sec,"difficulty_rules",{}) or {}).get(course)
    return (getattr(rule,"groove_triple_style",None) or
            getattr(sec,"groove_triple_style",None))=="compound_overlay"

def _section_density(p, course):
    sec=getattr(p,"source_section",None)
    rule=(getattr(sec,"difficulty_rules",{}) or {}).get(course)
    return (getattr(rule,"groove_triple_style",None) or
            getattr(sec,"groove_triple_style",None)) in STYLES

def _compound_evidence(m, events, flagged):
    """Require actual off-straight source onsets, not a permissive grid alone."""
    if not flagged: return False
    dur=m.end_sec-m.start_sec
    if dur<=0:return False
    straight=max(1,round(m.numerator*16/m.denominator))
    compound=max(1,round(m.numerator*24/m.denominator))
    phases={round((c.time_sec-m.start_sec)/dur,5) for c in events
            if str(c.source).startswith("drum:")}
    return sum(abs(x*straight-round(x*straight))*dur/straight>.018
               and abs(x*compound-round(x*compound))*dur/compound<=.018
               for x in phases)>=2

def _source_fine_evidence(m, events, grid, focus):
    """Only closely spaced hand hits actually present in this local fill."""
    dur=m.end_sec-m.start_sec
    gap=dur/grid
    hands=sorted({c.time_sec for c in events
                  if str(c.source).startswith("drum:") and
                  any(k in str(c.source) for k in ("snare","tom"))})
    return any(.80*gap<=b-a<=1.20*gap and
               any(x-.02<=a and b<=y+.02 for x,y in focus)
               for a,b in zip(hands,hands[1:]))

def _contexts(measures, slots, plans, evidence):
    """Source-backed classes and bounded phrase phases. Repeated fills are
    classified as grooves unless their actual local activity supports a fill."""
    sig=[_signature(m,evidence.get(i,[])) for i,m in enumerate(measures)]
    contexts=[]
    key=None; phase=0
    for i,(m,p) in enumerate(zip(measures,plans)):
        newkey=(getattr(p,"source_section",None) is not None and id(p.source_section),
                m.numerator,m.denominator,p.groove_triple_style,
                getattr(p,"groove_phrase_cadence","classic_4bar"))
        if newkey!=key:phase=0;key=newkey
        else:phase+=1
        dur=m.end_sec-m.start_sec
        ev=evidence.get(i,[])
        drums=[c for c in ev if str(c.source).startswith("drum:")]
        hand=[c for c in drums if any(x in str(c.source) for x in ("snare","tom"))]
        ht=sorted({round(c.time_sec,5) for c in hand})
        dt=sorted({round(c.time_sec,5) for c in drums})
        repeat=any((measures[j].numerator,measures[j].denominator)==(m.numerator,m.denominator)
                   and getattr(plans[j],"source_section",None) is getattr(p,"source_section",None)
                   and _similar(sig[i],sig[j])
                   for j in range(max(0,i-2),min(len(measures),i+3)) if j!=i)
        close=max(.035,min(.18,dur/9))
        hand_pairs=[(a,b) for a,b in zip(ht,ht[1:]) if b-a<=close]
        compact=max(0,max((bisect_right(ht,t+dur*.35)-k for k,t in enumerate(ht)),default=0))
        toms=sum("tom" in str(c.source) for c in hand)
        triplet=bool(getattr(slots[i],"midi_triplet_evidence",False)) if i<len(slots) else False
        # A triplet grid alone is not a fill; require a real hand cluster.
        fill=(compact>=3 and (toms>=2 or len(hand_pairs)>=2 or triplet))
        # Repeated punk/backbeat patterns are not fills merely because
        # a permissive grid or an alternating snare streak is dense.
        strong=fill and (not repeat or (compact>=5 and toms>=2))
        if strong:kind="fill"
        elif len(dt)>=max(8,round(dur*7)) and not repeat:kind="technical"
        elif repeat:kind="groove"
        else:kind="source"
        # Place fill windows near actual hand clusters, not across the whole measure.
        focus=[]
        if strong:
            focus=[(a,b) for a,b in hand_pairs]
            if not focus and ht:focus=[(ht[0],ht[-1])]
        elif kind=="technical":
            focus=[(a,b) for a,b in zip(dt,dt[1:]) if b-a<=close]
        # Merge only connected local clusters, not unrelated fills across a bar.
        merged=[]
        for a,b in focus:
            if merged and a<=merged[-1][1]+1e-7:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
            else:merged.append((a,b))
        contexts.append((kind,phase,merged,triplet,repeat))
    return contexts

def _cadence_ok(kind, phase, cadence, course, count, i):
    # Real fills can occur anywhere. Repeating source beats retain plain bars.
    if kind=="fill":return True
    if count==1:return True
    # Isolated meter changes may reset local phase on every bar. Give
    # them a stable global pulse instead of rejecting every odd bar.
    if phase==0 and kind=="source":phase=i%4
    if cadence=="call_resp_8bar":
        return phase%8 in (1,3) if course=="hard" else phase%8 in (0,1,2,3)
    if kind=="technical":
        return phase%4 in ((1,3) if course=="hard" else (0,1,3))
    return phase%4 in ((1,3) if course=="hard" else (0,2,3) if course=="ura" else (1,3))

def _chain_safe(times, new, step, max_hits, max_duration):
    """Check real neighboring notes on both sides, including across barlines.
    Existing dense source phrases remain untouched; never extend an overlong chain."""
    if not new:return False
    # Allow mixed subdivision chains to be detected as well: a fast
    # 1/24 window beside a 1/16 window can still be one continuous passage.
    limit=max(step*1.10,min(.14,step*1.7))+1e-7
    lo=bisect_left(times,min(new)-max_duration-limit)
    hi=bisect_right(times,max(new)+max_duration+limit)
    merged=sorted(times[lo:hi]+new)
    for t in new:
        pos=bisect_left(merged,t)
        left=right=pos
        while left>0 and merged[left]-merged[left-1]<=limit:left-=1
        while right+1<len(merged) and merged[right+1]-merged[right]<=limit:right+=1
        if right-left+1>max_hits or merged[right]-merged[left]>max_duration+1e-7:return False
    return True

def _metric_options(m,p,comp,overlay,course,kind,orig,events,focus,compound,section_explicit,phase=0):
    """Select one metric family before ranking grids. Never use a finer
    fallback to meet a note quota. Rate is sixteenth-equivalent BPM (15/gap)."""
    dur=m.end_sec-m.start_sec
    if dur<=0:return []
    meter=(m.numerator,m.denominator)
    native=meter==(3,4) or (meter[1]==8 and meter[0]%3==0)
    if overlay and not native:
        coarse,ordinary,fine=6,12,24
    elif compound and not native:
        coarse,ordinary,fine=(round(m.numerator*d/m.denominator) for d in (12,24,48))
    else:
        coarse,ordinary,fine=(round(m.numerator*d/m.denominator) for d in (8,16,32))
    candidates=[ordinary,coarse]
    # Native 3/4 admits three groups of three eighth-triplet cells.
    # Prefer the ordinary 12-cell grid; use 9 only within the native meter
    # if the physical cap rejects it or no anchored placement can fit.
    if meter==(3,4):
        candidates=[ordinary,9,coarse]
    # Native 3/4 / 6/8: 12-slot development, with an 18/24-slot
    # expansion only in evidence-backed fills or a deliberate section.
    if native and (kind=="fill" or section_explicit):
        # Keep one family per proposal: compound timing uses 18, straight
        # timing uses 24 only when a fine source hand cluster supports it.
        candidate=round(m.numerator*24/m.denominator) if compound else fine
        if candidate>ordinary and (section_explicit or _source_fine_evidence(m,events,candidate,focus)):
            candidates.insert(0,candidate)
    elif section_explicit or (kind=="fill" and _source_fine_evidence(m,events,fine,focus)):
        candidates.insert(0,fine)
    legacy_cap=min({"hard":180.,"oni":210.,"ura":235.}[course],
            float(getattr(p,"groove_triple_max_bpm",235.) or 235.))
    cap=ceiling(p,legacy_cap)
    if arrangement_pulse(p)!=1. or speed_mode(p)!="auto":
        # Explicit pulse setting selects a physical grid family. Mixed speed
        # allows faster native pockets at fills/selected phrase turns.
        candidates=metric_grids(m,p,ordinary,prefer_fast=kind=="fill" or (course!="hard" and phase%4==3 and comp>=.45))

    gap=max(p.min_gap_ms/1000,15.0/cap)
    return [g for g in dict.fromkeys(candidates) if 3<=g<=256 and
            dur/g>=gap-1e-7 and lcm(g,len(orig))<=4096]


def apply(measures, slots, plans, fused, overrides, course, actual_course, protected, trace, *,
          strict_at, allowed_at, source_of):
    stats={"status":"inactive","requested":0,"changed":0,"added":0,"meters":{},
           "rejections":{},"examples":[]}
    rejects=Counter()
    stats["available_meters"] = dict(Counter(f"{m.numerator}/{m.denominator}" for m in measures))
    stats["planned_nps_range"] = [round(min(p.max_nps for p in plans),2),round(max(p.max_nps for p in plans),2)] if plans else []
    stats["planned_gap_ms_range"] = [round(min(p.min_gap_ms for p in plans),2),round(max(p.min_gap_ms for p in plans),2)] if plans else []
    if not any(requested(p,course,overrides,(m.numerator,m.denominator)) for m,p in zip(measures,plans)):
        return stats
    stats["status"]="active"
    blocked=set(protected)
    bounds={t for sec in (getattr(overrides,"sections",[]) or []) for t in (sec.start_sec,sec.end_sec)}
    for key in (getattr(overrides,"note_edits",{}) or {}):
        parts=key.split(":",2)
        if len(parts)==3 and parts[0]==actual_course and parts[1].isdigit():blocked.add(int(parts[1]))
    # Roll interiors can span completely empty bars. Also leave neighboring
    # bars alone so later roll clearance never has to fight this pass.
    active=False; roll_bars=set()
    for i,m in enumerate(measures):
        if active or any(n>=5 for n in m.notes):roll_bars.add(i)
        for n in m.notes:
            if n in (5,6,7,9):active=True
            elif n==8:active=False
    blocked.update(j for i in roll_bars for j in (i-1,i,i+1))
    evidence={}
    for (i,j),c in fused.items():
        if int(c.note_type) in HITS:
            evidence.setdefault(i,[]).append(c)
    contexts=_contexts(measures,slots,plans,evidence)
    times=sorted(m.start_sec+j*(m.end_sec-m.start_sec)/len(m.notes)
                 for m in measures for j,n in enumerate(m.notes) if n in HITS)
    def gap_ok(t,gap):
        pos=bisect_left(times,t)
        return (pos==0 or t-times[pos-1]>=gap-1e-7) and (pos==len(times) or times[pos]-t>=gap-1e-7)
    stats["policy"]="source_metric_v3"
    stats["speed_cap_equiv_bpm"] = max(ceiling(p,min({"hard":180,"oni":210,"ura":235}[course],float(getattr(p,"groove_triple_max_bpm",235.) or 235.))) for p in plans)
    stats["pulse_modes"] = dict(Counter(f"{arrangement_pulse(p)}x/{speed_mode(p)}" for p in plans))
    stats["family_counts"]={}
    stats["max_generated_equiv_bpm"]=0.0
    stats["prior_engine_skipped"]=0
    phrase_families={}
    stats["passages"]={}
    stats["groups"]=0
    for i,(m,p) in enumerate(zip(measures,plans)):
        meter=(m.numerator,m.denominator)
        if not requested(p,course,overrides,meter):continue
        stats["requested"]+=1
        label=f"{meter[0]}/{meter[1]}"
        ms=stats["meters"].setdefault(label,{"requested":0,"changed":0,"before":0,"target":0,"after":0})
        orig=list(m.notes); hits=[j for j,n in enumerate(orig) if n in HITS]; count=len(hits)
        ms["requested"]+=1; ms["before"]+=count; ms["after"]+=count
        dur=m.end_sec-m.start_sec
        mid=(m.start_sec+m.end_sec)/2
        scale,comp,triple,quad,stream,double=controls(p,course,overrides,meter)
        target=min(floor(p.max_nps*dur+1e-8), floor(dur/max(.001,p.min_gap_ms/1000)+1e-8)+1)
        ms["target"]+=max(count,target)
        if i in blocked or getattr(m,"free_timing",False) or p.free_timing or any(m.start_sec+1e-7<t<m.end_sec-1e-7 for t in bounds):
            rejects["protected_grid_roll_manual_or_boundary"]+=1;continue
        if strict_at(mid,p,overrides) or p.groove_triple_style=="source_patterns":
            rejects["strict_source_policy"]+=1;continue
        if p.low_energy_guitar or p.gp_tremolo or p.is_blast_zone:
            rejects["quiet_or_blast_or_tremolo"]+=1;continue
        if count<2 or len(evidence.get(i,[]))<2:
            rejects["insufficient_source_activity"]+=1;continue
        strength=min(1.,max(triple,quad,stream,double))
        if strength<=0:
            rejects["pattern_sliders_zero"]+=1;continue
        # Never stack the new engine on top of a previously generated motif.
        if trace.get(i,{}).get("engine") not in (None,"unchanged"):
            rejects["prior_pattern_engine"]+=1
            stats["prior_engine_skipped"]+=1
            continue
        kind,phase,focus,triplet,repeat=contexts[i]
        stats["passages"][kind]=stats["passages"].get(kind,0)+1
        cadence=getattr(p,"groove_phrase_cadence","classic_4bar")
        overlay=p.groove_triple_style=="compound_overlay"
        explicit_overlay=_section_overlay(p,course)
        section_explicit=_section_density(p,course)
        compound=_compound_evidence(m,evidence[i],triplet)
        if overlay:compound=True
        # A recurring phrase holds its subdivision family. Actual fills can
        # change feel locally when the source confirms it.
        if kind not in ("fill","technical") and not overlay:
            phrase_key=(id(getattr(p,"source_section",None)),meter,i-phase,phase//4,p.groove_triple_style)
            compound=phrase_families.setdefault(phrase_key,compound)
        # A global compound style never blankets straight repeated grooves.
        # A section-level override is intentional but still receives cadence
        # and chain protection. Native compound meters need no overlay.
        native_compound=meter[1]==8 and meter[0]%3==0
        if overlay and not native_compound and meter!=(3,4) and not explicit_overlay:
            # A global overlay must not invent mixed timing inside straight
            # or non-compound odd measures. Explicit per-section style opts in.
            rejects["compound_requires_section_override"]+=1;continue
        if not _cadence_ok(kind,phase,cadence,course,len(measures),i):
            rejects["plain_response_bar"]+=1;continue
        if target<=count:
            rejects["nps_or_gap_ceiling"]+=1;continue
        stream_mode=stream>=max(.50,triple,quad) or (stream>=.5 and stream>=quad and comp>=.75)
        family=4 if quad>=triple and quad>0 else 3 if triple>0 else 2
        if not stream_mode and family==2 and double<=0:
            rejects["no_compatible_family"]+=1;continue
        # Maximum *per developed chain*, not a note-count quota. Source hits
        # are not capped/deleted. Longer streams require local fill evidence.
        upper={"hard":5,"oni":8,"ura":10}[course]
        normal={"hard":3,"oni":4,"ura":5}[course]
        if section_explicit and kind=="fill":upper+=2
        # Native 3/4 triplet cells can touch the following authored pulse.
        # Allow one four-hit chain on Hard, still bounded by actual spacing.
        if meter==(3,4) and course=="hard":normal=max(normal,4)
        max_chain=upper if kind=="fill" else normal
        max_duration={"hard":.65,"oni":.85,"ura":1.05}[course] if kind=="fill" else {"hard":.45,"oni":.60,"ura":.75}[course]
        groups_cap=(2 if kind=="fill" and course=="ura" else 1)
        # A volume slider is not permission to transform the entire groove.
        addition_cap=({"hard":3,"oni":5,"ura":7}[course] if kind=="fill" else
                      {"hard":2,"oni":3,"ura":4}[course])
        if section_explicit and kind=="fill":addition_cap+=2
        target=min(target,count+addition_cap)
        # Slider affects occurrence and number of windows, not a hit quota.
        groups_cap=max(1,ceil(groups_cap*strength))
        if strength<1. and kind!="fill" and (phase%8*37+17)%100>=round(strength*100):
            rejects["pattern_probability"]+=1;continue
        added=0
        group_count=0
        options=_metric_options(m,p,comp,overlay,course,kind,orig,
                                evidence[i],focus,compound,section_explicit,phase)
        cap=ceiling(p,min({"hard":180.,"oni":210.,"ura":235.}[course],
                float(getattr(p,"groove_triple_max_bpm",235.) or 235.)))
        rate_gap=max(p.min_gap_ms/1000,15.0/cap)
        if not options:
            rejects["subdivision_speed_cap_or_grid"]+=1;continue
        for grid in options:
            length=lcm(grid,len(orig));stride=length//grid;step=dur/grid
            notes=[0]*length
            for j,n in enumerate(orig):notes[j*length//len(orig)]=n
            anchors=[j*length//len(orig) for j in hits]
            # No huge invented empty-space bridges or activity before the first hit.
            pulse=length/(2 if overlay or native_compound else max(2,m.numerator))
            last=min(length-1,anchors[-1]+pulse*.5)
            avail=set()
            for k in range(0,length,stride):
                if notes[k] or k<anchors[0] or k>last:continue
                pos=bisect_left(anchors,k)
                if pos and pos<len(anchors) and anchors[pos]-anchors[pos-1]>length*.50:continue
                if min(abs(k-a) for a in anchors)>pulse*.60:continue
                t=m.start_sec+k*dur/length
                if not gap_ok(t,rate_gap) or strict_at(t,p,overrides):continue
                nearest=min(evidence[i],key=lambda c:abs(c.time_sec-t))
                if not allowed_at(source_of(nearest.source),t,p,overrides):continue
                avail.add(k)
            reserved=set()
            # One complete, anchored window per proposal. New hits are never
            # used as anchors for further stream growth.
            max_size=min(max_chain,int(max_duration/step+1+1e-7))
            if stream_mode:
                # Moderate complexity favors triples/quads; long chains only
                # where the source passage is a real fill.
                want=min(max_size, max(3,round(3+(max_chain-3)*comp*stream)))
                if kind in ("groove","source") and phase%4!=3:
                    want=min(want,3 if course=="hard" else 4 if course=="oni" else 5)
                sizes=range(want,2,-1)
            else:sizes=(family,) if family<=max_size else ()
            while avail and group_count<groups_cap and added<target-count:
                choices=[]
                for size in sizes:
                    for start in range(0,length-(size-1)*stride,stride):
                        ix=[start+j*stride for j in range(size)]
                        missing=[k for k in ix if not notes[k]]
                        if not missing or len(missing)>target-count-added or any(k not in avail for k in missing):continue
                        if not any(k in anchors for k in ix):continue
                        # In ordinary grooves, develop around an existing
                        # opening or closing accent, not an arbitrary interior
                        # fragment. Pockets must attach to a real source hit.
                        if kind not in ("fill","technical") and len(measures)>1 and not section_explicit and ix[0] not in anchors and ix[-1] not in anchors:continue
                        if any(k in reserved for k in ix):continue
                        if any(notes[k] and k not in ix for k in range(ix[0],ix[-1]+1)):continue
                        a=m.start_sec+ix[0]*dur/length;b=m.start_sec+ix[-1]*dur/length
                        if focus and not any(a>=x-2*step-1e-7 and b<=y+2*step+1e-7
                                             and a<=y+step and b>=x-step for x,y in focus):continue
                        if kind!="fill" and kind!="technical":
                            # Keep the downbeat and the first portion of a
                            # regular chart recognizable.
                            if ix[0]==0 and not section_explicit:continue
                            if len(measures)>1 and ix[0]<length*.25 and not section_explicit:continue
                        proposed=[m.start_sec+k*dur/length for k in missing]
                        if not _chain_safe(times,proposed,step,max_chain,max_duration):continue
                        preferred_pos=length*(.78 if phase%4==3 else .55 if phase%4==1 else .35)
                        # Prefer a phrase-ending accent/landing; length is
                        # secondary outside an actual fill.
                        score=((size if stream_mode else 0) if kind=="fill" else int(ix[-1] in anchors),
                               len(ix)-len(missing),-abs(start-preferred_pos),
                               -len(missing),start)
                        choices.append((score,ix,missing,proposed))
                    if choices:break
                if not choices:break
                _,ix,missing,proposed=max(choices,key=lambda x:x[0])
                for k,t in zip(missing,proposed):
                    # Synthetic colors follow the nearest original accent.
                    # For compound phrasing use the two dotted pulse groups.
                    color_pos=(k//(length//2))*(length//2) if overlay else k
                    a=min(anchors,key=lambda a:(abs(a-color_pos),a))
                    notes[k]=1 if notes[a] in (1,3) else 2
                    insort(times,t);added+=1;avail.remove(k)
                group_count+=1
                # At least one unfilled grid slot between generated windows.
                reserved.update(range(ix[0]-2*stride,ix[-1]+3*stride,stride))
                avail={k for k in avail if gap_ok(m.start_sec+k*dur/length,rate_gap)}
            if added:
                stats["groups"]+=group_count
                break
        if not added:
            rejects["no_connected_pattern"]+=1;continue
        m.notes=notes
        stats["changed"]+=1;stats["added"]+=added
        ms["changed"]+=1;ms["after"]+=added
        feel="compound" if compound else "native"
        stats["family_counts"][feel]=stats["family_counts"].get(feel,0)+1
        eq=round(15.0*grid/dur,2)
        stats["max_generated_equiv_bpm"]=max(stats["max_generated_equiv_bpm"],eq)
        trace.setdefault(i,{})["density_enrichment"]={"added":added,"grid":grid,"feel":feel,"passage":kind,"groups":group_count,"sixteenth_equiv_bpm":eq,"speed_cap_equiv_bpm":cap}
        trace[i].setdefault("engine","density_enrichment")
        if len(stats["examples"])<12:stats["examples"].append({"bar":i+1,"meter":label,"grid":grid,"before":count,"target":target,"after":count+added,"passage":kind,"groups":group_count,"feel":feel,"sixteenth_equiv_bpm":eq,"speed_cap_equiv_bpm":cap})
    stats["rejections"]=dict(rejects)
    return stats
