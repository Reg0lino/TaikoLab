"""Explicit, reversible 3/4 -> paired 6/8 source-grid interpretation."""
from __future__ import annotations
from collections import Counter
from dataclasses import replace
from math import lcm
from statistics import median

MAX_ERROR_SEC = .002
EPS = .025

def groups(count, starts):
    starts = set(starts)
    if any(i < 0 or i + 1 >= count or i+1 in starts for i in starts):
        raise ValueError("Invalid or overlapping 3/4 source bar pairs.")
    i = 0
    while i < count:
        pair = i in starts
        yield (i, i+1) if pair else (i,)
        i += 2 if pair else 1

def pair_slots(slots, ov):
    if not ov or not (ov.meter_pair_starts or ov.meter_pair_singletons):
        return slots
    if len(slots) != ov.meter_pair_source_count:
        raise ValueError("Source grid changed since meter pairing. Undo pairing or restore its original source grid.")
    out = []
    for group in groups(len(slots), ov.meter_pair_starts):
        a = slots[group[0]]
        if len(group) == 1:
            if group[0] in ov.meter_pair_singletons:
                if (a.numerator,a.denominator)!=(3,4):
                    raise ValueError("A reinterpreted source bar is no longer 3/4.")
                out.append(replace(a, measure_idx=len(out), numerator=3, denominator=8,
                                   bpm=90/(a.end_sec-a.start_sec)))
            else:
                out.append(replace(a, measure_idx=len(out)))
            continue
        b = slots[group[1]]
        if (a.numerator,a.denominator,b.numerator,b.denominator)!=(3,4,3,4) or abs(a.end_sec-b.start_sec)>EPS:
            raise ValueError("A paired source span is no longer two contiguous 3/4 bars.")
        bpm=180/(b.end_sec-a.start_sec)
        grid=lcm(2*a.grid_size,2*b.grid_size)
        if grid>960: grid=24
        out.append(replace(a,measure_idx=len(out),end_sec=b.end_sec,bpm=bpm,numerator=6,denominator=8,
                           grid_size=grid,midi_triplet_evidence=a.midi_triplet_evidence or b.midi_triplet_evidence,
                           musicxml_dense_grid=False))
    return out

def paired_analysis(analysis, ov, base_slots=None):
    """Remap bar-indexed hints for arranger consumers; never write source analysis."""
    if not ov or not (ov.meter_pair_starts or ov.meter_pair_singletons):
        return analysis
    mapping={}
    gs=list(groups(ov.meter_pair_source_count,ov.meter_pair_starts))
    for i,g in enumerate(gs):
        for old in g: mapping[old]=i
    hints=analysis.gp_hints
    if hints:
        changes={}
        for key in ("accent_bars","tremolo_bars","palm_mute_bars"):
            changes[key]=sorted({mapping[x] for x in getattr(hints,key) if x in mapping})
        changes["bar_meters"]={i:((6,8) if len(g)==2 else (3,8) if g[0] in ov.meter_pair_singletons else hints.bar_meters[g[0]])
            for i,g in enumerate(gs) if len(g)==2 or g[0] in ov.meter_pair_singletons or g[0] in hints.bar_meters}
        changes["sections"]=[m.model_copy(update={"bar_idx":mapping[m.bar_idx]})
            for m in hints.sections if m.bar_idx in mapping]
        hints=hints.model_copy(update=changes)
    spans=analysis.midi_measure_spans
    if spans is not None:
        if len(spans)!=ov.meter_pair_source_count:
            spans=None
        else:
            spans=tuple(
                spans[g[0]].model_copy(update={"end_sec":spans[g[1]].end_sec,"numerator":6,"denominator":8,"musicxml_dense_grid":False})
                if len(g)==2 else
                spans[g[0]].model_copy(update={"numerator":3,"denominator":8})
                if g[0] in ov.meter_pair_singletons else spans[g[0]]
                for g in gs)
    changes={"gp_hints":hints,"midi_measure_spans":spans}
    if base_slots:
        from taikolab.schemas import BeatEvent, TempoRegion
        starts={round(slot.start_sec,5) for slot in base_slots}
        beats=[b.model_copy(update={"is_downbeat":round(b.time_sec,5) in starts})
               for b in analysis.beats]
        seen={round(b.time_sec,5) for b in beats}
        beats.extend(BeatEvent(time_sec=slot.start_sec,is_downbeat=True)
                     for slot in base_slots if round(slot.start_sec,5) not in seen)
        changes["beats"]=sorted(beats,key=lambda b:b.time_sec)
        changes["tempo_regions"]=[TempoRegion(start_sec=slot.start_sec,end_sec=slot.end_sec,bpm=slot.bpm,
            numerator=slot.numerator,denominator=slot.denominator) for slot in base_slots]
    return analysis.model_copy(update=changes)

def join_notes(a,b):
    start,end=a.start_sec,b.end_sec
    duration=end-start
    events=[(m.start_sec+(m.end_sec-m.start_sec)*i/len(m.notes),int(n))
            for m in (a,b) for i,n in enumerate(m.notes) if n]
    natural=lcm(2*len(a.notes),2*len(b.notes))
    for size in dict.fromkeys([natural,48,96,120,192,240,384,480,720,960]):
        if size>960: continue
        notes=[0]*size
        worst=0.
        for time,code in events:
            j=round((time-start)*size/duration)
            if not 0<=j<size or notes[j]: break
            error=abs(start+j*duration/size-time)
            if error>MAX_ERROR_SEC+1e-9:break
            worst=max(worst,error);notes[j]=code
        else:
            return notes,worst
    return None

def preview_pairing(analysis, ov, chart, scope=None, repair_legacy_scroll=False):
    """Return a complete candidate; no file writes or arrangement generation."""
    from taikolab.arranger.quantizer import build_base_and_warped_slots
    existing = bool(ov.meter_pair_starts or ov.meter_pair_singletons)
    legacy = bool(ov.meter_pair_starts and not ov.meter_pair_scroll_fixed)
    if repair_legacy_scroll and (not legacy or scope is not None):
        raise ValueError("Legacy scroll correction requires an old paired workspace and Whole song scope.")
    if ov.trim_end_sec is not None:
        raise ValueError("Meter pairing currently requires an untrimmed workspace. Keep your existing cutoff until the next sprint.")
    if not chart.courses or not chart.courses[0].measures:
        raise ValueError("No chart measures.")
    prior_base,prior_warp=build_base_and_warped_slots(analysis,ov)
    first=chart.courses[0].measures
    count=len(first)
    if len(prior_base)!=count or len(prior_warp)!=count:
        raise ValueError("Source and accepted chart bar counts differ; no bars changed.")
    for c in chart.courses:
        if len(c.measures)!=count:
            raise ValueError("Difficulties do not share one bar grid.")
        for i,(m,ref) in enumerate(zip(c.measures,first)):
            if m.measure_idx!=i or (m.numerator,m.denominator)!=(ref.numerator,ref.denominator) or abs(m.start_sec-ref.start_sec)>1e-6 or abs(m.end_sec-ref.end_sec)>1e-6:
                raise ValueError("Difficulties do not share exact measure geometry.")
            if i and abs(c.measures[i-1].end_sec-m.start_sec)>1e-6:
                raise ValueError("Chart bars are not contiguous.")
    for i,(m,slot) in enumerate(zip(first,prior_warp)):
        if (m.numerator,m.denominator)!=(slot.numerator,slot.denominator) or abs(m.start_sec-slot.start_sec)>EPS or abs(m.end_sec-slot.end_sec)>EPS:
            raise ValueError(f"Bar {i+1} has unresolved source/grid differences. No changes.")
    if scope is not None and (len(scope)!=2 or scope[1]<=scope[0]):
        raise ValueError("Select a valid section.")
    protected=set()
    for key in ov.note_edits:
        try: protected.add(int(key.split(":")[1]))
        except (IndexError,ValueError):raise ValueError("Unrecognized manual edit ledger. No changes.")
    markers=analysis.gp_hints.sections if analysis.gp_hints else []
    gp_boundary={m.bar_idx for m in markers}
    source_bounds=[m.time_sec for m in markers if m.time_sec is not None]
    chart_bounds=[t for sec in ov.sections for t in (sec.start_sec,sec.end_sec)]
    # Existing conversions retain their accepted mapping, even after manual grid edits.
    current_groups=list(groups(ov.meter_pair_source_count,ov.meter_pair_starts)) if existing else [(i,) for i in range(count)]
    if len(current_groups)!=count:
        raise ValueError("Existing source mapping does not match the chart.")
    starts=list(ov.meter_pair_starts); merged={}; skipped=Counter(); reasons={}; worst=0.;i=0
    # Only join unconverted charts. Existing leftovers can be repaired in place
    # without remapping the current edit ledger or discarding corrected barlines.
    while not existing and i+1<count:
        a,b=first[i:i+2]
        if (a.numerator,a.denominator,b.numerator,b.denominator)!=(3,4,3,4):
            i+=1;continue
        if scope and (a.start_sec<scope[0]-1e-6 or b.end_sec>scope[1]+1e-6):
            i+=1;continue
        sa,sb=prior_base[i:i+2]
        dur=b.end_sec-a.start_sec
        reason=None
        if i in protected or i+1 in protected: reason="manual_edits"
        elif i+1 in gp_boundary or any(a.start_sec+EPS<t<b.end_sec-EPS for t in chart_bounds) or any(sa.start_sec+EPS<t<sb.end_sec-EPS for t in source_bounds):
            reason="section_boundary"
        elif not 25<180/dur<480 or not 25<180/(sb.end_sec-sa.start_sec)<480: reason="bpm"
        elif abs((a.end_sec-a.start_sec) - dur*(sa.end_sec-sa.start_sec)/(sb.end_sec-sa.start_sec))>0.004:
            reason="source_warp"
        else:
            candidate={}
            for c in chart.courses:
                x,y=c.measures[i:i+2]
                if (x.free_timing or y.free_timing or x.gogo!=y.gogo or x.barline_off!=y.barline_off):
                    reason="chart_effects";break
                # Preserve approximate visual velocity. Do not absorb genuine scroll jumps.
                # Generated chart scroll is a multiplier of the target highway
                # speed, not BPM. Keep authored scroll changes as separate bars.
                if abs(x.scroll-y.scroll)>max(.003,.002*max(x.scroll,y.scroll)):
                    reason="scroll_change";break
                scroll=(x.scroll*(x.end_sec-x.start_sec)+y.scroll*(y.end_sec-y.start_sec))/dur
                if not 0<scroll<=10:
                    reason="scroll_limit";break
                result=join_notes(x,y)
                if result is None:
                    reason="note_spacing";break
                notes,error=result
                candidate[c.difficulty]=(x.model_copy(update={"end_sec":y.end_sec,"numerator":6,"denominator":8,
                    "bpm":180/dur,"scroll":scroll,"notes":notes}),error)
            if not reason:
                starts.append(i);merged[i]=candidate
                worst=max(worst,max(e for _,e in candidate.values()));i+=2;continue
        skipped[reason]+=1
        reasons.setdefault(i,reason);reasons.setdefault(i+1,reason)
        i+=1
    joined={i for start in merged for i in (start,start+1)}
    singletons=set(ov.meter_pair_singletons)
    singles=[]; retained=[]; repaired=[]
    for i,m in enumerate(first):
        if (m.numerator,m.denominator)!=(3,4) or i in joined:
            continue
        if scope and (m.start_sec<scope[0]-1e-6 or m.end_sec>scope[1]+1e-6):
            continue
        # One bar at half quarter-BPM is a 3/8, not a new 6/8 bar.
        # Keep all edit identities, section boundaries, effects and note slots.
        if any(c.measures[i].free_timing for c in chart.courses):
            retained.append({"bar":i+1,"reason":"free_timing"});continue
        if not 25<90/(m.end_sec-m.start_sec)<480 or not 25<90/(prior_base[i].end_sec-prior_base[i].start_sec)<480:
            retained.append({"bar":i+1,"reason":"bpm_limit"});continue
        if len(current_groups[i])!=1:
            retained.append({"bar":i+1,"reason":"source_mapping"});continue
        singletons.add(current_groups[i][0]);singles.append(i)
    if repair_legacy_scroll:
        repaired=[i for i,g in enumerate(current_groups) if len(g)==2]
        if any(not .1 <= c.measures[i].scroll <= 10 for c in chart.courses for i in repaired):
            raise ValueError("Legacy scroll correction would exceed supported scroll limits.")
    if not merged and not singles and not repaired:
        raise ValueError("No eligible 3/4 bars or requested legacy scroll correction. Retained: "+str(retained))
    # On an existing paired chart all current bar indices remain stable.
    current_output=list(groups(count,starts)) if not existing else [(i,) for i in range(count)]
    mapping={old:j for j,g in enumerate(current_output) for old in g}
    out=chart.model_copy(deep=True)
    for c in out.courses:
        old=c.measures
        updated=[]
        for j,g in enumerate(current_output):
            i=g[0]; m=old[i]
            if len(g)==2:
                m=merged[i][c.difficulty][0]
            elif i in singles:
                m=m.model_copy(update={"numerator":3,"denominator":8,"bpm":90/(m.end_sec-m.start_sec)})
            elif i in repaired:
                m=m.model_copy(update={"scroll":m.scroll/2})
            updated.append(m.model_copy(update={"measure_idx":j}))
        c.measures=updated
        c.build_report=None
    out.base_bpm=median(m.bpm for m in out.courses[0].measures)
    result=ov.model_copy(deep=True)
    result.meter_pair_starts=starts
    result.meter_pair_singletons=sorted(singletons)
    result.meter_pair_scroll_fixed=not legacy or repair_legacy_scroll
    result.meter_pair_source_count=ov.meter_pair_source_count if existing else count
    result.barline_times=[m.start_sec for m in out.courses[0].measures]+[out.courses[0].measures[-1].end_sec]
    result.note_edits={f"{parts[0]}:{mapping[int(parts[1])]}:{parts[2]}":v
                       for k,v in ov.note_edits.items() for parts in [k.split(":")] if len(parts)==3 and int(parts[1]) in mapping}
    if len(result.note_edits)!=len(ov.note_edits):
        raise ValueError("Manual note index cannot be mapped. No changes.")
    # Verify the same mapping is reproducible for later grid-locked rebuilds.
    _,slots=build_base_and_warped_slots(analysis,result)
    if len(slots)!=len(current_output) or any(
        (s.numerator,s.denominator)!=(m.numerator,m.denominator) or abs(s.start_sec-m.start_sec)>1e-6 or abs(s.end_sec-m.end_sec)>1e-6
        for s,m in zip(slots,out.courses[0].measures)):
        raise ValueError("Paired grid could not be reproduced. No changes.")
    return out,result,{"pairs":len(merged),"singletons":len(singles),
        "singleton_bars":[{"bar":i+1,"reason":reasons.get(i,"unpaired")} for i in singles],
        "retained_bars":retained,"legacy_scroll_bars":len(repaired),
        "old_bars":count,"new_bars":len(current_output),"max_note_shift_ms":round(worst*1000,3),"skipped":dict(skipped)}
