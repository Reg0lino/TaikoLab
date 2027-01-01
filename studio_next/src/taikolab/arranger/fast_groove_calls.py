"""Bounded phrase replacement of repeating source drum grooves on the current grid."""
from bisect import bisect_right
from collections import Counter
from math import floor, lcm
from .rhythm_pulse import pulse, speed_mode, ceiling

HITS={1,2,3,4}
CORE={"kick","snare"}

def apply(measures, slots, source_slots, plans, drum_hits, fused, overrides,
          course, actual_course, protected, trace, *, strict_at, allowed_at):
    stats={"status":"inactive","recognized":0,"eligible":0,"changed":0,
           "response_bars":0,"rejections":{},"examples":[]}
    rejects=Counter()
    if course not in ("hard","oni","ura") or not any(
        p.groove_triple_style=="groove_blocks" and p.groove_triple_density for p in plans):
        return set(),stats
    stats["status"]="pulse_aware_current_grid"
    if not (len(measures)==len(slots)==len(source_slots)==len(plans)) or any(
        m.measure_idx!=i or a.measure_idx!=i or b.measure_idx!=i or
        (m.numerator,m.denominator)!=(a.numerator,a.denominator) or
        (m.numerator,m.denominator)!=(b.numerator,b.denominator) or
        abs(m.start_sec-b.start_sec)>1e-6 or abs(m.end_sec-b.end_sec)>1e-6
        or m.end_sec<=m.start_sec
        for i,(m,a,b) in enumerate(zip(measures,source_slots,slots))):
        stats["status"]="unverified_geometry";return set(),stats
    starts=[m.start_sec for m in measures]
    rows=[[] for m in measures]
    for h in drum_hits:
        if h.source!="tab":continue
        i=bisect_right(starts,h.time_sec)-1
        if i>=0 and h.time_sec<measures[i].end_sec:
            m=measures[i]
            rows[i].append(((h.time_sec-m.start_sec)/(m.end_sec-m.start_sec),h.drum_class))
    features=[]
    for m,rr,p in zip(measures,rows,plans):
        core={(round(t*16),c) for t,c in rr if c in CORE and 0<=round(t*16)<16}
        kicks={j for j,c in core if c=="kick"}; snares={j for j,c in core if c=="snare"}
        # Recognizable regular backbeat, not a blast, tom fill or quiet section.
        ok=((m.numerator,m.denominator)==(4,4) and 78<=m.bpm*pulse(p)<=260
            and 2<=len(kicks)<=8 and 2<=len(snares)<=4 and len(core)>=5
            and not any(c=="tom" for _,c in rr)
            and any((j+8)%16 in snares for j in snares)
            and sum(abs(t*16-round(t*16))>.35 for t,c in rr if c in CORE)<=max(1,len(core)//4))
        features.append(core if ok else None)
    def similar(a,b):
        if not a or not b:return False
        sa={j for j,c in a if c=="snare"};sb={j for j,c in b if c=="snare"}
        return sa==sb and len(a&b)/len(a|b)>=.65
    blocked=set(protected)
    for key in (getattr(overrides,"note_edits",{}) or {}):
        parts=key.split(":",2)
        if len(parts)==3 and parts[0]==actual_course and parts[1].isdigit():blocked.add(int(parts[1]))
    bounds={t for s in (getattr(overrides,"sections",[]) or []) for t in (s.start_sec,s.end_sec)}
    active=False
    for i,m in enumerate(measures):
        if active or any(n>=5 for n in m.notes):blocked.add(i)
        for n in m.notes:
            if n in (5,6,7,9):active=True
            elif n==8:active=False
    # A sustained authored hand stream is a fill, not a call candidate.
    for i,rr in enumerate(rows):
        hand=sorted(t for t,c in rr if c in ("snare","tom"))
        run=1
        for a,b in zip(hand,hand[1:]):
            run=run+1 if 0<b-a<=.075 else 1
            if run>=4:blocked.add(i);break
    evidence={}
    for (i,_),c in fused.items():evidence.setdefault(i,[]).append(c)
    def key(i):
        p=plans[i]
        return (id(p.source_section),p.groove_triple_style,p.follow_mode,p.groove_triple_density,
                p.groove_triple_complexity,p.groove_phrase_cadence,pulse(p),speed_mode(p),ceiling(p,220))
    def eligible(i):
        m,p=measures[i],plans[i]
        if p.groove_triple_style!="groove_blocks" or not p.groove_triple_density or p.follow_mode!="drums":return False
        if i in blocked or p.free_timing or m.free_timing or p.low_energy_guitar or p.gp_tremolo or p.is_blast_zone:
            rejects["protected_or_fill"]+=1;return False
        if strict_at((m.start_sec+m.end_sec)/2,p,overrides):
            rejects["strict"]+=1;return False
        if any(m.start_sec+1e-7<t<m.end_sec-1e-7 for t in bounds):
            rejects["section_boundary"]+=1;return False
        if trace.get(i,{}).get("engine") not in (None,"unchanged"):
            rejects["prior_engine"]+=1;return False
        return True
    def propose(i, phase, color, call_size):
        m,p=measures[i],plans[i];dur=m.end_sec-m.start_sec
        old=m.notes;size=len(old)
        if not size or sum(n in HITS for n in old)<4:return None,"sparse"
        cap=ceiling(p,220.)
        gap=max(p.min_gap_ms/1000,15/cap,.04)
        from fractions import Fraction
        base=Fraction(16)*Fraction(str(pulse(p)))
        if base.denominator!=1 or not 8<=base<=32:return None,"pulse_grid"
        base=int(base)
        mode=speed_mode(p)
        regular_ok=dur/base>=gap-1e-7
        fast_ok=dur/(base*2)>=gap-1e-7
        if mode=="double" and not fast_ok:return None,"speed_cap_double"
        if mode!="double" and not regular_ok:return None,"speed_cap_regular"
        max_count=floor(p.max_nps*dur+1e-7)
        comp=float(p.groove_triple_complexity or 0)
        # Original generic rhythmic vocabulary; each beat may form a pocket.
        # A 2x pocket uses half the selected pulse's ordinary hit interval.
        # Never silently fall back to a slower grid.
        patterns=(
            ((3,0),(3,0),(3,0),(1,0)),
            ((1,0),(3,0),(1,0),(3,0)),
            ((3,0),(4,0),(2,0),(1,0)),
            ((3,0),(3,0),(2,0),(2,0)),
        )
        if course=="hard":
            pattern=patterns[0] if phase%2==0 else patterns[1]
        else:pattern=patterns[phase%len(patterns)]
        # With a half pulse, a bar represents fewer beats. Use the actual
        # pulse groups, not four fictitious beats squeezed into the bar.
        beats=base//4
        pattern=tuple(pattern[k%4] for k in range(beats))
        if mode=="double":
            pattern=tuple((n,1) for n,_ in pattern)
        elif mode in ("auto","mixed") and fast_ok and course!="hard":
            # Escalate selected pockets, not the entire song. Fast windows
            # alternate with normal-speed responses and rest cells.
            pattern=tuple((n, int((k+phase)%3==2 or (phase%4==3 and k==beats-2))) for k,(n,_) in enumerate(pattern))
        if course!="hard" and fast_ok and mode in ("mixed","double","auto") and comp>=.5 and getattr(p,"groove_stream_density",0)>=.45 and phase%2==1 and beats>=2:
            k=beats-2
            # Only a source-supported active pulse can become a mini-stream.
            if sum(1 for t,c in rows[i] if c in CORE and k/beats<=t<(k+1)/beats)>=2:
                pattern=tuple((6 if course=="ura" else 5,1) if j==k else item for j,item in enumerate(pattern))
        step_grid=base*2 if any(f for _,f in pattern) else base
        groups=[]
        for k,(n,fast) in enumerate(pattern):
            beat=k*step_grid//beats
            stride=step_grid//(base*(2 if fast else 1))
            # Cap pocket lengths; regular quads keep a rest before the next
            # group when possible. A phrase ending omits its last accent.
            if k==beats-1 and phase==call_size-1:
                if n==1:continue
                n=min(n,2)
            n=min(n,3 if course=="hard" else 6 if fast else 4)
            if n==4 and not fast and k<beats-1:
                n=3 if phase%2==0 else 4
            if n>=4 and p.groove_quad_density<=0:n=3
            if n==2 and p.groove_double_density<=0 and k!=beats-1:n=1
            group=tuple(beat+j*stride for j in range(n))
            if groups and group and group[0]-groups[-1][-1]<=stride:
                # A full quad must not fuse into the next pocket.
                group=tuple(j+stride for j in group if j+stride<beat+step_grid//beats)
            if group and group[-1]<step_grid:groups.append(group)
        if not groups:return None,"no_groups"
        # Reduce the number of pockets rather than alter their tempo.
        while sum(map(len,groups))>max_count and len(groups)>1:
            group_idx=max(range(1,len(groups)),key=lambda j:len(groups[j]))
            if len(groups[group_idx])>1:groups[group_idx]=(groups[group_idx][0],)
            else:groups.pop()
        if sum(map(len,groups))>max_count:return None,"note_budget"
        length=lcm(size,step_grid)
        if length>4096:return None,"grid_limit"
        selected={j*length//step_grid for grp in groups for j in grp}
        active={j*length//size:n for j,n in enumerate(old) if n in HITS}
        # Keep non-core accents, including crash/tom, full cymbals and non-drum hits,
        # as well as any big notes. Downbeat may change color but never disappear.
        fixed={}
        for j,n in active.items():
            t=j/length
            near=[c for c in evidence.get(i,[]) if abs((c.time_sec-m.start_sec)/dur-t)<=.035]
            core=any(abs(f-t)<=.035 and c in CORE for f,c in rows[i])
            special=any(abs(f-t)<=.035 and c in ("tom","crash") for f,c in rows[i])
            noncore=any(not str(c.source).startswith("drum:") or str(c.source)=="drum:tom" for c in near)
            if n in (3,4) or special or noncore or (not core and j not in selected):
                fixed[j]=n
            elif j==0:
                selected.add(j)
        # A protected accent conflicting with a planned rest rejects the call.
        if set(fixed)-selected:return None,"accent_conflict"
        for group in groups:
            if not any(abs(f-j/step_grid)<=.13 and c in CORE for j in group for f,c in rows[i]):
                return None,"no_local_anchor"
        if len(selected)>max_count:return None,"note_budget"
        trial=[0]*length
        comp=p.groove_triple_complexity or 0
        for k,group in enumerate(groups):
            col=color
            if course in ("oni","ura") and comp>=.45 and (phase+k)%3==2:col=3-color
            for h,j in enumerate(group):
                pos=j*length//step_grid
                c=3-col if len(group)==3 and h==2 and ((course=="ura" and comp>=.65 and k==2) or
                    (course=="oni" and comp>=.65 and phase%2 and k==1)) else col
                trial[pos]=fixed.get(pos,c)
        # Validate exact per-hit source policy and real-time neighbor clearance.
        ts=[m.start_sec+j*dur/length for j,n in enumerate(trial) if n]
        if any(not allowed_at("drums",t,p,overrides) or strict_at(t,p,overrides) for t in ts):
            return None,"source_policy"
        if any(b-a<gap-1e-7 for a,b in zip(ts,ts[1:])):return None,"spacing"
        for neighbor,at_start in ((i-1,True),(i+1,False)):
            if not 0<=neighbor<len(measures):continue
            mm=measures[neighbor];dd=mm.end_sec-mm.start_sec
            hits=[mm.start_sec+j*dd/len(mm.notes) for j,n in enumerate(mm.notes) if n in HITS]
            if hits and (ts[0]-hits[-1] if at_start else hits[0]-ts[-1])<max(.055,p.min_gap_ms/1000)-1e-7:
                return None,"boundary_spacing"
        return trial,None
    claimed=set()
    i=0
    while i<len(measures):
        if not features[i] or plans[i].groove_triple_style!="groove_blocks":
            i+=1;continue
        end=i+1
        while end<len(measures) and key(end)==key(i) and similar(features[i],features[end]) and abs(measures[end].bpm/measures[i].bpm-1)<.10:
            end+=1
        if end-i<4:i=end;continue
        stats["recognized"]+=end-i
        p=plans[i];density=p.groove_triple_density or 0
        cycle=8 if density>=.70 else 4
        call_size=4 if density>=.85 else 2
        if density<.25:cycle=8
        for start in range(i,end,cycle):
            stop=min(start+cycle,end)
            # Keep a real response in every phrase and never edit isolated bars.
            if stop-start<call_size+2:continue
            candidates=[];valid=True
            for j in range(start,start+call_size):
                if not eligible(j):valid=False;break
                stats["eligible"]+=1
                color=1+(j-start)%2
                notes,reason=propose(j,j-start,color,call_size)
                if notes is None:rejects[reason]+=1;valid=False;break
                candidates.append((j,notes))
            if not valid:continue
            for j,notes in candidates:
                old=measures[j].notes
                if notes==old:continue
                measures[j].notes=notes
                trace.setdefault(j,{}).update(engine="native_burst",block_role="call",pattern_target=3)
                stats["changed"]+=1
                if len(stats["examples"])<12:stats["examples"].append({"bar":j+1,"before":sum(n in HITS for n in old),"after":sum(n in HITS for n in notes),"color":"don" if (j-start)%2==0 else "ka","pulse":pulse(plans[j]),"speed_mode":speed_mode(plans[j]),"ceiling":ceiling(plans[j],220),"max_equiv_bpm":round(15/min((b-a)*(measures[j].end_sec-measures[j].start_sec)/len(notes) for a,b in zip([k for k,n in enumerate(notes) if n in HITS],[k for k,n in enumerate(notes) if n in HITS][1:])),1)})
            claimed.update(range(start,stop))
            stats["response_bars"]+=stop-start-call_size
        i=end
    stats["rejections"]=dict(rejects)
    return claimed,stats
