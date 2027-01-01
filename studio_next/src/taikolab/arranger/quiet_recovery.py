"""Quiet-passage rolls backed by actual onset and duration/energy evidence."""
from bisect import bisect_left,bisect_right
from statistics import median
from collections import Counter
from math import isfinite
from .phrase_recovery import _pulse
from .roll_spacing import required_gap

def quiet_candidates(analysis):
    guitar=sorted(getattr(analysis,"guitar_events",[]) or [],key=lambda e:e.time_sec)
    vocals=sorted(getattr(analysis,"vocal_events",[]) or [],key=lambda e:e.time_sec)
    energy=sorted(getattr(analysis,"energy_curve",[]) or [],key=lambda e:e.time_sec)
    et=[e.time_sec for e in energy]
    intervals=[b-a for a,b in zip(et,et[1:]) if 0<b-a<1]
    step=median(intervals) if intervals else 0
    levels=[e.guitar_rms for e in energy if e.guitar_rms>0]
    floor=max(.008,median(levels)*.12) if levels else float("inf")
    out=[];stats=Counter()
    for source,events in (("guitar",guitar),("vocals",vocals)):
        for j,e in enumerate(events):
            a=float(e.time_sec);dur=float(e.duration_sec or 0)
            nxt=events[j+1].time_sec if j+1<len(events) else float("inf")
            stats[source+"_events"]+=1
            if isfinite(dur) and dur>0:
                stats[source+"_duration_events"]+=1
                end=min(a+dur,nxt);basis="source_duration"
            elif source=="guitar" and 0<step<=.35:
                # A gap alone is not a sustain. Require a sampled, contiguous
                # energy envelope beginning at the real guitar onset.
                k=bisect_left(et,a-step*.5);end=a;n=0;last=a
                for p in energy[k:]:
                    if p.time_sec>=nxt or p.time_sec-last>step*1.6 or p.guitar_rms<floor:break
                    end=p.time_sec;last=p.time_sec;n+=1
                if n<3 or end-a<.55:continue
                basis="energy_confirmed";stats["guitar_energy_sustains"]+=1
            else:continue
            if end-a>=.45 and e.strength>=.25:
                out.append((a,end,source,basis))
    return sorted(out),dict(stats)

def apply_quiet_rolls(measures,plans,analysis,overrides,difficulty,*,strengths,sections,
                      safe_bar,roll_strength,strict_at,allowed_at,blocked,make_roll,report,rejects):
    candidates,stats=quiet_candidates(analysis)
    report["quiet_evidence"]=stats
    if difficulty not in ("easy","normal","hard"):return
    begins=[m.start_sec for m in measures]
    drums=sorted((h for h in analysis.drum_hits if h.drum_class in ("kick","snare","tom","crash")),key=lambda h:h.time_sec)
    dt=[h.time_sec for h in drums]
    other=sorted((e.time_sec,source) for source,events in (("guitar",analysis.guitar_events),("vocals",analysis.vocal_events)) for e in events)
    ot=[x[0] for x in other]
    def idx(t):return max(0,min(len(measures)-1,bisect_right(begins,t)-1))
    def at(i,j):
        m=measures[i];return m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes)
    last=-100
    for a,b,source,basis in candidates:
        if a<begins[0] or a>=measures[-1].end_sec:continue
        i=idx(a);m=measures[i];p=plans[i];rs=roll_strength(i)
        if strengths[i]<.5 or rs<=0 or not safe_bar(i):continue
        if i-last<(4 if rs>=.5 else 8):continue
        mode=getattr(p,"follow_mode","")
        if source=="guitar" and mode not in ("guitar","hybrid","drums_guitar","vocals_guitar","all_balanced"):continue
        if source=="vocals" and mode not in ("vocals","hybrid","drums_vocals","vocals_guitar","all_balanced"):continue
        if source=="guitar" and getattr(p,"quiet_guitar_behavior","downbeat")=="empty":continue
        if strict_at(a,p,overrides) or not allowed_at(source,a,p,overrides):continue
        # Quiet means sparse percussion, not merely low average loudness.
        if any(a+.035<h.time_sec<b-.025 for h in drums[bisect_left(dt,a):bisect_left(dt,b)]):
            rejects["quiet_active_percussion"]+=1;continue
        # Competing real vocal/guitar onsets mark phrase changes. Do not
        # overwrite them, even when the source chord technically sustains.
        competing=next((t for t,kind in other[bisect_right(ot,a+.07):bisect_left(ot,b)] if kind!=source),None)
        if competing is not None:b=min(b,competing)
        b=min(b,measures[-1].end_sec)
        sec=sections[i]
        if sec is not None:b=min(b,sec.end_sec)
        pulse=_pulse(m)
        # Find a genuine source-synchronous chart onset (or a quiet empty slot).
        j=round((a-m.start_sec)/(m.end_sec-m.start_sec)*len(m.notes))
        if not 0<=j<len(m.notes) or abs(at(i,j)-a)>min(.10,max(.045,pulse*.26)):continue
        start=at(i,j)
        if b-start<max(.45,pulse*.95):continue
        # Reserve a complete release after the roll, not a note at its end.
        end=b
        for k in range(idx(b),len(measures)):
            following=next((at(k,l) for l,n in enumerate(measures[k].notes) if n in (1,2,3,4,5,6,7,9) and at(k,l)>=b-1e-6),None)
            if following is not None:
                end=min(end,following-required_gap(measures[idx(end)],difficulty));break
        if end-start<max(.45,pulse*.80) or blocked(start,end):continue
        ei=idx(end)
        if not all(safe_bar(k) and sections[k] is sec for k in range(i,ei+1)):continue
        # Only clear generated ordinary hits along the proven sustain. No
        # manual, special notes or explicit source rearticulations are touched.
        if m.notes[j] not in (0,1,2):continue
        if m.notes[j]==0 and any(m.notes):continue
        if any(strict_at(at(k,l),plans[k],overrides) or not allowed_at(source,at(k,l),plans[k],overrides)
               for k in range(i,ei+1) for l,n in enumerate(measures[k].notes) if start<=at(k,l)<=end):continue
        interior=[(k,l,n) for k in range(i,ei+1) for l,n in enumerate(measures[k].notes)
                  if n and start+1e-7<at(k,l)<end-1e-7]
        if any(n not in (1,2) for _,_,n in interior):continue
        snapshot={k:list(measures[k].notes) for k in range(i,ei+1)}
        synthetic=m.notes[j]==0
        for k,l,_ in interior:measures[k].notes[l]=0
        if synthetic:m.notes[j]=1
        if make_roll(i,j,end,"quiet_rolls"):
            last=i
            report["removed_hits"]+=len(interior)
            report["quiet_roll_sources"]=report.get("quiet_roll_sources",{})
            label=source+":"+basis
            report["quiet_roll_sources"][label]=report["quiet_roll_sources"].get(label,0)+1
            report["quiet_source_onsets"]=report.get("quiet_source_onsets",0)+int(synthetic)
            # Report the additional clearing from this wrapper separately.
            report["quiet_sustain_removed"]=report.get("quiet_sustain_removed",0)+len(interior)
        else:
            for k,old in snapshot.items():measures[k].notes=old
