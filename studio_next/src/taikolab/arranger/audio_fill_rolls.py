"""Opt-in CPU audio evidence rolls. Never invent MIDI events or move timing."""
from bisect import bisect_left
from collections import Counter
from fractions import Fraction
from math import floor
from .instrument_development import _manual_bars, _roll_bars, _boundaries
from .roll_evidence import RollEvidence, pulse
from .roll_spacing import source_balloon_target
from .source_drum_rolls import source_gap

def apply_audio_fill_rolls(measures,plans,route,analysis,overrides,course,actual_course,warp,min_roll):
    report={"status":"disabled","evidence_hits":0,"eligible":0,"created":0,"bars":[],"rejections":{}}
    if route is None or not getattr(route,"source_intent",None):return report
    zones=getattr(route,"intent_by_bar",{})
    def intent(i):return zones[i].intent if i in zones else route.source_intent
    eligible_intents=[i for i in range(len(measures)) if intent(i).audio_fill_rolls and intent(i).fidelity=="develop"]
    if not eligible_intents:return report
    evidence=sorted([h.model_copy(update={"time_sec":warp(h.time_sec)}) for h in analysis.audio_drum_hits
                     if h.source!="tab" and h.velocity>=.48],key=lambda h:h.time_sec)
    report["evidence_hits"]=len(evidence)
    report["status"]="active" if evidence else "no_saved_audio_evidence"
    if not evidence:return report
    from types import SimpleNamespace
    classifier=RollEvidence(measures,SimpleNamespace(drum_hits=evidence))
    times=[h.time_sec for h in evidence]
    # Do not use absence caused by weights, vocal priority, or density as
    # permission to refill an intended rest.
    active={a["bar"] for a in route.intent_activity}|route.source_bars
    # Raw selected attacks also reserve their bars, even when the strength
    # threshold removed all of them. Do not turn deliberate omissions into fills.
    eligible_set=set(eligible_intents)
    sha=route.data["sha256"]
    for track in route.data["tracks"]:
        for event in track["events"]:
            pos=route.intent_source_bar(event["time_sec"])
            if pos is not None and pos[0] in eligible_set and pos[0] not in active:
                if intent(pos[0]).nominal_inclusion(track["role"],track_id=track["id"],source_sha256=sha)>0:
                    active.add(pos[0])
    blocked=_manual_bars(overrides,actual_course)|_roll_bars(measures)
    boundaries=_boundaries(overrides)
    following_by_bar={};following=None
    for i in range(len(measures)-1,-1,-1):
        m=measures[i];following_by_bar[i]=following
        j=next((j for j,n in enumerate(m.notes) if n in (1,2,3,4,5,6,7,9)),None)
        if j is not None:following=m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes)
    rejects=Counter();debt=.5;balloons=.5
    for i in eligible_intents:
        m=measures[i];p=plans[i];local=intent(i)
        if i in active or i in blocked or any(m.notes) or m.free_timing or p.free_timing:continue
        if route.routing_mask is not None and m.measure_idx not in route.routing_mask:continue
        if local.primary_roles and "drums" not in local.primary_roles:continue
        if not any(r["role"]=="drums" and local.nominal_inclusion("drums",track_id=r["id"],source_sha256=route.data["sha256"])>0 for r in route.data["tracks"]):continue
        strength=float(p.fill_roll_density or 0)
        if not strength or any(m.start_sec+.001<t<m.end_sec-.001 for t in boundaries):continue
        span=m.end_sec-m.start_sec;step=span/len(m.notes)
        ev=evidence[bisect_left(times,m.start_sec):bisect_left(times,m.end_sec)]
        # Genuine hand fills, or an isolated tightly spaced cymbal strand;
        # repeated mixed kick/snare/blast patterns are never compressed here.
        ok,why=classifier.window(i,m.start_sec,m.end_sec)
        kind="audio_hand_fill"
        if ok: strand=[h for h in ev if h.drum_class in ("snare","tom")]
        else:
            strand=[h for h in ev if h.drum_class in ("hihat","ride","crash")]
            hz=max(.04,pulse(m))
            gaps=[y.time_sec-x.time_sec for x,y in zip(strand,strand[1:])]
            if (len(strand)<5 or len(strand)!=len(ev) or not gaps or
                min(gaps)<.035 or max(gaps)>hz*.65 or
                strand[-1].time_sec-strand[0].time_sec<.55):
                rejects[why]+=1;continue
            kind="audio_cymbal_strand"
        a=round((strand[0].time_sec-m.start_sec)/step)
        if not 0<=a<len(m.notes) or abs(m.start_sec+a*step-strand[0].time_sec)>.045:continue
        # Close on the last detected strike or the next grid step, never
        # after the measure or in the following hit's recovery window.
        end=min(m.end_sec-step,strand[-1].time_sec+step)
        following=following_by_bar[i]
        if following is not None:end=min(end,following-source_gap(m,actual_course,overrides))
        b=min(len(m.notes)-1,floor((end-m.start_sec)/step+1e-7))
        if b<=a or (b-a)*step<max(.6,min_roll):rejects["clearance"]+=1;continue
        report["eligible"]+=1;debt+=strength
        if debt<1:continue
        debt-=1;balloons+=p.source_balloon_share
        marker=5
        if balloons>=1 and (following is None or following-(m.start_sec+b*step)>=pulse(m)):
            marker=7;balloons-=1
            report.setdefault("_balloon_targets",{})[(m.measure_idx,Fraction(a,len(m.notes)),7)]=source_balloon_target((b-a)*step,m,course)
        m.notes[a]=marker;m.notes[b]=8
        route.source_bars.add(i)
        report["created"]+=1;report["bars"].append({"bar":i+1,"kind":kind,"start":a,"grid":len(m.notes)})
    report["rejections"]=dict(rejects)
    return report
