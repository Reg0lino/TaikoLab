"""Recognize a fast physical 4/4 feel inside a slow authored 4/4 measure.

Two virtual bars are analysis/arrangement units only. The original output
measure, timestamps, meter, tempo, grid length and GP markers are retained.
"""
from collections import Counter
from .musical_tempo_audit import Bar, _groups, _gp_markers, _windows
from .groove_recognition import feature, recognition_rows, repeated_end
from .groove_blocks import arrange_chunk
from .groove_aware import BLOCK_STYLE, HITS
from .groove_memory import settings_key

def arrange_doublepace(data,bars,measures,plans,candidates,blocked,bounds,strict_at,overrides,hat_full,trace,stats):
    report={"recognized_source_bars":0,"recognized_logical_bars":0,"eligible_source_bars":0,
            "changed_source_bars":0,"runs":0,"rejections":{},"blocks":[]}
    stats["doublepace_blocks"]=report
    if not any(p.groove_triple_style==BLOCK_STYLE for p in plans):
        return {},set()
    markers,_=_gp_markers(data,bars)
    if not markers:return {},set()
    virtual=[]
    for i,b in enumerate(bars):
        mid=(b.start+b.end)/2
        virtual.extend((Bar(b.start,mid,4,4,2*i),Bar(mid,b.end,4,4,2*i+1)))
    raw=_groups(virtual,data.get("drum_hits") or [])
    rr=recognition_rows(virtual,raw,{})
    rejections=Counter()
    feats=[]
    for j,b in enumerate(virtual):
        parent=bars[j//2]
        if (parent.numerator,parent.denominator)!=(4,4) or not 86<=parent.bpm<125:
            feats.append(None);continue
        f=feature(b,rr[j],rejections)
        # Genuine slow rock with one snare per half is not a fast pulse.
        if f is not None and (len(f.snare)<2 or f.family not in ("fast_driving","gallop")):
            rejections["not_sustained_fast_backbeat"]+=1
            f=None
        feats.append(f)
    report["rejections"]=dict(rejections)
    vm=[];vp=[];vc={}
    for i,m in enumerate(measures):
        n=len(m.notes)//2
        for h in (0,1):
            j=2*i+h
            b=virtual[j]
            half=m.notes[h*n:(h+1)*n]
            vm.append(m.model_copy(update={"start_sec":b.start,"end_sec":b.end,"bpm":b.bpm,"notes":list(half)}))
            vp.append(plans[i])
            for k in range(n):
                c=candidates.get((i,k+h*n))
                if c is not None:vc[j,k]=c
    recognized=set();eligible=set();chosen={};vtrace={};skipped=Counter()
    from .section_motifs import section_identity
    block_motifs={}
    marker_labels={m["bar"]-1:section_identity(m["label"]) for m in markers}
    local={"changed":0,"removed":0,"added":0,"expanded":0,"selected_patterns":{}}
    for first,end in _windows(bars,markers,max(8,len(bars))):
        origin=next((m["bar"]-1 for m in reversed(markers) if m["bar"]<=first+1),None)
        if origin is None:continue
        start=2*first
        while start<2*end:
            f=feats[start]
            if f is None:start+=1;continue
            stop=max(repeated_end(feats,start,2*end,p) for p in (1,2))
            if stop-start<4:start+=1;continue
            report["runs"]+=1
            recognized.update(range(start,stop))
            chunks=[]
            for j in range(start,stop):
                i=j//2;m=measures[i];p=plans[i]
                if len(m.notes)<32 or len(m.notes)%32:
                    skipped["requires_32_cell_grid"]+=1;continue
                if (i in blocked or p.groove_triple_style!=BLOCK_STYLE or p.difficulty not in ("hard","oni","ura")
                    or p.follow_mode!="drums" or p.is_blast_zone or p.free_timing or m.free_timing
                    or p.low_energy_guitar or getattr(p,"gp_tremolo",False)
                    or strict_at((m.start_sec+m.end_sec)/2,p,overrides)
                    or any(m.start_sec<t<m.end_sec for t in bounds)):
                    skipped["protected_or_course"]+=1;continue
                eligible.add(j)
                key=settings_key(p)
                if not chunks or chunks[-1][0]!=key or chunks[-1][1][-1]!=j-1 or (j%2==0 and m.start_sec in bounds):
                    chunks.append((key,[j]))
                else:chunks[-1][1].append(j)
            for _,chunk in chunks:
                phases={j:j-2*origin for j in chunk}
                chosen.update(arrange_chunk(vm,vp,vc,raw,chunk,phases,hat_full,True,vtrace,local,
                                            motif_store=block_motifs,section_at=lambda j:marker_labels.get(origin)))
            start=stop
    report["recognized_logical_bars"]=len(recognized)
    report["recognized_source_bars"]=len({j//2 for j in recognized})
    report["source_bar_ids"]=sorted({j//2+1 for j in recognized})
    report["skipped_halves"]=dict(skipped)
    report["eligible_source_bars"]=len({j//2 for j in eligible})
    report["eligible_logical_bars"]=len(eligible)
    detail=local.get("groove_blocks",{})
    for key in ("scheduled_calls","committed_calls","patterns","motif_reused","motif_fallbacks","within_call_reused"):
        report[key]=detail.get(key,{} if key=="patterns" else 0)
    def loc(j):return {"bar":(j-1)//2+1,"half":(j-1)%2+1}
    report["blocks"]=[[loc(j) for j in group] for group in detail.get("blocks",[])]
    report["rejected_halves"]=[loc(j) for j in detail.get("rejected_bars",[])]
    report["response_halves"]=len(detail.get("response_bars",[]))
    report["rejection_reasons"]=detail.get("rejection_reasons",{})
    report["rejection_samples"]=[dict(loc(sample["bar"]),**{k:v for k,v in sample.items() if k!="bar"}) for sample in detail.get("rejection_samples",[])]
    changed={}
    claimed={j//2 for j in eligible}
    for i in sorted(claimed):
        m=measures[i]
        n=len(m.notes)//2
        a=chosen.get(2*i,m.notes[:n]);b=chosen.get(2*i+1,m.notes[n:])
        trial=list(a)+list(b)
        if trial==m.notes:
            trace.setdefault(i,{}).update(engine="native_plain",block_role="doublepace_response_or_unsafe")
            continue
        # Guard the join of the virtual halves as well as their interiors.
        active=[j for j,note in enumerate(trial) if note in HITS]
        dt=(m.end_sec-m.start_sec)/len(trial)
        added={j for j,(x,y) in enumerate(zip(m.notes,trial)) if not x and y in HITS}
        if any((y-x)*dt<max(.055,plans[i].min_gap_ms/1000)-1e-7 and
               (x in added or y in added) for x,y in zip(active,active[1:])):
            report.setdefault("join_rejections",[]).append(i+1);continue
        changed[i]=trial
        trace.setdefault(i,{}).update(engine="native_burst",block_role="doublepace_call",pattern_target=3,
            fast_compound=" / ".join(vtrace[j]["fast_compound"] for j in (2*i,2*i+1)
                                     if vtrace.get(j,{}).get("fast_compound")))
        stats["changed"]+=1
        stats["added"]+=len(added)
        stats["expanded"]+=bool(added)
        stats["removed"]+=sum(x in HITS and y==0 for x,y in zip(m.notes,trial))
        stats["selected_patterns"][3]=stats["selected_patterns"].get(3,0)+1
    report["changed_source_bars"]=len(changed)
    return changed,claimed
