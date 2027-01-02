"""Conservative MIDI-authored drum fills; never move accepted timing."""
from collections import Counter
from fractions import Fraction
from bisect import bisect_left
from math import floor
from .roll_evidence import RollEvidence, HAND
from .instrument_development import _manual_bars, _roll_bars, _events, _boundaries
from .roll_spacing import required_gap, source_balloon_target
from .phrase_recovery import _pulse

def source_gap(m,course,overrides):
    base=(getattr(overrides,"breathing_room_by_course",{}) or {}).get(course,0)
    for sec in getattr(overrides,"sections",[]) or []:
        if sec.start_sec<=(m.start_sec+m.end_sec)/2<sec.end_sec:
            local=getattr(sec.difficulty_rules.get(course),"breathing_room",None)
            if local is None:local=sec.breathing_room
            if local is not None:base=local
            break
    return required_gap(m,course)+.25*float(base)

def apply_source_drum_rolls(measures,slots,plans,analysis,route,overrides,fidelity,course,actual_course,warp,min_roll):
    report={"status":"active","eligible":0,"created":0,"examples":[],"rejections":{}}
    blocked=_manual_bars(overrides,actual_course)|_roll_bars(measures)
    evidence=RollEvidence(measures,analysis)
    events=_events(route,warp)
    times=[e[0] for e in events]
    boundaries=_boundaries(overrides)
    rejects=Counter();debt=.5;balloon_debt=.5
    share=float(getattr(overrides,"source_balloon_share",0))
    for i,(m,p) in enumerate(zip(measures,plans)):
        strength=float(p.fill_roll_density or 0)
        if not strength or fidelity[i]!="develop" or i in blocked or m.free_timing or p.free_timing:continue
        span=m.end_sec-m.start_sec
        if span<=0 or not m.notes:continue
        # Never convert mixed-instrument bars or partial sections.
        local=events[bisect_left(times,m.start_sec-1e-7):bisect_left(times,m.end_sec-1e-7)]
        if any(e[2]!="drums" for e in local) or not local:continue
        if any(m.start_sec+.035<b<m.end_sec-.035 for b in boundaries):continue
        kind=evidence.kinds[i]
        fast=kind in ("repeating_groove","mixed_blast") or p.is_blast_zone
        if fast and (course not in ("easy","normal") or len(evidence.events[i])/span<8):
            rejects["protected_groove_or_blast"]+=1;continue
        # Full measure for sustained hand rolls / section-ending fills;
        # otherwise only the latter half of a bar.
        end_section=any(abs(m.end_sec-b)<=.035 for b in boundaries) or i==len(measures)-1
        start_limit=m.start_sec if (kind=="hand_dominant" or end_section or fast) else m.start_sec+span/2
        if not fast:
            ok,why=evidence.window(i,start_limit,m.end_sec)
            if not ok:rejects[why]+=1;continue
        hand=[h.time_sec for h in evidence.events[i] if h.time_sec>=start_limit-.035 and (fast or h.drum_class in HAND)]
        if len(hand)<4:continue
        n=len(m.notes);step=span/n
        # Anchor to a printed MIDI drum attack, not an invented onset.
        candidates=[j for j,v in enumerate(m.notes) if v in (1,2,3,4) and
                    abs(m.start_sec+j*step-hand[0])<=max(.045,step/2) and
                    (slot:=Fraction(j,n)*slots[i].grid_size).denominator==1 and
                    route.report.get(route.primary.get((i,int(slot)), ""),{}).get("role")=="drums"]
        if not candidates:continue
        a=candidates[0];t=m.start_sec+a*step
        b=min(n-1,int((hand[-1]-m.start_sec)/step+0.5)+1)
        if fast:
            # Explicit lower-course compression may clear a short recovery
            # tail, but the following bar (and its downbeat) is untouchable.
            b=min(b,floor((m.end_sec-source_gap(m,actual_course,overrides)-m.start_sec)/step+1e-7))
        if b<=a:continue
        # Preserve following accents, including next-bar downbeats.
        next_hit=None
        for j in range(i,len(measures)):
            bar=measures[j]
            for k,v in enumerate(bar.notes):
                if v and (j>i or (not fast and k>b)):
                    next_hit=bar.start_sec+(bar.end_sec-bar.start_sec)*k/len(bar.notes);break
            if next_hit is not None:break
        # Protect a printed crash/accent at the endpoint.
        if (not fast and m.notes[b]) or (next_hit is not None and next_hit-(m.start_sec+b*step)<source_gap(m,actual_course,overrides)):
            # Reject rather than erase the following accent or truncate a fill.
            rejects["clearance"]+=1;continue
        if (b-a)*step<min_roll or sum(v in (1,2,3,4) for v in m.notes[a:b])<2:continue
        report["eligible"]+=1;debt+=strength
        if debt<1:continue
        debt-=1;balloon_debt+=getattr(p,"source_balloon_share",share)
        marker=7 if balloon_debt>=1 else 5
        if marker==7:
            if next_hit is not None and next_hit-(m.start_sec+b*step)<_pulse(m)-1e-7:
                marker=5
                rejects["balloon_recovery_to_roll"]+=1
            else:
                balloon_debt-=1
                report.setdefault("_balloon_targets",{})[(m.measure_idx,Fraction(a,n),7)]=source_balloon_target((b-a)*step,m,course)
        m.notes[a:b+1]=[marker]+[0]*(b-a-1)+[8]
        if fast:m.notes[b+1:]=[0]*(n-b-1)
        report["created"]+=1
        if len(report["examples"])<12:report["examples"].append({"bar":i+1,"kind":kind,"marker":marker})
    report["rejections"]=dict(rejects)
    return report
