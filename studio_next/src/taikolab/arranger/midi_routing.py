"""Opt-in MIDI track routing: candidate selection before legacy ergonomics.
The alignment clock and the original analysis file are never modified.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from .color_quota import ColorQuota
import math

ROLE_NAMES=("drums","bass","guitar","keys","vocals","percussion","other")
DEFAULT_COLOR_COMPLEXITY={"easy":0.,"normal":.15,"hard":.25,"oni":.80,"ura":.85}

def _course_color_complexity(overrides,course):
    values=getattr(overrides,"groove_triple_complexity_by_course",{}) or {}
    if course in values:return float(values[course])
    if course=="ura" and "oni" in values:return float(values["oni"])
    value=getattr(overrides,"groove_triple_complexity",None)
    return float(value if value is not None else DEFAULT_COLOR_COMPLEXITY.get(course,.25))

def _planned_color_complexity(plans,bar,default):
    if plans is None or not 0<=bar<len(plans):return default
    value=getattr(plans[bar],"groove_triple_complexity",None)
    return default if value is None else float(value)
DRUM_CLASSES={35:"kick",36:"kick",37:"snare",38:"snare",39:"snare",40:"snare",
              41:"tom",43:"tom",45:"tom",47:"tom",48:"tom",50:"tom",
              42:"hihat",44:"hihat",46:"hihat",49:"crash",52:"crash",55:"crash",57:"crash",
              51:"ride",53:"ride",59:"ride"}
AUX=("shaker","tambourine","claps","clap","cowbell","triangle","cabasa","maraca","turntable","scratch","sfx")

def _ka_only_source(row):
    if row.get("role")=="percussion":return True
    name=str(row.get("name","")).casefold()
    return any(term in name for term in AUX)

def source_role(row):
    return row["role"]  # Same canonical role as the inventory and ghost viewer.

def route_weight(spec,row):
    return (spec.role_weights.get(source_role(row),100)*spec.track_weights.get(row["id"],100))/10000 if row["id"] in spec.selected_ids else 0.0

def _attack_score(role,event,beat):
    velocity=event["velocity"]/127
    cls=DRUM_CLASSES.get(event["pitch"],"unknown") if role=="drums" else ""
    emphasis={"kick":0.24,"snare":0.25,"tom":0.18,"crash":0.10,"hihat":-0.18,"ride":-0.12}.get(cls,0)
    return .55*velocity+.32*(1-min(1,abs(beat-round(beat))*2))+emphasis+(.14 if abs(beat)<.08 else 0)

def _quota(groups,weight):
    """Chronological four-bar budgets; no rounding-up on every phrase."""
    debt=.5
    previous_region=None
    for window in sorted(groups):
        # Scoped windows carry (region_start, phrase_index). Reset the
        # fractional budget only at region boundaries, not every phrase.
        if isinstance(window,tuple) and window[0]!=previous_region:
            debt=.5
            previous_region=window[0]
        group=groups[window]
        budget=len(group)*weight+debt
        count=min(len(group),math.floor(budget+1e-9))
        debt=budget-count
        yield from sorted(group,key=lambda x:(-x[0],x[2]["time_sec"],x[2]["pitch"],x[1]["id"]))[:count]

def _merge_family_attacks(rows,role):
    """Union simultaneous family attacks, preserving drum voice identity."""
    groups=defaultdict(list)
    for score,row,event,bar,weight in rows:
        key=(bar,event["pitch"] if role=="drums" else None)
        groups[key].append((score,row,event,bar,weight))
    for hits in groups.values():
        cluster=[]
        def merged(cluster):
            # Pick one real attack, rather than inventing an averaged onset.
            score,row,event,bar,weight=max(cluster,key=lambda x:(x[4]*x[0],x[2]["velocity"],-x[2]["time_sec"],x[1]["id"]))
            event=dict(event)
            if role!="drums":
                event["duration_sec"]=max(0,max(x[2]["time_sec"]+x[2].get("duration_sec",0) for x in cluster)-event["time_sec"])
            return score,row,event,bar,weight
        for hit in sorted(hits,key=lambda x:(x[2]["time_sec"],x[1]["id"],x[2]["pitch"])):
            if cluster and hit[2]["time_sec"]-cluster[0][2]["time_sec"]>.008000001:
                yield merged(cluster)
                cluster=[]
            cluster.append(hit)
        if cluster:yield merged(cluster)

def _eligible_attacks(row,role,track_weight,bar_position,thresholds,window_for_bar,rec):
    """Common evidence scan for both route formats, before any quota."""
    groups=defaultdict(list)
    bars=set()
    for event in row["events"]:
        loc=bar_position(event["time_sec"])
        if loc is None:continue
        bar,beat=loc
        if role not in ("drums","percussion") and event["velocity"]/127<thresholds(role,event["time_sec"]):
            continue
        groups[window_for_bar(bar)].append((_attack_score(role,event,beat),row,event,bar,track_weight))
        bars.add(bar)
        rec["eligible"]+=1
    return groups,bars

def select_events(data,spec,bar_position,thresholds=lambda *_:0.0,window_for_bar=lambda bar:bar//4):
    """Apply per-track inclusion, union family attacks, then apply family quota."""
    if spec.sha256!=data["sha256"]:
        raise ValueError("MIDI routing selection belongs to another source. Scan the current MIDI.")
    if not set(spec.selected_ids)<={r["id"] for r in data["tracks"]}:
        raise ValueError("MIDI routing contains unavailable track IDs. Scan the current MIDI.")
    report={}
    families=defaultdict(list)
    for row in data["tracks"]:
        tid=row["id"];role=source_role(row);weight=route_weight(spec,row)
        track_weight=spec.track_weights.get(tid,100)/100
        rec={"name":row["name"],"role":role,"weight_pct":round(weight*100,2),
             "source_attacks":len(row["events"]),"eligible":0,"after_track_weight":0,
             "family_unique":0,"weighted":0}
        report[tid]=rec
        if weight<=0:continue
        groups,_=_eligible_attacks(row,role,track_weight,bar_position,thresholds,window_for_bar,rec)
        rows=list(_quota(groups,track_weight))
        rec["after_track_weight"]=len(rows)
        families[role].extend(rows)
    return _finish_family_selection(families,spec.role_weights,report,window_for_bar)


def _finish_family_selection(families,role_weights,report,window_for_bar):
    """Shared existing family deduplication and quota, after track selection."""
    chosen=[]
    for role,rows in families.items():
        weight=role_weights.get(role,100)/100
        groups=defaultdict(list)
        for score,row,event,bar,track_weight in _merge_family_attacks(rows,role):
            report[row["id"]]["family_unique"]+=1
            groups[window_for_bar(bar)].append((score*track_weight,row,event,bar,track_weight))
        for _,row,event,bar,track_weight in _quota(groups,weight):
            chosen.append((row,role,weight*track_weight,event))
            report[row["id"]]["weighted"]+=1
    return sorted(chosen,key=lambda x:(x[3]["time_sec"],x[0]["id"],x[3]["pitch"])),report

def select_intent_events(
    data, intent, bar_position, thresholds=lambda *_:0.0,
    window_for_bar=lambda bar:bar//4,
):
    """Opt-in source intent candidate selection on the existing MIDI clock.

    Activity is resolved per bar before track/family quota. The usual
    quota windows are independent. Returns (events, track_report, activity).
    This is a selection-only entry point: no fidelity, blend, phrase lead,
    timing, chart construction or persistence operation is performed here.
    """
    from taikolab.source_intent import SourceIntentV1
    from taikolab.source_intent_resolver import (
        EvidencePresence, InventoryTrack, SourceInventory, resolve_source_activity,
    )

    intent=SourceIntentV1.model_validate(intent)
    sha=data["sha256"]
    tracks=data["tracks"]
    # Validate all identities once before scanning attacks. Exact selections
    # must match this inventory even if no eligible attack is found.
    inventory=SourceInventory(sha256=sha,tracks=tuple(
        InventoryTrack(track_id=row["id"],role=row["role"]) for row in tracks
    ))
    resolve_source_activity(intent,(),inventory=inventory)
    role_weights={w.role:w.percent for w in intent.role_weights}
    track_weights={w.track_id:w.percent for w in intent.track_weights}

    report={}
    prepared=[]
    presence=defaultdict(list)
    for row in tracks:
        tid=row["id"];role=source_role(row)
        authorized=intent.authorization.permits(role,track_id=tid,source_sha256=sha)
        weight=intent.nominal_inclusion(role,track_id=tid,source_sha256=sha)
        track_weight=track_weights.get(tid,100)/100
        rec={"name":row["name"],"role":role,"weight_pct":round(weight*100,2),
             "source_attacks":len(row["events"]),"eligible":0,"after_activity":0,
             "after_track_weight":0,"family_unique":0,"weighted":0,
             "authorization":"not_authorized" if not authorized else
                             "zero_weight" if weight<=0 else "authorized"}
        if "detected_role" in row:rec["detected_role"]=row["detected_role"]
        report[tid]=rec
        if weight<=0:
            continue
        groups,bars=_eligible_attacks(row,role,track_weight,bar_position,thresholds,window_for_bar,rec)
        identity=EvidencePresence(role=role,track_id=tid,source_sha256=sha)
        for bar in bars:
            presence[bar].append(identity)
        if groups:
            prepared.append((tid,role,track_weight,groups))

    # Resolve distinct identities, not individual attacks. Reuse identical
    # activity combinations instead of revalidating on every bar.
    cache={}
    active_by_bar={}
    activity=[]
    for bar,identities in sorted(presence.items()):
        key=tuple(identities)
        if key not in cache:
            cache[key]=resolve_source_activity(intent,key,inventory=inventory)
        resolved=cache[key]
        active_by_bar[bar]={p.track_id for p in resolved.active}
        activity.append({"bar":bar,"status":resolved.status,
                         "active_roles":list(resolved.active_roles),
                         "active_track_ids":[p.track_id for p in resolved.active],
                         "eligible_leads":list(resolved.eligible_leads),
                         "rejected_identities":dict(resolved.rejected)})

    families=defaultdict(list)
    for tid,role,track_weight,groups in prepared:
        filtered={}
        for window,entries in groups.items():
            rows=[item for item in entries if tid in active_by_bar[item[3]]]
            if rows:
                filtered[window]=rows
                report[tid]["after_activity"]+=len(rows)
        rows=list(_quota(filtered,track_weight))
        report[tid]["after_track_weight"]=len(rows)
        families[role].extend(rows)
    chosen,report=_finish_family_selection(families,role_weights,report,window_for_bar)
    if (intent.vocal_sustain_priority and intent.fidelity=="develop" and
        intent.sustain_rolls>0 and intent.blend=="simultaneous" and not intent.primary_roles):
        # Reserve actual selected vocal holds, never reconstruct them or
        # override a strict course/section priority. Other attacks resume at
        # note-off. Selected events are already scoped, weighted and sorted.
        holds=[]
        for _,role,_,event in chosen:
            if role!="vocals" or event.get("duration_sec",0)<1.2:continue
            start=event["time_sec"];end=start+event["duration_sec"]
            if holds and start<=holds[-1][1]:
                holds[-1]=(holds[-1][0],max(end,holds[-1][1]))
            else:holds.append((start,end))
        kept=[];i=0;affected=Counter()
        for item in chosen:
            row,role,_,event=item;t=event["time_sec"]
            while i<len(holds) and holds[i][1]<=t:i+=1
            if role!="vocals" and i<len(holds) and holds[i][0]<=t<holds[i][1]:
                report[row["id"]]["weighted"]-=1
                loc=bar_position(t)
                if loc is not None:affected[loc[0]]+=1
            else:kept.append(item)
        chosen=kept
        for entry in activity:
            if entry["bar"] in affected:
                entry["vocal_sustain_suppressed_attacks"]=affected[entry["bar"]]
    return chosen,report,activity


def phrase_focus_leads(by_slot,window_for_bar=lambda bar:bar//4,preferred_for_window=lambda _:()):
    """Choose at most one lead per four-bar phrase, based on evidence coverage.
    A family's track count does not contribute to lead selection.
    """
    windows=defaultdict(lambda:defaultdict(dict))
    for (bar,slot),options in by_slot.items():
        for score,tid,role,cand in options:
            bars=windows[window_for_bar(bar)][role]
            bars[bar]=max(bars.get(bar,0),score)
    leads={}
    previous=None
    previous_window=None
    for window,families in sorted(windows.items()):
        scores={role:sum(bars.values()) for role,bars in families.items()}
        preferred={r:v for r,v in scores.items() if r in preferred_for_window(window)}
        scores=preferred or scores
        lead=max(scores,key=lambda r:(scores[r],r=="drums",r))
        # Avoid rapid lead hopping when two families have similar evidence.
        predecessor=(window[0],window[1]-1) if isinstance(window,tuple) else window-1
        if previous_window==predecessor and previous in scores and scores[previous]>=.9*scores[lead]:
            lead=previous
        leads[window]=lead
        previous=lead;previous_window=window
    return leads

@lru_cache(maxsize=3)
def _cached(folder,stamp,assignments=(),expected_sha256=None):
    from taikolab.ingest.instrument_reference import load_references
    return load_references(folder,role_overrides=dict(assignments),expected_sha256=expected_sha256)

def references(folder, *, role_overrides=None, expected_sha256=None):
    folder=Path(folder)
    files=[folder/"analysis.json",folder/"alignment.json"]
    midi=next((folder/n for n in ("input.mid","input.midi") if (folder/n).is_file()),None)
    if midi is None:raise ValueError("MIDI routing requires the staged MIDI and captured alignment. Full rebuild required.")
    files.append(midi)
    try:stamp=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in files)
    except OSError as exc:raise ValueError("MIDI routing needs verified captured alignment. Full rebuild required.") from exc
    try:return _cached(str(folder),stamp,tuple(sorted((role_overrides or {}).items())),expected_sha256)
    except (OSError,KeyError,TypeError,EOFError,ImportError) as exc:raise ValueError(f"MIDI routing unavailable: {exc}") from exc

def arrangement_references(folder,settings):
    """Use corrected, pre-collapse MIDI evidence for saved arrangements."""
    if settings is not None and settings.track_role_overrides:
        return references(folder,role_overrides=settings.track_role_overrides,
                          expected_sha256=settings.song.authorization.midi.sha256)
    return references(folder)


def routing_overrides(ov):
    """Legacy source selectors must not silently veto explicit routing.
    Keep geometry, density, color, recovery and manual edit settings untouched.
    """
    from taikolab.schemas import DifficultyRuleOverride
    result=ov.model_copy(deep=True)
    rule_update={"follow_mode":"all_balanced","source_policy":"strict","blend_style":"simultaneous","phrasing_lead":"auto"}
    for difficulty in ("easy","normal","hard","oni","ura"):
        rule=result.difficulty_overrides.get(difficulty) or DifficultyRuleOverride()
        result.difficulty_overrides[difficulty]=rule.model_copy(update=rule_update)
    result.default_blend_style="simultaneous"
    result.default_phrasing_lead="auto"
    for sec in result.sections:
        sec.follow_mode="all_balanced";sec.source_policy="strict"
        sec.blend_style="simultaneous";sec.phrasing_lead="auto"
        for key,rule in sec.difficulty_rules.items():
            sec.difficulty_rules[key]=rule.model_copy(update={**rule_update,"blend_style":"simultaneous","phrasing_lead":"auto"})
    return result

class RouteContext:
    def __init__(self,analysis,slots,cfg,overrides,difficulty=None,output_slots=None,*,routing_mask=None,course=None,source_intent=None,development_strength=0,intent_zones=None):
        from taikolab.schemas import DrumHit, OnsetEvent
        self.data=arrangement_references(cfg.song_dir(analysis.song_id),
            getattr(overrides,"source_arrangement",None) if source_intent is not None else None)
        if source_intent is None:
            spec=overrides.midi_routing
            self.requested={
                "selected_ids":list(spec.selected_ids),"role_weights":dict(spec.role_weights),
                "track_weights":dict(spec.track_weights),"blend_mode":spec.blend_mode,
                "instrument_development":spec.instrument_development,
                "instrument_phrasing":spec.instrument_phrasing,
                "handoff_support":spec.handoff_support,"sustain_rolls":spec.sustain_rolls,
            }
            self.blend_mode=spec.blend_mode
            self.handoff_support=spec.handoff_support
            self.instrument_development=spec.instrument_development
            self.instrument_phrasing=spec.instrument_phrasing
            self.sustain_rolls=spec.sustain_rolls
        else:
            self.requested={"source_intent":source_intent.model_dump(mode="json"),
                            "instrument_development":development_strength}
            self.blend_mode=source_intent.blend
            self.source_intent=source_intent
            self.handoff_support=source_intent.handoff_support
            self.instrument_development=development_strength
            self.instrument_phrasing=source_intent.phrase_awareness
            self.sustain_rolls=source_intent.sustain_rolls
        self.handoff_sections=[(x.start_sec,x.end_sec) for x in overrides.sections]
        self.routing_mask = None if routing_mask is None else set(routing_mask)
        output=output_slots or slots
        starts=[s.start_sec for s in slots]
        windows={}
        previous=object()
        group_start=0
        for i,slot in enumerate(output):
            mid=(slot.start_sec+slot.end_sec)/2
            owner=next((n for n,x in enumerate(overrides.sections) if x.start_sec<=mid<x.end_sec),None)
            identity=(owner,self.routing_mask is None or slot.measure_idx in self.routing_mask)
            if identity!=previous:
                group_start=i
                previous=identity
            windows[i]=(group_start,(i-group_start)//4)
        self.window_for_bar=(lambda bar:bar//4) if self.routing_mask is None else windows.__getitem__
        # Clip pitches sustained across an excluded routing region at its
        # first barline, without altering the captured reference events.
        scope_ends={}
        end=None
        for i in range(len(slots)-1,-1,-1):
            if self.routing_mask is not None and output[i].measure_idx not in self.routing_mask:
                end=slots[i].start_sec
            scope_ends[i]=end
        zone_intent={i:z.intent for z in (intent_zones or ()) for i in range(z.start,z.stop)}
        self.isolated_cymbal_ka_ratio=overrides.isolated_cymbal_ka_ratio if overrides.isolated_cymbal_ka_ratio is not None else 1.0
        self.unknown_drum_ka_ratio=overrides.unknown_drum_ka_ratio if overrides.unknown_drum_ka_ratio is not None else .5
        self.color_complexity=_course_color_complexity(overrides,course or difficulty)
        self.source_ka_balance=float(getattr(overrides,"groove_don_kat_balance",None) if getattr(overrides,"groove_don_kat_balance",None) is not None else .35)
        def locate(t):
            i=bisect_right(starts,t)-1
            if source_intent is not None:
                # Same rounding rule as quantizer, using the binary-searched bar.
                target=i
                if i<0 and slots[0].start_sec-.08<=t<slots[0].start_sec:
                    target=0
                elif 0<=i<len(slots)-1:
                    native=slots[i]
                    if round((t-native.start_sec)/(native.end_sec-native.start_sec)*native.grid_size)>=native.grid_size:
                        target=i+1
                if i<0 and target==0:
                    i=0;t=slots[0].start_sec
                elif target!=i and 0<=i<len(slots) and zone_intent.get(i)==zone_intent.get(target):
                    if self.routing_mask is None or (output[i].measure_idx in self.routing_mask and output[target].measure_idx in self.routing_mask):
                        i=target;t=slots[target].start_sec
            if i<0 or i>=len(slots):return None
            s=slots[i]
            if self.routing_mask is not None and output[i].measure_idx not in self.routing_mask:return None
            if not s.start_sec<=t<s.end_sec:return None
            return i,(t-s.start_sec)/max(.001,s.end_sec-s.start_sec)*s.numerator
        # Keep the existing Instrument/Vocal inclusion strength thresholds.
        def threshold(role,t):
            key="vocal_min_strength" if role=="vocals" else "guitar_min_strength"
            loc=locate(t)
            if loc is not None:
                slot=(output_slots or slots)[loc[0]]
                mid=(slot.start_sec+slot.end_sec)/2
                section=next((x for x in overrides.sections if x.start_sec<=mid<x.end_sec),None)
                if section is not None:
                    rule=section.difficulty_rules.get(course or difficulty) or section.difficulty_rules.get(difficulty)
                    for obj in (rule,section):
                        value=getattr(obj,key,None)
                        if value is not None:return float(value)
            value=getattr(overrides,key,None)
            if source_intent is not None and value is not None:
                return float(value)
            return float(value or getattr(cfg.preset,key,0.0))
        if source_intent is None:
            self.events,self.report=select_events(self.data,spec,locate,threshold,self.window_for_bar)
        else:
            self.intent_source_bar=locate
            self.intent_boundary_rejections=0
            if intent_zones is None:
                self.events,self.report,self.intent_activity=select_intent_events(
                    self.data,source_intent,locate,threshold,self.window_for_bar)
            else:
                from .source_scope import select_scoped_events
                (self.events,self.report,self.intent_activity,self.intent_zone_reports,
                 self.intent_by_bar,scoped_windows)=select_scoped_events(
                     self.data,intent_zones,locate,threshold,select_intent_events)
                self.window_for_bar=scoped_windows.__getitem__
                self.blend_mode="scoped"
                # Clip selected sustains to the source clock's zone boundary.
                clipped=[]
                for row,role,weight,event in self.events:
                    zone=self.intent_by_bar[locate(event["time_sec"])[0]]
                    end=slots[zone.stop-1].end_sec
                    event={**event,"duration_sec":min(event["duration_sec"],max(0.,end-event["time_sec"]))}
                    clipped.append((row,role,weight,event))
                self.events=clipped
        if source_intent is not None:
            # Resolved settings apply on the same bar ownership as selection.
            self.expression_by_bar={}
            for i in range(len(slots)):
                local=self.intent_by_bar[i].intent if hasattr(self,"intent_by_bar") else source_intent
                develop=local.fidelity=="develop"
                self.expression_by_bar[i]={
                    "development_strength":(development_strength if local.development_strength is None else local.development_strength) if develop else 0,
                    "phrase_awareness":local.phrase_awareness if develop else 0,
                    "sustain_rolls":local.sustain_rolls if develop else 0}
            self.instrument_development=max((v["development_strength"] for v in self.expression_by_bar.values()),default=0)
            self.instrument_phrasing=max((v["phrase_awareness"] for v in self.expression_by_bar.values()),default=0)
            self.sustain_rolls=max((v["sustain_rolls"] for v in self.expression_by_bar.values()),default=0)
        if self.routing_mask is not None:
            clipped=[]
            for row,role,weight,event in self.events:
                location=locate(event["time_sec"])
                end=scope_ends[location[0]]
                if end is not None:
                    event={**event,"duration_sec":min(event["duration_sec"],max(0.,end-event["time_sec"]))}
                clipped.append((row,role,weight,event))
            self.events=clipped
        if source_intent is None and not any(route_weight(spec,r)>0 for r in self.data["tracks"]):
            raise ValueError("Choose at least one MIDI track with non-zero inclusion.")
        if source_intent is None and not self.events and self.routing_mask is None:
            raise ValueError("Selected MIDI tracks have no eligible attacks after inclusion weights and strength thresholds.")
        drums=[];vocal=[];instrument=[]
        for row,role,w,event in self.events:
            t=event["time_sec"];v=max(.0,min(1,event["velocity"]/127))
            if role=="drums":
                drums.append(DrumHit(time_sec=t,drum_class=DRUM_CLASSES.get(event["pitch"],"unknown"),
                                     velocity=v,source="tab",pitch=event["pitch"]))
            else:
                onset=OnsetEvent(time_sec=t,strength=v,duration_sec=event["duration_sec"])
                (vocal if role=="vocals" else instrument).append(onset)
        # No excluded sources may influence source-driven recovery/patterns.
        # GP remains available to the original alignment/section logic outside
        # this local arrangement view, but is not routing evidence.
        self.analysis=analysis.model_copy(update={"drum_hits":drums,"vocal_events":vocal,
                                   "guitar_events":instrument,"energy_curve":[],"gp_hints":None})
        self.primary={}
        self.coincident=0
        self.source_bars=set()
        self.silent_bars_cleared=0

    def candidates(self,drum_cands,slots,warp,locate,plans=None):
        from taikolab.arranger.mapper_drums import PlacedCandidate
        by_slot=defaultdict(list)
        by_drum=defaultdict(list)
        bass_colors={}
        for row,role,weight,event in self.events:
            t=warp(event["time_sec"]);loc=locate(t,slots)
            if loc is None:continue
            # The generic quantizer may round a late hit into the next bar.
            # An intent's per-bar fallback must not leak into that bar.
            if hasattr(self,"intent_source_bar"):
                native=self.intent_source_bar(event["time_sec"])
                if native is None or native[0]!=loc[0]:
                    self.intent_boundary_rejections+=1
                    continue
            mask=getattr(self,"routing_mask",None)
            if mask is not None and slots[loc[0]].measure_idx not in mask:continue
            self.source_bars.add(loc[0])
            if role!="drums" and event["duration_sec"]>0:
                end=warp(event["time_sec"]+event["duration_sec"])
                for k in range(loc[0]+1,len(slots)):
                    if slots[k].start_sec>=end or (mask is not None and slots[k].measure_idx not in mask):break
                    self.source_bars.add(k)
            strength=event["velocity"]/127
            priority=(.45+.55*strength)*weight
            if role=="drums":
                by_drum[loc].append((row,role,weight,event))
                continue
            # Source-driven color only; density, inversion and manual edits
            # remain owned by the normal course engine.
            note=(2 if role=="percussion" else
                  1 if role=="bass" or loc[1] % max(1,slots[loc[0]].grid_size//slots[loc[0]].numerator)==0 else 2)
            if role=="bass" and getattr(self,"source_intent",None) is not None:
                # Initial color mapping, not extra notes. Keep bar accents
                # Don; distribute Ka deterministically at the requested balance.
                complexity=_planned_color_complexity(plans,loc[0],self.color_complexity)
                key=(row["id"],complexity)
                if key not in bass_colors:
                    bass_colors[key]=ColorQuota(self.source_ka_balance,complexity)
                if loc[1]!=0 and bass_colors[key].next_ka():note=2
            cand=PlacedCandidate(measure_idx=loc[0],slot_idx=loc[1],time_sec=t,
                                 note_type=note,priority=priority,
                                 source="vocal" if role=="vocals" else "guitar",pitch=event["pitch"])
            by_slot[loc].append((priority,row["id"],role,cand))
        color_quotas={}
        for loc,cand in sorted(drum_cands.items()):
            mask=getattr(self,"routing_mask",None)
            if mask is not None and slots[loc[0]].measure_idx not in mask:continue
            attributable=by_drum.get(loc,[])
            if not attributable:
                # Some drum mappers shift a flam to its hand anchor. Attribute
                # only to a nearby selected drum onset with the same pitch.
                for delta in (-1,1):
                    attributable+=by_drum.get((loc[0],loc[1]+delta),[])
            if not attributable:continue
            pitch=getattr(cand,"pitch",None)
            match=[x for x in attributable if x[3]["pitch"]==pitch] or attributable
            row,_,weight,_=max(match,key=lambda x:(x[2],x[3]["velocity"],x[0]["id"]))
            p=cand.priority*weight
            if _ka_only_source(row):
                cand=replace(cand,note_type=4 if cand.note_type in (3,4) else 2)
            elif getattr(self,"source_intent",None) is not None:
                cymbals={"hihat","ride","crash"}
                voices={DRUM_CLASSES.get(x[3]["pitch"],"unknown") for x in attributable}
                kind=("cymbal" if voices and voices<=cymbals else
                      "unknown" if "unknown" in voices and not voices.intersection({"kick","snare","tom"}) else None)
                if kind and cand.note_type in (1,2,3,4):
                    ratio=self.isolated_cymbal_ka_ratio if kind=="cymbal" else self.unknown_drum_ka_ratio
                    complexity=_planned_color_complexity(plans,loc[0],self.color_complexity)
                    key=(kind,complexity)
                    if key not in color_quotas:color_quotas[key]=ColorQuota(ratio,complexity)
                    ka=color_quotas[key].next_ka()
                    cand=replace(cand,note_type=(4 if ka else 3) if cand.note_type in (3,4) else (2 if ka else 1))
            by_slot[loc].append((p,row["id"],"drums",replace(cand,priority=p)))
        if getattr(self,"source_intent",None) is not None:
            self.feedback_drum_slots={loc:tuple(sorted({x[3]["pitch"] for x in rows})) for loc,rows in by_drum.items() if rows}
            self.feedback_mapped_drum_slots={loc for loc,options in by_slot.items() if any(o[2]=="drums" for o in options)}
        fused={}
        window_for_bar=getattr(self,"window_for_bar",lambda bar:bar//4)
        intent=getattr(self,"source_intent",None)
        zones=getattr(self,"intent_by_bar",None)
        if zones is not None:
            focus={k:v for k,v in by_slot.items() if zones[k[0]].intent.blend=="phrase_focus"}
            self.phrase_leads=phrase_focus_leads(focus,window_for_bar,
                lambda w:zones[w[0]].intent.lead_roles)
        else:
            self.phrase_leads=phrase_focus_leads(by_slot,window_for_bar,
                lambda _:intent.lead_roles if intent else ()) if getattr(self,"blend_mode","simultaneous")=="phrase_focus" else {}
        self.phrase_focus_by_bar={i:self.phrase_leads[window_for_bar(i)] for i in range(len(slots)) if window_for_bar(i) in self.phrase_leads}
        self.lead_by_bar={}
        self.handoff_kinds={}
        self.handoff_report={}
        if getattr(self,"blend_mode","simultaneous")=="adaptive_handoff":
            from .adaptive_handoff import select
            by_slot,self.lead_by_bar,self.handoff_kinds,self.handoff_report=select(
                by_slot,slots,getattr(self,"handoff_sections",()),getattr(self,"handoff_support",0),
                preferred_roles=intent.lead_roles if intent else ())
        elif zones is not None:
            from .adaptive_handoff import select
            partitions=defaultdict(dict)
            for loc,options in by_slot.items():
                partitions[zones[loc[0]].start][loc]=options
            mixed={}
            reports=[]
            for start,local in sorted(partitions.items()):
                zone=zones[start]
                if zone.intent.blend!="adaptive_handoff":
                    mixed.update(local)
                    continue
                chosen,leads,kinds,report=select(local,slots,support=zone.intent.handoff_support,
                    groups=[list(range(zone.start,zone.stop))],preferred_roles=zone.intent.lead_roles)
                mixed.update(chosen)
                self.lead_by_bar.update(leads)
                self.handoff_kinds.update(kinds)
                reports.append({"first_bar":zone.start+1,"last_bar":zone.stop,**report})
            by_slot=mixed
            if reports:self.handoff_report={"zones":reports}
        for loc,options in by_slot.items():
            lead=self.phrase_focus_by_bar.get(loc[0])
            local_intent=zones[loc[0]].intent if zones is not None else intent
            if local_intent is not None and local_intent.blend=="simultaneous" and local_intent.lead_roles:
                # Only collisions are influenced: do not remove other attacks.
                options=[(score*(1.18 if role in local_intent.lead_roles else .90),tid,role,cand)
                         for score,tid,role,cand in options]
            if lead is not None:
                options=[(score*(1.18 if role==lead else .90),tid,role,cand)
                         for score,tid,role,cand in options]
            # Only distinct instrument families reinforce a hit. Multiple
            # guitar channels cannot inflate the collision bonus.
            options.sort(key=lambda x:(-x[0],x[1]))
            score,tid,role,cand=options[0]
            support=len({o[2] for o in options})
            if support>1:self.coincident+=1
            fused[loc]=replace(cand,priority=min(1.25,score+.06*min(3,support-1)))
            self.primary[loc]=tid
        return fused

    def guard_source_silence(self,measures,sustain_positions=()):
        # A MIDI note-off can land in a bar with no new MIDI attacks.
        # Preserve only the matching end marker of an authorized generated
        # sustain; never introduce independent hits into a silent bar.
        from fractions import Fraction
        starts={(i,Fraction(num,den)) for i,num,den in sustain_positions}
        opened=False
        for i,m in enumerate(measures):
            silent=i not in self.source_bars
            cleared=False
            for j,n in enumerate(m.notes):
                if not n:continue
                if silent:
                    if n==8 and opened:
                        opened=False
                        continue
                    m.notes[j]=0;cleared=True
                    continue
                if n in (5,6,7,9):
                    opened=(i,Fraction(j,len(m.notes))) in starts
                elif n==8 or n in (1,2,3,4):
                    opened=False
            if cleared and (getattr(self,"routing_mask",None) is None or m.measure_idx in self.routing_mask):
                self.silent_bars_cleared+=1

    def diagnostics(self,measures,slots):
        from fractions import Fraction
        candidate=Counter(self.primary.values())
        retained=Counter()
        retained_kind=Counter()
        positions={}
        kinds={}
        for (bar,j),track in self.primary.items():
            pos=(bar,Fraction(j,slots[bar].grid_size))
            positions[pos]=track
            if (bar,j) in getattr(self,"handoff_kinds",{}):kinds[pos]=self.handoff_kinds[(bar,j)]
        generated=0;matched=0
        for i,m in enumerate(measures):
            if getattr(self,"routing_mask",None) is not None and m.measure_idx not in self.routing_mask:continue
            for j,n in enumerate(m.notes):
                if n not in (1,2,3,4):continue
                generated+=1
                tid=positions.get((i,Fraction(j,len(m.notes))))
                if tid is not None:
                    retained[tid]+=1;matched+=1
                    kind=kinds.get((i,Fraction(j,len(m.notes))))
                    if kind:retained_kind[kind]+=1
        families={}
        for key,row in self.report.items():
            role=row.get("role","other")
            dest=families.setdefault(role,{k:0 for k in ("source_attacks","eligible","after_track_weight","family_unique","weighted","primary_candidates","retained_source_anchors")})
            for metric in ("source_attacks","eligible","after_track_weight","family_unique","weighted"):
                dest[metric]+=row.get(metric,0)
            dest["primary_candidates"]+=candidate[key]
            dest["retained_source_anchors"]+=retained[key]
        feedback={}
        if hasattr(self,"feedback_drum_slots"):
            downbeat=Counter();cymbal=Counter();unknown=Counter();missing=[];don_cymbals=[]
            for (i,j),pitches in self.feedback_drum_slots.items():
                if not 0<=i<len(measures):continue
                m=measures[i];k=Fraction(j,slots[i].grid_size)*len(m.notes)
                note=m.notes[int(k)] if k.denominator==1 and int(k)<len(m.notes) else 0
                mapped=(i,j) in self.feedback_mapped_drum_slots
                if j==0:
                    downbeat["selected"]+=1
                    if mapped:downbeat["mapped"]+=1
                    if note in (1,2,3,4):downbeat["retained"]+=1
                    elif len(missing)<16:
                        missing.append({"bar":i+1,"stage":"after_mapping" if mapped else "mapper","pitches":pitches})
                classes={DRUM_CLASSES.get(p,"unknown") for p in pitches}
                if classes<={"hihat","ride","crash"}:
                    cymbal["selected"]+=1
                    if note in (1,3):
                        cymbal["don"]+=1
                        if len(don_cymbals)<8:don_cymbals.append({"bar":i+1,"pitches":pitches})
                    elif note in (2,4):cymbal["ka"]+=1
                if "unknown" in classes:
                    cymbal["unknown_voice_slots"]+=1
                    unknown.update(p for p in pitches if p not in DRUM_CLASSES)
            feedback={"downbeats":dict(downbeat),"missing_examples":missing,"cymbal_only":dict(cymbal),
                      "don_examples":don_cymbals,"unknown_pitch_counts":dict(unknown.most_common(12))}
        mask=getattr(self,"routing_mask",None)
        return {"mode":"weighted_midi_tracks","feedback_check":feedback,"weighting":"family_union","blend_mode":getattr(self,"blend_mode","simultaneous"),
            "requested":getattr(self,"requested",{}),
            "scope":{"kind":"section_zone" if mask is not None else "whole_course",
                     "bar_count":len(mask) if mask is not None else len(measures),
                     "source_active_bars":len(self.source_bars),
                     "inventory_counts":"whole MIDI",
                     "candidate_and_retained_counts":"routing scope, before manual edits"},

            "handoff":{**getattr(self,"handoff_report",{}),"retained_by_kind":dict(retained_kind)} if getattr(self,"blend_mode","simultaneous")=="adaptive_handoff" or getattr(self,"handoff_report",{}) else None,
            "families":families,"phrase_leads":[{"first_bar":(i[0]+4*i[1]+1 if isinstance(i,tuple) else 4*i+1),"role":role} for i,role in sorted(getattr(self,"phrase_leads",{}).items())],
            "tracks":{
            key:{**row,"primary_candidates":candidate[key],"retained_source_anchors":retained[key]}
            for key,row in self.report.items()},
            "coincident_slots":self.coincident,"silent_bars_cleared":self.silent_bars_cleared,"generated_single_hits":generated,
            "retained_source_anchors":matched,"unattributed_generated_hits":generated-matched,
            "note":"Retained counts refer to matching generated hit positions before manual edits, not exclusive musical authorship."}
