"""Whole-phrase fast groove arrangement; exact source grid is never changed."""
from collections import Counter

HITS={1,2,3,4}


def call_geometry(p):
    density=p.groove_triple_density or 0.
    if density<=0:return 8,0
    if p.groove_phrase_cadence=="call_resp_8bar":
        # At high intensity, a four-bar call and four-bar response.
        return (8,4) if density>=.70 else (4,2) if density>=.30 else (8,2) if density>=.15 else (16,2)
    return (4,2) if density>=.45 else (8,2) if density>=.20 else (16,2)


def _colors(p, phase, cycle, group, count):
    # Stable color for an entire call. Balance chooses its dominant hand
    # color; complexity changes only selected triple endings, not every hit.
    balance=max(0.,min(1.,getattr(p,"groove_don_kat_balance",.5)))
    base=2 if ((phase//cycle*37+23)%100)/100<balance else 1
    complexity=max(0.,min(1.,p.groove_triple_complexity))
    if count!=3:return [base]*count
    result=[base]*count
    if p.difficulty=="hard":
        if complexity>=.90 and phase%cycle in (1,3) and group==1:
            result[-1]=3-base
    elif p.difficulty=="oni":
        if complexity>=.55 and phase%cycle%2==1 and group==1:
            result=[3-base]*count
        if complexity>=.85 and phase%cycle%2==1 and group==2:
            result[-1]=3-result[-1]
    elif p.difficulty=="ura":
        if complexity>=.40 and group%2:
            result=[3-base]*count
        if complexity>=.65 and phase%cycle%2==1 and group in (0,2):
            result[-1]=3-result[-1]
    return result


def _motif_signature(rows):
    # Comparison only: use normalized cells, never chart time changes.
    return frozenset((round(frac*32),h["drum_class"]) for frac,h in rows
                     if h.get("source")=="tab" and h.get("drum_class") in ("kick","snare")
                     and 0<=frac<1)


def _compatible(a,b):
    if len(a)<4 or len(b)<4:return False
    overlap=a&b
    return (len(overlap)/len(a|b)>=.70 and
            {c for _,c in overlap}=={"kick","snare"})


def chain_bar(m,p,i,candidates,rows,phase,cycle,ending,hat_full,diagnostics=None,*,preferred=()):
    """Arrange a verified groove as a phrase, not a literal drum transcription.

    Backbeat evidence guides selection, but ordinary drum hits may be omitted
    or recolored in call bars. Strict/manual/fill bars are excluded by caller.
    """
    rejected=Counter()
    diagnostics={} if diagnostics is None else diagnostics
    def fail(reason):
        rejected[reason]+=1
        diagnostics["reasons"]=dict(rejected)
        return None
    notes=m.notes
    size=len(notes)
    dur=m.end_sec-m.start_sec
    diagnostics.update(bpm=round(m.bpm,1),grid=size,notes=sum(n in HITS for n in notes),
                       min_gap_ms=p.min_gap_ms,max_bpm=p.groove_triple_max_bpm,
                       max_nps=p.max_nps,max_hits=p.groove_triple_max_hits)
    if not 172<=m.bpm<250:return fail("tempo")
    if dur<=0 or size<16 or size%16 or (m.numerator,m.denominator)!=(4,4):
        return fail("grid")
    if p.groove_triple_max_hits<3:return fail("max_hits")
    if any(n not in (0,1,2,3,4) for n in notes) or getattr(p,"gp_tremolo",False):
        return fail("roll_or_tremolo")
    step=size//16
    dt=dur/size
    minimum=max(.055,p.min_gap_ms/1000,15/max(1.,p.groove_triple_max_bpm))
    if step*dt<minimum-1e-7:return fail("physical_spacing")
    # Round authored evidence independently of the mapper. Aligned MIDI
    # hits often sit just off a cell; exact class/cell equality is not
    # necessary to establish a beat's identity.
    cells={}
    for frac,h in rows:
        j=round(frac*size)
        if h.get("source")=="tab" and 0<=j<size:
            cells.setdefault(j,set()).add(h["drum_class"])
    if any("tom" in v for v in cells.values()):return fail("tom_fill")
    def classes(j):return cells.get(j,set())
    core={j for j,v in cells.items() if v&{"kick","snare"}}
    snare={j for j,v in cells.items() if "snare" in v}
    active={j for j,n in enumerate(notes) if n in HITS}
    mapped={j:candidates.get((i,j)) for j in range(size)}
    ordinary={"drum:kick","drum:snare","drum:hihat","drum:ride"}
    # Native mapping is independent evidence even if aligned source
    # fractions are off by a cell.
    mapped_core={j for j in active if getattr(mapped[j],"source","") in ("drum:kick","drum:snare")}
    support=core|mapped_core
    diagnostics.update(source_core=len(core),mapped_core=len(mapped_core))
    if len(support)<4 or len(active)<4:return fail("insufficient_core")
    fixed_color=set()
    for j in active:
        cls=getattr(mapped[j],"source","")
        # A small note with no provenance is kept unless there is nearby
        # drum evidence. Do not overwrite actual non-drum or unknown hits.
        near_core=any(abs(j-k)<=max(1,step//2) for k in core)
        if (notes[j] in (3,4) or (cls not in ordinary and not (not cls and near_core))
            or classes(j)&{"crash","tom"}
            or (hat_full and cls=="drum:hihat")
            or (p.ride_cymbal_mode=="full_kat" and cls=="drum:ride")):
            fixed_color.add(j)
    fixed_time=fixed_color|({0} if 0 in active else set())
    limit=int(round(p.max_nps*dur))
    if getattr(p,"density_scale",1.)<.999:limit=min(limit,len(active))
    diagnostics.update(fixed=len(fixed_time),limit=limit)
    synthetic_cap={"hard":6,"oni":7,"ura":7}[p.difficulty]
    # Select original, recognizable triple-chain shapes. A later group
    # may start on an upbeat if the source anchors make that safer.
    # The two-group response ending is deliberately lighter.
    triples=[(0,4,8),(4,8,12),(2,6,10)]
    pairs=[(0,4),(4,8),(0,8),(4,12),(8,12),(2,6),(6,10)]
    variants=pairs+triples if ending else triples+pairs
    # Preserve the lighter end of the call. A recalled shape is only a
    # preference; all local anchor, accent and spacing checks still run.
    if preferred in variants and (not ending or len(preferred)==2):
        variants=[preferred]+[v for v in variants if v!=preferred]
    for starts in variants:
        groups=[tuple((s+k)*step for k in range(3)) for s in starts]
        desired={j for g in groups for j in g}
        # The entire repeated groove already passed recognition. Each
        # triple needs one local beat anchor; not two pre-existing hits
        # on the exact output cells, which defeats creative arranging.
        if any(not any(g[0]-step<=j<=g[-1]+step for j in support) for g in groups):
            rejected["no_local_anchor"]+=1;continue
        # Reserve a real subdivision on each side of the group. Protected
        # accents can be part of triples but cannot be erased or squeezed.
        forbidden={j for g in groups for j in (g[0]-step,g[-1]+step) if 0<=j<size}
        forbidden-=desired
        # On finer grids, even off-sixteenth protected events cannot
        # create a fourth hit between or adjacent to the three strokes.
        if any(j not in desired and any(g[0]-step<=j<=g[-1]+step for g in groups)
               for j in fixed_time):
            rejected["protected_accent_conflict"]+=1;continue
        desired|=fixed_time
        if len(desired)>limit:
            rejected["note_budget"]+=1;continue
        # Recover the underlying pulse with at most one isolated original
        # hit per uncovered beat. Favor quarter pulses, then snare accents.
        pulse_groups=[]
        for q in range(4):
            left=q*4*step;right=left+4*step
            if any(left<=j<right for g in groups for j in g):continue
            if any(left<=j<right for j in desired):continue
            pulse=[j for j in active if left<=j<right and j not in forbidden
                   and all(abs(j-k)*dt>=max(.055,p.min_gap_ms/1000)-1e-7 for k in desired)]
            if pulse and len(desired)<limit:
                j=max(pulse,key=lambda j:(j==left,j in snare,j in support,-j))
                desired.add(j);pulse_groups.append((j,))
        # Bound actual added attacks. Synthesizing a quarter attack is
        # permitted only when a mapped/authored drum pulse is nearby.
        added=desired-active
        new_synthetic={j for j in added if j not in support}
        if len(new_synthetic)>synthetic_cap:
            rejected["synthetic_budget"]+=1;continue
        if any(j%(4*step)==0 and not any(abs(j-k)<=step*2 for k in support)
               for j in new_synthetic):
            rejected["unsupported_quarter_pulse"]+=1;continue
        if any(classes(j)&{"crash","tom"} and j not in core for j in added):
            rejected["omitted_accent"]+=1;continue
        if any((hat_full and "hihat" in classes(j)) or
               (p.ride_cymbal_mode=="full_kat" and "ride" in classes(j)) for j in added):
            rejected["full_cymbal"]+=1;continue
        # No ordinary note-count explosion or uncontrolled thinning.
        # Calls may redistribute weak kicks and snares to preserve rests.
        if len(active-desired)>max(6,len(active)//2):
            rejected["removal_budget"]+=1;continue
        ordered=sorted(desired)
        if any((y-x)*dt<max(.055,p.min_gap_ms/1000)-1e-7 for x,y in zip(ordered,ordered[1:])):
            rejected["output_spacing"]+=1;continue
        # Confirm each run of three is actually isolated in the final shape.
        if any(j not in g and g[0]-step<=j<=g[-1]+step for g in groups for j in desired):
            rejected["burst_not_isolated"]+=1;continue
        trial=[0]*size
        all_groups=sorted(groups+pulse_groups+[(j,) for j in fixed_time if all(j not in g for g in groups)],key=lambda g:g[0])
        for k,g in enumerate(all_groups):
            for j,col in zip(g,_colors(p,phase,cycle,k,len(g))):
                trial[j]=notes[j] if j in fixed_color else col
        diagnostics["reasons"]={}
        diagnostics["starts"]=starts
        return trial,tuple(3 for _ in groups)
    return fail("no_template")

def arrange_chunk(measures,plans,candidates,rows,chunk,phases,hat_full,fast,trace,stats,
                  *,motif_store=None,section_at=None):
    """Commit contiguous calls only; missing/protected bars never get bridged."""
    report=stats.setdefault("groove_blocks",{"eligible":0,"scheduled_calls":0,
        "committed_calls":0,"changed":0,"call_bars":[],"response_bars":[],
        "rejected_bars":[],"patterns":{},"blocks":[],
        "rejection_reasons":{},"rejection_samples":[]})
    from .groove_memory import settings_key
    motif_store={} if motif_store is None else motif_store
    for name in ("motif_reused","motif_fallbacks","within_call_reused"):
        report.setdefault(name,0)
    report["eligible"]+=len(chunk) if fast else 0
    if not fast:
        for i in chunk:trace.setdefault(i,{}).update(engine="native_plain",block_role="non_fast")
        return {}
    cycle,width=call_geometry(plans[chunk[0]])
    groups={}
    for i in chunk:
        phase=phases[i]
        if phase%cycle>=width:
            report["response_bars"].append(i+1)
            trace.setdefault(i,{}).update(engine="native_plain",block_role="response")
        else:
            groups.setdefault(phase//cycle,[]).append(i)
    selected={}
    for _,indices in groups.items():
        report["scheduled_calls"]+=1
        # A call must have at least two consecutive safe bars. Do not
        # salvage isolated successful bars as random decoration.
        streak=[]
        def commit():
            if len(streak)<2:
                for i,_,_,_ in streak:
                    report["rejected_bars"].append(i+1)
                    trace.setdefault(i,{}).update(engine="native_plain",block_role="isolated_call")
                return
            report["committed_calls"]+=1
            report["blocks"].append([j+1 for j,_,_,_ in streak])
            for j,trial,pattern,info in streak:
                key,sig,bpm,starts,expected,kind=info
                if expected and starts==expected:
                    report["motif_reused" if kind=="section" else "within_call_reused"]+=1
                    trace.setdefault(j,{})["block_motif_reused"]=kind
                elif expected:report["motif_fallbacks"]+=1
                if key is not None:
                    entries=motif_store.setdefault(key,[])
                    if len(entries)<12 and not any(_compatible(sig,old[0]) and abs(bpm/old[1]-1)<=.15 for old in entries):
                        entries.append((sig,bpm,starts))
                selected[j]=trial
                report["call_bars"].append(j+1)
                label="+".join(map(str,pattern))
                report["patterns"][label]=report["patterns"].get(label,0)+1
                trace.setdefault(j,{}).update(engine="native_burst",block_role="call",fast_compound=label,pattern_target=3)
        for i in indices:
            ending=phases[i]%cycle==width-1
            diag={}
            sig=_motif_signature(rows[i]);bpm=measures[i].bpm
            label=section_at(i) if section_at is not None else None
            key=(label,phases[i]%cycle,settings_key(plans[i]),cycle,width) if label else None
            entries=motif_store.get(key,[]) if key is not None else []
            match=next((starts for old,tempo,starts in entries
                        if tempo>0 and abs(bpm/tempo-1)<=.15 and _compatible(sig,old)),())
            kind="section"
            if not match and not ending and streak and i==streak[-1][0]+1:
                _,old_sig,old_bpm,old_starts,_,_=streak[-1][3]
                if old_bpm>0 and abs(bpm/old_bpm-1)<=.15 and _compatible(sig,old_sig):
                    match=old_starts;kind="within_call"
            result=chain_bar(measures[i],plans[i],i,candidates,rows[i],phases[i],cycle,ending,hat_full,diag,
                             preferred=match)
            if result is None or (streak and i!=streak[-1][0]+1):
                commit()
                streak=[]
            if result is None:
                report["rejected_bars"].append(i+1)
                for reason in diag.get("reasons",{}):
                    report["rejection_reasons"][reason]=report["rejection_reasons"].get(reason,0)+1
                if len(report["rejection_samples"])<5:
                    report["rejection_samples"].append(dict(bar=i+1,**diag))
                trace.setdefault(i,{}).update(engine="native_plain",block_role="unsafe_call")
            else:streak.append((i,*result,(key,sig,bpm,diag["starts"],match,kind)))
        commit()
    for i,trial in selected.items():
        old=measures[i].notes
        if trial!=old:
            report["changed"]+=1
            stats["changed"]+=1
            add=sum(a==0 and b in HITS for a,b in zip(old,trial))
            stats["added"]+=add
            stats["removed"]+=sum(a in HITS and b==0 for a,b in zip(old,trial))
            stats["expanded"]+=bool(add)
            stats["selected_patterns"][3]=stats["selected_patterns"].get(3,0)+1
    return selected
