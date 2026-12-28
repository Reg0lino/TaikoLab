"""Opt-in, conservative phrase-tail pacing. Never changes measure geometry."""
from bisect import bisect_left, bisect_right
from collections import Counter
from math import isfinite
from .phrase_recovery import _chart_events, _pulse, _pacing
from .roll_spacing import required_gap
from .recovery_cadence import choose_cadence, rest_duration
from .roll_evidence import RollEvidence

HITS = {1, 2, 3, 4}
VOCAL_MODES = {"vocals", "vocals_guitar", "drums_vocals", "all_balanced", "hybrid"}

def duration_summary(events):
    ds = sorted(float(v.duration_sec) for v in events if isfinite(float(v.duration_sec)) and v.duration_sec > 0)
    return {"events": len(events), "positive_duration": len(ds),
            "at_least_350ms": sum(d >= .35 for d in ds),
            "at_least_750ms": sum(d >= .75 for d in ds),
            "at_least_1s": sum(d >= 1 for d in ds),
            "median_ms": round(ds[len(ds)//2]*1000) if ds else 0,
            "longest_ms": round(ds[-1]*1000) if ds else 0}

def apply_recovery(measures, plans, analysis, overrides, difficulty, protected, *,
                   strict_at, allowed_at, section_at, min_roll=.35, tail_protected=None):
    report = {"status": "disabled", "vocal_durations": duration_summary(analysis.vocal_events),
              "phrase_tails": 0, "phrase_rolls": 0, "vocal_rolls": 0, "quiet_rolls": 0, "removed_hits": 0,
              "bars": [], "examples": [], "rejections": {}}
    if not measures or len(measures) != len(plans):
        return report
    cfg = getattr(overrides, "breathing_room_by_course", {}) or {}
    base = float(cfg.get(difficulty, 0))
    strengths = []
    sections = []
    cadences = []
    base_cadence=(getattr(overrides,"recovery_cadence_by_course",{}) or {}).get(difficulty,"adaptive")
    for m in measures:
        sec = section_at((m.start_sec+m.end_sec)/2, overrides)
        sections.append(sec)
        rule = sec.difficulty_rules.get(difficulty) if sec else None
        value = getattr(rule, "breathing_room", None)
        if value is None:
            value = getattr(sec, "breathing_room", None)
        strengths.append(max(0., min(1., base if value is None else value)))
        cadences.append(getattr(rule,"recovery_cadence",None) or getattr(sec,"recovery_cadence",None) or base_cadence)
    report["strength_range_pct"] = [round(100*min(strengths)), round(100*max(strengths))]
    report["cadence_modes"]=dict(Counter(cadences))
    if not any(strengths):
        return report
    report["status"] = "active"
    protected = set(protected)
    tail_protected = set(protected if tail_protected is None else tail_protected)
    for key in getattr(overrides, "note_edits", {}) or {}:
        parts = key.split(":")
        if len(parts)==3 and parts[0]==difficulty:
            try:
                protected.add(int(parts[1]));tail_protected.add(int(parts[1]))
            except ValueError: pass
    before_hits, before_rolls, malformed = _chart_events(measures)
    if malformed:
        report["status"] = "invalid_existing_rolls"
        return report
    report["before"] = _pacing(measures, before_hits, before_rolls, difficulty)
    baseline_recovery=report["before"]["interior_recovery_seconds"]
    rolls = [(a,b) for a,b,_ in before_rolls]
    rejects = Counter()
    changed = set()
    source_evidence=RollEvidence(measures,analysis)
    rank_counts=Counter()
    vocals = sorted(analysis.vocal_events, key=lambda v:v.time_sec)
    times = [v.time_sec for v in vocals]
    drums = sorted(analysis.drum_hits, key=lambda d:d.time_sec)
    dt = [d.time_sec for d in drums]
    starts = [m.start_sec for m in measures]
    section_edges = sorted({float(t) for s in getattr(overrides,"sections",[]) or [] for t in (s.start_sec,s.end_sec)})
    def idx(t): return max(0,min(len(measures)-1,bisect_right(starts,t)-1))
    def t_at(i,j):
        m=measures[i]
        return m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes)
    def nearest(t):
        i=idx(t); m=measures[i]
        j=round((t-m.start_sec)*len(m.notes)/(m.end_sec-m.start_sec))
        if j>=len(m.notes) and i+1<len(measures): return i+1,0
        return i,max(0,min(len(m.notes)-1,j))
    def safe_bar(i):
        m,p=measures[i],plans[i]
        return strengths[i]>0 and i not in protected and not (m.free_timing or getattr(p,"free_timing",False)
            or getattr(p,"is_blast_zone",False) or getattr(p,"gp_tremolo",False))
    def safe_tail_bar(i):
        m,p=measures[i],plans[i]
        return strengths[i]>0 and i not in tail_protected and not (m.free_timing or getattr(p,"free_timing",False)
            or getattr(p,"gp_tremolo",False))
    def blocked(a,b):
        return any(x<=b+1e-7 and y>=a-1e-7 for x,y in rolls)
    def accent(a,b):
        return any(d.drum_class in ("crash","tom") and d.velocity>=.7 for d in drums[bisect_left(dt,a-.025):bisect_right(dt,b+.025)])
    def vocal_led(i):
        p=plans[i]
        mode=getattr(p,"follow_mode","")
        return mode in VOCAL_MODES and (mode in ("vocals","vocals_guitar") or getattr(p,"phrasing_lead","")=="vocals")
    def roll_strength(i):
        p=plans[i]
        value=getattr(p,"fill_roll_density",None)
        if value is None:
            value=(getattr(overrides,"fill_roll_density_by_course",{}) or {}).get(difficulty,0)
        return max(0.,min(1.,float(value or 0)))
    def vocal_eligible(i):
        p=plans[i]
        mode=getattr(p,"follow_mode","")
        # Drum-led hybrids can use a sustained vocal accent; pure drums never do.
        return mode in VOCAL_MODES
    def next_activity(t):
        for k in range(idx(t),len(measures)):
            for l,code in enumerate(measures[k].notes):
                when=t_at(k,l)
                if when>=t-1e-7 and code in HITS|{5,6,7,9}:
                    return when
        return float("inf")
    def example(kind,i,a,b,n):
        changed.add(i)
        if len(report["examples"])<16:
            report["examples"].append({"kind":kind,"bar":i+1,"start":round(a,3),"end":round(b,3),"removed":n})
    def _make_roll(i,j,end,kind):
        a=t_at(i,j)
        ei,ej=nearest(end)
        # A roll may end on the next barline only if that slot was free.
        # Never move the next ordinary hit to make room.
        b=t_at(ei,ej)
        if b-a<min_roll or b> end+.04:
            rejects["roll_duration_or_resolution"]+=1; return False
        if not all(safe_bar(k) and sections[k] is sections[i] for k in range(i,ei+1)):
            rejects["roll_protected_or_section"]+=1; return False
        if any(a+1e-6<t<b+1e-6 for t in section_edges) or blocked(a,b):
            rejects["roll_overlap_or_boundary"]+=1; return False
        if any(strict_at(t_at(k,l),plans[k],overrides) or
               (kind=="vocal_rolls" and not allowed_at("vocals",t_at(k,l),plans[k],overrides))
               for k,l in ((i,j),(ei,ej))):
            rejects["roll_source_policy"]+=1; return False
        following=next_activity(b)
        clearance=required_gap(measures[ei],difficulty)
        if following-b+1e-7<clearance:
            rejects["post_roll_clearance"]+=1; return False
        if measures[ei].notes[ej] != 0 or accent(a+.06,b):
            rejects["roll_accent_or_end_collision"]+=1; return False
        interior=[]
        for k in range(i,ei+1):
            for l,code in enumerate(measures[k].notes):
                if (i,j)<(k,l)<(ei,ej) and code:
                    if code not in (1,2) or l==0:
                        rejects["roll_special_note"]+=1; return False
                    if strict_at(t_at(k,l),plans[k],overrides):
                        rejects["roll_source_policy"]+=1; return False
                    interior.append((k,l))
        if measures[i].notes[j] not in (1,2):
            rejects["roll_missing_ordinary_onset"]+=1; return False
        for k,l in interior:
            measures[k].notes[l]=0; changed.add(k)
        measures[i].notes[j]=5; measures[ei].notes[ej]=8
        changed.add(ei); rolls.append((a,b)); report[kind]+=1
        report["removed_hits"]+=len(interior)
        example(kind,i,a,b,len(interior))
        return True
    def make_roll(i,j,end,kind):
        # A coarse ordinary grid often has a hit exactly at vocal release.
        # Refine the endpoint bar without moving any existing notes; then end
        # just before that hit. Roll markers need not share the ordinary grid.
        original = {}
        a=t_at(i,j)
        following=next_activity(end)
        clearance=required_gap(measures[idx(end)],difficulty)
        if following-end<clearance:
            cap=following-clearance
            if end-cap>min(.35,(end-a)*.35) or cap-a<min_roll:
                rejects["post_roll_clearance"]+=1;return False
            end=cap
        ei,ej=nearest(end)
        if measures[ei].notes[ej] or abs(t_at(ei,ej)-end)>.04:
            target=ei-1 if ej==0 and ei>i and measures[ei].notes[ej] else ei
            if safe_bar(target) and len(measures[target].notes)*4<=4096:
                old=measures[target].notes
                original[target]=old
                expanded=[0]*(len(old)*4)
                for pos,code in enumerate(old): expanded[pos*4]=code
                measures[target].notes=expanded
                if i==target: j*=4
                ei,ej=nearest(end)
                if measures[ei].notes[ej]:
                    earlier=(ei,ej-1) if ej else (ei-1,len(measures[ei-1].notes)-1) if ei>0 else None
                    if earlier and not measures[earlier[0]].notes[earlier[1]]:
                        early=t_at(*earlier)
                        if abs(end-early)<=.15: end=early
        ok=_make_roll(i,j,end,kind)
        if not ok:
            for k,old in original.items():measures[k].notes=old
        return ok
    def phrase_roll(i, rest_start, rank):
        # Only use a real local fill or isolated sustained vocal onset.
        # Regular kick/snare grooves never become phrase-ending rolls.
        m=measures[i];p=plans[i];strength=strengths[i]
        rs=roll_strength(i)
        if difficulty not in ("easy","normal","hard") or rank=="4" or strength<.5 or rs<=0 or not safe_bar(i):
            return
        if rs<.5 and rank not in ("16","section"):return
        pulse=_pulse(m)
        # Prefer a roll preceding the reserved rest, not a roll which fills it.
        pure_rest=m.end_sec-rest_start
        # A roll is relaxed play, not silence. Reserve at least half the
        # target rest (and the course clearance) after the roll itself.
        rest_floor=max(required_gap(m,difficulty),pure_rest*.50)
        cap=m.end_sec-rest_floor
        earliest=max(m.start_sec+.10*max(.05,m.end_sec-m.start_sec),cap-max(1.1,3*pulse))
        for j,code in enumerate(m.notes):
            a=t_at(i,j)
            if code not in (1,2) or not earliest<=a<=cap-min_roll:continue
            if strict_at(a,p,overrides):continue
            drum_ok=False;vocal_ok=False;drum_end=cap
            if allowed_at("drums",a,p,overrides):
                drum_ok,_=source_evidence.window(i,a,cap)
                if drum_ok:
                    # An onset must actually belong to the qualified strand.
                    strand=[h for h in source_evidence.events[i] if a-.035<=h.time_sec<=cap+.035 and h.drum_class in ("snare","tom")]
                    drum_ok=any(abs(h.time_sec-a)<=min(.09,max(.035,pulse*.20)) for h in strand)
                    if strand:drum_end=min(cap,strand[-1].time_sec+min(.08,pulse*.2))
            if vocal_eligible(i) and allowed_at("vocals",a,p,overrides) and source_evidence.kinds[i] not in ("repeating_groove","mixed_blast"):
                vocal_ok=any(abs(v.time_sec-a)<=.07 and v.time_sec+v.duration_sec>=cap-.05 for v in vocals[bisect_left(times,a-.07):bisect_right(times,a+.07)])
                # Do not replace an active drum groove with a vocal roll.
                if any(h.drum_class in ("kick","snare") and a+.07<h.time_sec<cap-.03 for h in source_evidence.events[i]):vocal_ok=False
            if not (drum_ok or vocal_ok):continue
            end=drum_end if drum_ok else cap
            if end-a<min_roll or blocked(a,end) or accent(a+.06,end):continue
            src="drums" if drum_ok else "vocals"
            if any(not allowed_at(src,t_at(i,k),p,overrides) for k in range(j,len(m.notes)) if a<=t_at(i,k)<=end):continue
            if not allowed_at(src,end,p,overrides):continue
            if make_roll(i,j,end,"phrase_rolls"):
                report["phrase_roll_sources"]=report.get("phrase_roll_sources",{})
                report["phrase_roll_sources"][src]=report["phrase_roll_sources"].get(src,0)+1
                return
        rejects["phrase_roll_no_safe_evidence"]+=1
    # Sprint 14E4: hierarchical cadence. Always leave the start of a
    # measure intact. 4-bar tails are only enabled toward the top of the slider.
    phase=0
    for i,(m,p) in enumerate(zip(measures,plans)):
        if i==0 or sections[i] is not sections[i-1] or (m.numerator,m.denominator)!=(measures[i-1].numerator,measures[i-1].denominator):
            phase=0
        phase+=1
        s=strengths[i]
        section_end=i+1<len(measures) and sections[i] is not sections[i+1]
        # The last bar is not a recovery opportunity; preserve song closure.
        if i==len(measures)-1:continue
        rank=choose_cadence(cadences[i],phase,section_end,s)
        if rank is None:continue
        rank_counts[rank]+=1
        report["cadence_candidates"]=report.get("cadence_candidates",0)+1
        if not safe_tail_bar(i):
            if i in tail_protected: rejects["tail_protected_bar"]+=1
            else: rejects["tail_free_timing_or_fill"]+=1
            continue
        span=m.end_sec-m.start_sec; pulse=_pulse(m)
        # Look at the surrounding chart activity, not a fixed BPM cutoff.
        recent=measures[max(0,i-3):i+1]
        nps=sum(sum(n in HITS for n in x.notes) for x in recent)/max(.05,sum(x.end_sec-x.start_sec for x in recent))
        a=m.end_sec-rest_duration(rank,difficulty,s,pulse,span,nps)
        b=m.end_sec
        if strict_at(a,p,overrides) or strict_at(b-1e-5,p,overrides) or any(a<t<b-1e-5 for t in section_edges):
            rejects["tail_source_or_boundary"]+=1; continue
        for ra,rb in rolls:
            if ra<b and rb>a:
                a=max(a,rb+.0001)
        # Do not discard an entire opportunity because of an earlier accent.
        # Keep the accent and, where there is room, recover only after it.
        strong=[d.time_sec for d in drums[bisect_left(dt,a-.025):bisect_right(dt,b-.00001)]
                if d.drum_class in ("crash","tom") and d.velocity>=.7]
        strong.extend(t_at(i,j) for j,n in enumerate(m.notes) if n in (3,4) and a<=t_at(i,j)<b)
        if strong:a=max(a,max(strong)+.035)
        if a>=b-.08 or blocked(a,b-1e-5):
            rejects["tail_roll_or_accent"]+=1; continue
        # Do not cut an active vocal or an important vocal onset. A gap after
        # the real release is eligible, even if drums continue underneath.
        if vocal_led(i):
            # Only protect actual selected chart onsets inside the tail, not
            # every overlapping backing vocal duration.
            voiced=[t_at(i,j) for j,n in enumerate(m.notes) if n in HITS
                    and a<=t_at(i,j)<b and any(abs(t_at(i,j)-v.time_sec)<=.06
                    for v in vocals[bisect_left(times,t_at(i,j)-.06):bisect_right(times,t_at(i,j)+.06)])]
            if voiced:a=max(a,max(voiced)+.035)
            if a>=b-.08:
                rejects["tail_vocal_active"]+=1; continue
        remove=[j for j,n in enumerate(m.notes) if n in (1,2) and a<=t_at(i,j)<b and not strict_at(t_at(i,j),p,overrides)]
        if not remove:
            report["existing_phrase_rests"]=report.get("existing_phrase_rests",0)+1
            phrase_roll(i,a,rank)
            continue
        if any(n not in (0,1,2) and a<=t_at(i,j)<b for j,n in enumerate(m.notes)):
            rejects["tail_special_note"]+=1; continue
        if not any(n in HITS|{5,6,7,9} and t_at(i,j)<a for j,n in enumerate(m.notes)):
            rejects["tail_no_earlier_hit"]+=1; continue
        for j in remove: m.notes[j]=0
        report["phrase_tails"]+=1; report["removed_hits"]+=len(remove)
        example("section_tail" if rank=="section" else f"{rank}_bar_tail",i,a,b,len(remove))
        phrase_roll(i,a,rank)
    report["cadence_ranks"]=dict(rank_counts)
    hh,rr,bad=_chart_events(measures)
    report["after_phrase_tails"]=_pacing(measures,hh,rr,difficulty)
    report["roll_density_range_pct"]=[round(100*min(roll_strength(i) for i in range(len(measures)))),
        round(100*max(roll_strength(i) for i in range(len(measures))))]
    # Use actual durations, not inferred gaps. Prefer notes near phrase tails;
    # at high strength permit long isolated sustains anywhere in vocal-led bars.
    # Roll density is separate from the breathing-room intensity. At zero,
    # the cadence pass still creates rests without introducing any rolls.
    # Limit conversions to a small number per section-relative 4/8-bar group.
    last_roll_bar=-100
    for v in vocals:
        a=v.time_sec; i,j=nearest(a); m=measures[i]; strength=strengths[i]; pulse=_pulse(m)
        dur=float(v.duration_sec)
        rs=roll_strength(i)
        if rs<=0:continue
        if not safe_bar(i) or not vocal_eligible(i) or not allowed_at("vocals",a,plans[i],overrides):
            if dur>=min_roll: rejects["vocal_not_led_or_protected"]+=1
            continue
        if not isfinite(dur) or dur<max(min_roll, pulse*(1.8-.8*strength)): continue
        report["sustained_vocal_candidates"]=report.get("sustained_vocal_candidates",0)+1
        if i-last_roll_bar < (4 if rs>=.5 else 8):
            rejects["vocal_roll_frequency"]+=1; continue
        if a<m.start_sec+(m.end_sec-m.start_sec)*.5 and not vocal_led(i):
            rejects["vocal_not_near_tail"]+=1; continue
        end=min(a+dur,measures[-1].end_sec)
        if not vocal_led(i):
            core=[d for d in drums[bisect_left(dt,a+.055):bisect_left(dt,end-.025)]
                  if d.drum_class in ("kick","snare") and d.velocity>=.65]
            if len(core)>=2:
                rejects["vocal_roll_preserve_drum_groove"]+=1;continue
        nxt=bisect_right(times,a+.04)
        if nxt<len(times) and times[nxt]<end-.035:
            rejects["vocal_overlap_or_rearticulation"]+=1; continue
        if abs(t_at(i,j)-a)>min(.10,max(.045,pulse*.26)):
            rejects["vocal_onset_off_grid"]+=1; continue
        # A roll is activity, not rest. Commit only if it fits the pacing
        # budget established by the phrase-tail pass. Revert exactly otherwise.
        snapshot=[list(x.notes) for x in measures]
        saved_rolls=list(rolls); saved_changed=set(changed)
        saved_examples=list(report["examples"]); saved_count=report["removed_hits"]
        if make_roll(i,j,end,"vocal_rolls"):
            hh,rr,bad=_chart_events(measures)
            current=_pacing(measures,hh,rr,difficulty) if not bad else {}
            if current.get("interior_recovery_seconds",-1)<baseline_recovery-.10:
                for x,notes in zip(measures,snapshot):x.notes=notes
                rolls[:]=saved_rolls;changed.clear();changed.update(saved_changed)
                report["examples"]=saved_examples;report["removed_hits"]=saved_count
                report["vocal_rolls"]-=1;rejects["vocal_roll_recovery_budget"]+=1
            else:last_roll_bar=i
    # Quiet guitar passages: convert an existing lone downbeat to a small roll,
    # never create hits in wholly silent bars or replace a vocal phrase.
    for i,(m,p) in enumerate(zip(measures,plans)):
        if strengths[i]<.5 or roll_strength(i)<=0 or not safe_bar(i) or not getattr(p,"low_energy_guitar",False): continue
        if vocal_led(i) or strict_at(m.start_sec,p,overrides): continue
        nonzero=[j for j,n in enumerate(m.notes) if n]
        if nonzero==[0] and m.notes[0] in (1,2):
            quiet_end=min(m.start_sec+(m.end_sec-m.start_sec)*.55,m.end_sec-required_gap(m,difficulty))
            if quiet_end-m.start_sec>=min_roll:
                make_roll(i,0,quiet_end,"quiet_rolls")
    hits,spans,malformed=_chart_events(measures)
    report["after"]=_pacing(measures,hits,spans,difficulty)
    report["bars"]=[i+1 for i in sorted(changed)]
    report["rejections"]=dict(rejects)
    return report
