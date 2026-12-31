"""Read-only musical recovery and player pacing diagnostics.

All times are accepted chart coordinates. A roll is not counted as silence.
This analyzer never changes chart geometry, notes, source policies or audio.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from math import isfinite
from statistics import median

HITS = {1, 2, 3, 4}
ROLL_START = {5, 6, 7, 9}
GAP_PULSES = {"easy": 3.0, "normal": 2.0, "hard": 1.5, "oni": 1.0, "ura": 1.0}


def _valid_time(value):
    try:
        value = float(value)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None


def _pulse(m):
    # Dotted pulse in compound meters; denominator pulse otherwise.
    group = 3 if m.denominator == 8 and m.numerator >= 6 and m.numerator % 3 == 0 else 1
    return (m.end_sec - m.start_sec) * group / max(1, m.numerator)


def _range(times, lo, hi):
    return slice(bisect_left(times, lo), bisect_left(times, hi))


def _ordered(events):
    rows = [(t, e) for e in events if (t := _valid_time(e.time_sec)) is not None]
    return sorted(rows, key=lambda x: x[0])


def _chart_events(measures):
    hits, spans = [], []
    opened = None
    malformed = 0
    for m in measures:
        duration = m.end_sec-m.start_sec
        for j, code in enumerate(m.notes):
            if not code:
                continue
            t = m.start_sec + duration*j/len(m.notes)
            if code in HITS:
                hits.append((t, code))
            elif code in ROLL_START:
                if opened is not None:
                    malformed += 1
                opened = (t, code)
            elif code == 8:
                if opened is not None and t > opened[0]:
                    spans.append((opened[0], t, opened[1]))
                else:
                    malformed += 1
                opened = None
    if opened is not None:
        malformed += 1
        # Unknown end must never be reported as a valid silence gap.
        spans.append((opened[0], measures[-1].end_sec, opened[1]))
    return hits, spans, malformed


def _pacing(measures, hits, rolls, difficulty):
    starts = [m.start_sec for m in measures]
    start,end = starts[0], measures[-1].end_sec
    # Merge roll spans and instantaneous ordinary hits into activity intervals.
    activities = sorted([(t,t,False) for t,_ in hits]+[(a,b,True) for a,b,_ in rolls])
    merged = []
    for a,b,roll in activities:
        if merged and a<=merged[-1][1]+1e-7:
            la,lb,lr=merged[-1]
            merged[-1]=(la,max(lb,b),roll if b>lb else lr or (roll and b==lb))
        else:
            merged.append((a,b,roll))
    duration=max(.001,end-start)
    gaps=[]
    chain_start=merged[0][0] if merged else start
    longest=0.0
    for (_,a,was_roll),(b,_,_) in zip(merged,merged[1:]):
        i=max(0,min(len(measures)-1,bisect_right(starts,a)-1))
        threshold=max(.20,_pulse(measures[i])*GAP_PULSES.get(difficulty,1.0))
        if b-a+1e-7>=threshold:
            gaps.append((a,b,was_roll))
            longest=max(longest,a-chain_start)
            chain_start=b
    if merged:
        longest=max(longest,merged[-1][1]-chain_start)
    recovered=sum(b-a for a,b,_ in gaps)
    return {
        "duration_sec":round(duration,3),
        "ordinary_hits":len(hits),
        "ordinary_nps":round(len(hits)/duration,3),
        "roll_spans":len(rolls),
        "roll_seconds":round(sum(b-a for a,b,_ in rolls),3),
        "interior_recovery_gaps":len(gaps),
        "recovery_gaps_per_minute":round(len(gaps)*60/duration,2),
        "interior_recovery_seconds":round(recovered,3),
        "interior_recovery_pct":round(100*recovered/duration,2),
        "longest_continuous_passage_sec":round(longest,3),
        "rolls_followed_by_recovery":sum(was_roll for _,_,was_roll in gaps),
        "leading_idle_sec":round(max(0,merged[0][0]-start),3) if merged else round(duration,3),
        "trailing_idle_sec":round(max(0,end-merged[-1][1]),3) if merged else round(duration,3),
    }


def _sections(measures, plans, analysis, warped):
    # Explicit section divisions are established by the existing planner.
    boundaries={}
    prior=None
    have_prior=False
    for i,p in enumerate(plans):
        current=getattr(p,"source_section",None)
        if have_prior and current is not prior:
            boundaries[i]={"kind":"section_override","label":getattr(current,"label","") or ""}
        prior=current
        have_prior=True
    unresolved=0
    # GP markers are hints only: match their accepted aligned timestamps, not
    # the written measure numbers, and decline GP when the grid has been warped.
    starts=[m.start_sec for m in measures]
    hints=getattr(getattr(analysis,"gp_hints",None),"sections",()) or ()
    for marker in hints:
        t=_valid_time(getattr(marker,"time_sec",None))
        if warped or t is None:
            unresolved+=1
            continue
        i=bisect_left(starts,t)
        options=[j for j in (i-1,i) if 0<=j<len(starts)]
        if not options:
            unresolved+=1
            continue
        j=min(options,key=lambda k:abs(starts[k]-t))
        if abs(starts[j]-t)>.10:
            unresolved+=1
            continue
        boundaries.setdefault(j,{"kind":"gp_section_hint","label":str(getattr(marker,"label","") or "")})
    return boundaries,unresolved


def analyze_recovery(measures, plans, analysis, overrides, difficulty, protected=(),
                     *, warped=False, strict_at=None):
    """Suggest possible recovery tails; no proposal is applied."""
    if not measures or len(measures)!=len(plans):
        return {"status":"no_compatible_measures","candidates":[]}
    hits,rolls,malformed=_chart_events(measures)
    actual=_pacing(measures,hits,rolls,difficulty)
    if malformed:
        return {"status":"malformed_roll_markers","pacing":actual,"candidates":[],
                "malformed_roll_markers":malformed}
    hit_times=[t for t,_ in hits]
    drums=_ordered(getattr(analysis,"drum_hits",()))
    drum_times=[t for t,_ in drums]
    vocals=_ordered(getattr(analysis,"vocal_events",()))
    vocal_times=[t for t,_ in vocals]
    # Only use positive sustained durations. In warped geometry, the current
    # importer maps onsets without remapping note ends, so decline duration cues.
    releases=sorted((t+float(v.duration_sec),t) for t,v in vocals
                    if _valid_time(getattr(v,"duration_sec",None)) is not None
                    and .35<=float(v.duration_sec)<=12)
    release_times=[t for t,_ in releases]
    energy=_ordered(getattr(analysis,"energy_curve",()))
    energy_times=[t for t,_ in energy]
    energy_levels=[max(0,float(e.drums_rms))+max(0,float(e.guitar_rms))+max(0,float(e.vocals_rms))
                   for _,e in energy]
    # Compare to nearby musical context, not a global absolute RMS threshold.
    section_boundaries,gp_unresolved=_sections(measures,plans,analysis,warped)
    manual=set()
    for key in getattr(overrides,"note_edits",{}) or {}:
        parts=key.split(":",2)
        if len(parts)==3 and parts[0]==difficulty:
            try:manual.add(int(parts[1]))
            except ValueError:pass
    manual_boundaries={float(t) for s in getattr(overrides,"sections",()) or ()
                       for t in (s.start_sec,s.end_sec)}
    protected=set(protected)|manual
    candidates=[]
    reasons_total=Counter()
    phase=0
    for i,(m,p) in enumerate(zip(measures,plans)):
        # Reset cadence at actual section / meter changes, never rely on global
        # measure numbering for 4/8-bar opportunities.
        if i in section_boundaries or (i and
                (m.numerator,m.denominator)!=(measures[i-1].numerator,measures[i-1].denominator)):
            phase=0
        phase+=1
        if i>=len(measures)-1:continue  # no automatic song ending/cutoff proposals
        duration=m.end_sec-m.start_sec
        pulse=_pulse(m)
        if duration<=0 or pulse<=0:
            continue
        end=m.end_sec
        start=max(m.start_sec,end-max(.20,GAP_PULSES.get(difficulty,1.0)*pulse))
        before=max(measures[0].start_sec,m.start_sec-duration)
        tail_hits=hits[_range(hit_times,start,end)]
        nearby=hits[_range(hit_times,before,start)]
        # Don't propose artificial drops in already empty passages.
        if len(nearby)<2 and not tail_hits:
            continue
        reasons=[]
        score=0
        next_boundary=section_boundaries.get(i+1)
        if next_boundary:
            score+=3;reasons.append(next_boundary["kind"])
        if phase%8==0:
            score+=2;reasons.append("eight_bar_cadence")
        elif phase%4==0:
            score+=1;reasons.append("four_bar_cadence")
        # A release near the tail plus a gap before the next vocal onset is
        # stronger than a long duration by itself.
        rel=releases[_range(release_times,start-pulse*.5,end+pulse*.25)]
        vocal_release=None
        for release,onset in reversed(rel):
            if release-onset<max(.35,pulse) or onset>=end:
                continue
            next_i=bisect_left(vocal_times,release-0.03)
            # Any intervening onset after the note began weakens a sustained
            # monophonic phrase interpretation (e.g. polyphonic score track).
            if bisect_right(vocal_times,onset+.03)<bisect_left(vocal_times,release-.03):
                continue
            next_t=vocal_times[next_i] if next_i<len(vocal_times) else float("inf")
            if next_t-release>=max(.12,pulse*.5):
                vocal_release=(onset,release)
                break
        if vocal_release:
            score+=3;reasons.append("sustained_vocal_release")
        # A gap in vocal onsets is weaker than evidence of a real release.
        left,right=bisect_left(vocal_times,start),bisect_left(vocal_times,end)
        if left==right and left>0 and start-vocal_times[left-1]<duration and left<len(vocal_times):
            score+=1;reasons.append("vocal_onset_gap")
        left_levels=energy_levels[_range(energy_times,before,start)]
        tail_levels=energy_levels[_range(energy_times,start,end)]
        if len(left_levels)>=3 and len(tail_levels)>=2:
            baseline=median(left_levels)
            if baseline>1e-8 and median(tail_levels)<=baseline*.70:
                score+=2;reasons.append("local_energy_drop")
        tail_drums=drums[_range(drum_times,start,end)]
        earlier_drums=drums[_range(drum_times,before,start)]
        core=lambda rows:sum(e.drum_class in ("kick","snare","tom") for _,e in rows)
        before_rate=core(earlier_drums)/max(.001,start-before)
        tail_rate=core(tail_drums)/max(.001,end-start)
        if before_rate>=1.5 and tail_rate<before_rate*.6:
            score+=2;reasons.append("percussion_thins")
        if score<2:
            continue
        blockers=[]
        if i in protected: blockers.append("protected_or_manual")
        if getattr(m,"free_timing",False) or getattr(p,"free_timing",False):
            blockers.append("free_timing")
        if any(start<t<end for t in manual_boundaries):
            blockers.append("section_boundary_inside_window")
        if getattr(p,"is_blast_zone",False) or getattr(p,"gp_tremolo",False):
            blockers.append("blast_or_tremolo")
        if any(a<end and b>start for a,b,_ in rolls):
            blockers.append("existing_roll_overlap")
        if any(code in (3,4) for _,code in tail_hits) or any(
                e.drum_class in ("crash","tom") and e.velocity>=.70 for _,e in tail_drums):
            blockers.append("accent_or_fill")
        if strict_at and any(strict_at(t,p,overrides) for t in (start,(start+end)/2,end-.00001)):
            blockers.append("strict_source")
        # Already sparse / silent window should not be targeted for deletion.
        if not tail_hits and not any(a<end and b>start for a,b,_ in rolls):
            status="existing_rest"
        elif blockers:status="protected"
        elif score>=4:status="strong_candidate"
        else:status="review_candidate"
        reasons_total.update(reasons)
        candidates.append({
            "bar":i+1,"start_sec":round(start,3),"end_sec":round(end,3),
            "meter":f"{m.numerator}/{m.denominator}","pulse_sec":round(pulse,3),
            "score":score,"status":status,"reasons":reasons,"blockers":blockers,
            "ordinary_hits_in_window":len(tail_hits),
            "core_source_hits":core(tail_drums),
            "section_next":next_boundary["label"] if next_boundary else "",
            "vocal_release_sec":round(vocal_release[1],3) if vocal_release else None,
        })
    counts=Counter(c["status"] for c in candidates)
    return {"status":"read_only","pacing":actual,"candidate_counts":dict(counts),
            "reason_counts":dict(reasons_total),"gp_markers_unresolved":gp_unresolved,
            "vocal_duration_evidence":bool(releases),
            "candidates":candidates}
