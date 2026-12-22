"""Whole-phrase fast groove arrangement; exact source grid is never changed."""
from .groove_expansion import _cells, _core_candidate
from .groove_recognition import backbeat

HITS={1,2,3,4}


def call_geometry(p):
    density=p.groove_triple_density or 0.
    if density<=0:return 8,0
    if p.groove_phrase_cadence=="call_resp_8bar":
        # At high intensity, a four-bar call and four-bar response.
        return (8,4) if density>=.70 else (4,2) if density>=.30 else (8,2) if density>=.15 else (16,2)
    return (4,2) if density>=.45 else (8,2) if density>=.20 else (16,2)


def _colors(p, phase, cycle, group, count):
    base=1+(phase//cycle)%2
    complexity=p.groove_triple_complexity
    if complexity>=.45 and p.difficulty!="hard" and group%2:
        base=3-base
    result=[base]*count
    if count==3 and complexity>=.70 and (p.difficulty!="hard" or group==1):
        result[-1]=3-base
    return result


def chain_bar(m,p,i,candidates,rows,phase,cycle,ending,hat_full):
    """Source-backed whole-bar chain with isolated quarter-pulse recovery."""
    notes=m.notes
    size=len(notes)
    dur=m.end_sec-m.start_sec
    if (not 172<=m.bpm<250 or dur<=0 or size<16 or size%16
        or (m.numerator,m.denominator)!=(4,4) or p.groove_triple_max_hits<3
        or any(n not in (0,1,2,3,4) for n in notes)
        or getattr(p,"gp_tremolo",False)):
        return None
    step=size//16
    dt=dur/size
    if step*dt<max(.055,p.min_gap_ms/1000,15/max(1.,p.groove_triple_max_bpm))-1e-7:
        return None
    cells=_cells(rows,size)
    if any("tom" in v for v in cells.values()):return None
    active={j for j,n in enumerate(notes) if n in HITS}
    mapped={j:candidates.get((i,j)) for j in range(size)}
    backed={j for j in range(size) if _core_candidate(mapped[j],cells[j])}
    if len(active&backed)<4:return None
    snare={round(j*32/size) for j,v in cells.items() if "snare" in v}
    lattice=backbeat(snare,m.bpm) if snare else None
    fixed_color=set()
    fixed_time=set()
    for j in active:
        cls=getattr(mapped[j],"source","")
        if (notes[j] in (3,4) or cls not in ("drum:kick","drum:snare","drum:hihat","drum:ride")
            or cells[j]&{"crash","tom"} or cls.split(":")[-1] not in cells[j]
            or (hat_full and cls=="drum:hihat")
            or (p.ride_cymbal_mode=="full_kat" and cls=="drum:ride")):
            fixed_color.add(j)
        # Retain all strong snare backbeats and quarter pulses; only a
        # non-lattice ghost may be simplified when phase is verified.
        snare_anchor="snare" in cells[j] and (
            lattice is None or round(j*32/size)%lattice[0]==lattice[1])
        if j%(4*step)==0 or snare_anchor or j in fixed_color:fixed_time.add(j)
    limit=int(round(p.max_nps*dur))
    if getattr(p,"density_scale",1.)<.999:limit=min(limit,len(active))
    synthetic_cap={"hard":4,"oni":5,"ura":6}[p.difficulty]
    # Prefer three consecutive triples; phrase endings use two triples
    # followed by single pulses and a longer tail. Alternate placement
    # is a safe fallback, not a random choice for every measure.
    two=[(0,3),(4,3),(8,1),(12,1)]
    three=[(0,3),(4,3),(8,3),(12,1)]
    shifted=[(0,1),(4,3),(8,3),(12,1)]
    separated=[(0,3),(4,1),(8,3),(12,1)]
    variants=[two,shifted,separated,three] if ending else [three,two,shifted,separated]
    for groups in variants:
        idxs=[]
        invalid=False
        for start,count in groups:
            g=tuple((start+k)*step for k in range(count))
            if count==1 and g[0] not in active:
                # A quiet quarter is not a reason to invent a strike.
                continue
            if count==3:
                # One mapped attack inside every triple, plus a second
                # authored core attack somewhere in that same beat.
                beat={j for j in backed if g[0]<=j<g[0]+4*step}
                if not(set(g)&active&backed) or len(beat)<2:
                    invalid=True;break
            idxs.append(g)
        if invalid:continue
        desired={j for g in idxs for j in g}
        added=desired-active
        if fixed_time-desired:continue
        if any((cells[j]&{"kick","snare"} and j not in backed)
               or cells[j]&{"crash","tom"}
               or (hat_full and "hihat" in cells[j])
               or (p.ride_cymbal_mode=="full_kat" and "ride" in cells[j])
               for j in added):continue
        synthetic=added-backed
        if len(synthetic)>synthetic_cap or any(j%(4*step)==0 for j in synthetic):
            continue
        if len(desired)>limit:continue
        # Bounded redistribution, not a raw density increase. Ordinary
        # weak source hits may be dropped; no protected hit disappears.
        removed=active-desired
        if len(removed)>{"hard":5,"oni":5,"ura":6}[p.difficulty]:continue
        trial=[0]*size
        for k,g in enumerate(idxs):
            for j,col in zip(g,_colors(p,phase,cycle,k,len(g))):
                trial[j]=notes[j] if j in fixed_color else col
        occupied=sorted(desired)
        if any((b-a)*dt<max(.055,p.min_gap_ms/1000)-1e-7 for a,b in zip(occupied,occupied[1:])):
            continue
        return trial,tuple(len(g) for g in idxs if len(g)>1)
    return None


def arrange_chunk(measures,plans,candidates,rows,chunk,phases,hat_full,fast,trace,stats):
    """Commit contiguous calls only; missing/protected bars never get bridged."""
    report=stats.setdefault("groove_blocks",{"eligible":0,"scheduled_calls":0,
        "committed_calls":0,"changed":0,"call_bars":[],"response_bars":[],
        "rejected_bars":[],"patterns":{},"blocks":[]})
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
                for i,_,_ in streak:
                    report["rejected_bars"].append(i+1)
                    trace.setdefault(i,{}).update(engine="native_plain",block_role="isolated_call")
                return
            report["committed_calls"]+=1
            report["blocks"].append([j+1 for j,_,_ in streak])
            for j,trial,pattern in streak:
                selected[j]=trial
                report["call_bars"].append(j+1)
                label="+".join(map(str,pattern))
                report["patterns"][label]=report["patterns"].get(label,0)+1
                trace.setdefault(j,{}).update(engine="native_burst",block_role="call",fast_compound=label,pattern_target=3)
        for i in indices:
            ending=phases[i]%cycle==width-1
            result=chain_bar(measures[i],plans[i],i,candidates,rows[i],phases[i],cycle,ending,hat_full)
            if result is None or (streak and i!=streak[-1][0]+1):
                commit()
                streak=[]
            if result is None:
                report["rejected_bars"].append(i+1)
                trace.setdefault(i,{}).update(engine="native_plain",block_role="unsafe_call")
            else:streak.append((i,*result))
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
