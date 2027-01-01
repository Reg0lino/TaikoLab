"""Opt-in fast groove shaping and separately selectable creative expansion."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import median
from .musical_tempo_audit import _bars, _groups, _gp_markers, _windows
from .groove_memory import MotifMemory, match_score, settings_key

STYLE = "groove_aware"
EXPANDED_STYLE = "groove_expanded"
BLOCK_STYLE = "groove_blocks"
STYLES = frozenset((STYLE, EXPANDED_STYLE, BLOCK_STYLE))
HITS = {1,2,3,4}
CORE = {"kick","snare"}
MIN_REPEAT = 4

@dataclass
class GrooveRun:
    first: int  # zero-based, inclusive
    end: int    # exclusive
    family: str
    section: str
    bpm: float

def detect(data, diagnostics=None):
    from .groove_recognition import feature, recognition_rows, repeated_end
    diagnostics = {} if diagnostics is None else diagnostics
    bars=_bars(data)
    diagnostics["source_bars"]=len(bars)
    if not bars:
        return []
    markers,unresolved=_gp_markers(data,bars)
    diagnostics.update(gp_markers=len(markers),gp_unresolved=len(unresolved))
    if not markers:
        return []
    rows=recognition_rows(bars,_groups(bars,data.get("drum_hits") or []),diagnostics)
    rejected=Counter()
    features=[feature(b,r,rejected) for b,r in zip(bars,rows)]
    runs=[]
    periods=Counter()
    for first,end in _windows(bars,markers,max(8,len(bars))):
        section=next((x["label"] for x in reversed(markers) if x["bar"]<=first+1),None)
        if section is None: continue
        start=first
        while start<end:
            f=features[start]
            if f is None:
                start+=1; continue
            # Compare stable one- and two-bar phases, tolerating kick
            # variation without allowing a shifted snare pulse.
            stop,period=max((repeated_end(features,start,end,p),-p) for p in (1,2))
            if stop-start<MIN_REPEAT:
                start+=1; continue
            period=-period
            # Alternating distinct groove families must not share a run's
            # expansion policy. Leave them to classic instead.
            if any(g.family!=f.family for g in features[start:stop]):
                start+=1; continue
            periods[period]+=1
            runs.append(GrooveRun(start,stop,f.family,section,median(b.bpm for b in bars[start:stop])))
            start=stop
    diagnostics.update(feature_rejections=dict(rejected),
                       feature_passed=sum(f is not None for f in features),
                       feature_families=dict(Counter(f.family for f in features if f)),
                       repeat_periods=dict(periods),
                       recognized_bars=sum(r.end-r.first for r in runs))
    return runs

def _roll_bars(measures):
    active=False
    blocked=set()
    for i,m in enumerate(measures):
        if active or any(n not in (0,1,2,3,4) for n in m.notes): blocked.add(i)
        for n in m.notes:
            if n in (5,6,7,9):active=True
            elif n==8:active=False
    return blocked

def _families(p):
    # Density = fraction of eligible measures, not a note-count multiplier.
    yield 2,p.groove_double_density
    yield 3,p.groove_triple_density or 0.
    if p.difficulty in ("oni","ura"):
        yield 4,p.groove_quad_density
        yield (8 if p.difficulty=="ura" else 6),p.groove_stream_density

def wants_groove(p):
    return (p.groove_triple_style in STYLES and p.follow_mode=="drums" and
            p.difficulty in ("hard","oni","ura") and (bool(p.groove_triple_density) if p.groove_triple_style==BLOCK_STYLE else any(amount>0 for _,amount in _families(p))))

def _motif(notes, idx, fixed, p):
    old=tuple(notes[j] for j in idx)
    anchor=1 if old[0] in (1,3) else 2
    other=3-anchor
    patterns=[(anchor,)*len(idx)]
    c=p.groove_triple_complexity
    if p.difficulty!="hard" and c>=.35:
        # For doubles, allow a mixed color only when the two existing
        # anchors already have different colors. Do not invent a D-K flick.
        if len(idx)!=2 or (old[0] in (1,3))!=(old[1] in (1,3)):
            patterns += [(anchor,)*k+(other,)*(len(idx)-k) for k in range(1,len(idx))]
    if p.difficulty!="hard" and c>=.65 and len(idx)>=4:
        patterns += [tuple(anchor if k//2%2==0 else other for k in range(len(idx)))]
    def matches(pattern):
        return all(j not in fixed or pattern[k]==(1 if notes[j] in (1,3) else 2)
                   for k,j in enumerate(idx))
    candidates=[pat for pat in patterns if matches(pat)]
    if not candidates: return None
    # Simplify Hard. On harder courses, favor structured two-color motifs
    # only when complexity requests them; never override fixed accents.
    def rank(pat):
        changes=sum(pat[k]!=(1 if n in (1,3) else 2) for k,n in enumerate(old))
        diversity=len(set(pat))-1
        return (diversity if c>=.55 and p.difficulty!="hard" else -diversity,-changes)
    pat=max(candidates,key=rank)
    return [old[k] if j in fixed else pat[k] for k,j in enumerate(idx)]

def _candidate(m,p,i,candidates,source_rows,length,phase,hat_full,preferred=None):
    notes=m.notes
    size=len(notes)
    dur=m.end_sec-m.start_sec
    dt=dur/size
    cells=defaultdict(set)
    for frac,h in source_rows:
        if h.get("source")!="tab": continue
        j=round(frac*size)
        if j<size and abs(frac*size-j)<=.30: cells[j].add(h["drum_class"])
    active=[j for j,n in enumerate(notes) if n in HITS]
    fixed=set()
    eligible=[]
    for j in active:
        c=candidates.get((i,j))
        cls=c.source if c else ""
        # Strong downbeats, snare backbeats, crashes, large hits, non-drum
        # sources and unknown identities are never deleted or recolored.
        if (j==0 or notes[j] in (3,4) or not c
            or cls not in ("drum:kick","drum:snare","drum:hihat","drum:ride")
            or "crash" in cells[j] or "tom" in cells[j]
            or ("snare" in cells[j] and j%(size//8)==0)
            or (hat_full and cls=="drum:hihat")
            or (p.ride_cymbal_mode=="full_kat" and cls=="drum:ride")):
            fixed.add(j)
        if c and cls in ("drum:kick","drum:snare") and cls.split(":",1)[1] in cells[j]:
            eligible.append(j)
    options=[]
    for k in range(len(eligible)-length+1):
        idx=eligible[k:k+length]
        gaps=[(b-a)*dt for a,b in zip(idx,idx[1:])]
        step=median(gaps)
        if min(gaps)<max(.055,p.min_gap_ms/1000)-1e-7 or max(gaps)>.19 or max(gaps)>1.2*min(gaps):
            continue
        if 15/step>p.groove_triple_max_bpm+1e-6:
            continue  # physical sixteenth-equivalent BPM; no logical half-time assumption
        if length>p.groove_triple_max_hits and length<=4:
            continue
        # Expanded mode must never silently substitute slow eighth-note
        # recoloring for a physical burst.
        if p.groove_triple_style==EXPANDED_STYLE:
            from .groove_connectivity import fast_step
            if not fast_step(m,round(step/dt)):continue
        # Give the burst a natural entrance and exit. Remove only movable
        # neighboring hits, including a cymbal interleaved between core strikes.
        neighbors=[j for j in active if j not in idx and
                   (idx[0]<j<idx[-1] if p.groove_triple_style==EXPANDED_STYLE
                    else idx[0]*dt-1.3*step<=j*dt<=idx[-1]*dt+1.3*step)]
        if any(j in fixed for j in neighbors) or len(neighbors)> (3 if p.difficulty=="hard" else 2):
            continue
        # Avoid creating a burst that crosses a barline in this first version.
        if idx[0]*dt<1.3*step or dur-idx[-1]*dt<1.3*step:
            continue
        colors=_motif(notes,idx,fixed,p)
        if colors is None: continue
        trial=list(notes)
        for j in neighbors: trial[j]=0
        for j,n in zip(idx,colors): trial[j]=n
        if p.groove_triple_style==EXPANDED_STYLE:
            from .groove_connectivity import connected
            cycle=8 if p.groove_phrase_cadence=="call_resp_8bar" else 4
            if not connected(trial,idx,round(step/dt),phase%cycle==cycle-1):continue
        if trial==notes: continue
        # Reuse phase within recurring phrases; move the response later in the bar.
        cycle=8 if p.groove_phrase_cadence=="call_resp_8bar" else 4
        target=.30 if phase%cycle<cycle//2 else .68
        rank=(match_score(preferred,notes,trial),idx[0]%(size//8)==0,
              len(neighbors)>0, -abs((idx[0]+idx[-1])/2/size-target), -len(neighbors), -idx[0])
        options.append((rank,trial))
    return max(options,key=lambda x:x[0])[1] if options else None

def recognized_bars(analysis,slots,plans,*,warped=False):
    """Restrict secondary accent suppression to matched authored groove runs."""
    if warped or not any(wants_groove(p) for p in plans):
        return set()
    data=analysis.model_dump(mode="json",include={"midi_measure_spans","drum_hits","gp_hints"})
    bars=_bars(data)
    if len(bars)!=len(slots) or any(
        abs(s.start_sec-b.start)>.001 or abs(s.end_sec-b.end)>.001 or
        (s.numerator,s.denominator)!=(b.numerator,b.denominator) for s,b in zip(slots,bars)):
        return set()
    return {i for run in detect(data) for i in range(run.first,run.end)
            if plans[i].groove_triple_style!=BLOCK_STYLE}

def strict_source_at(t,p,ov):
    from .rhythm_sources import explicit_rule
    from .section_builder import _find_section_override
    rule=explicit_rule(ov,p.difficulty,_find_section_override(t,ov),p.course_source_mode)
    return bool(rule and rule[0]=="strict")

def apply_groove_aware(analysis,measures,plans,candidates,overrides,protected_bars=(),*,warped=False,strict_at=None,claimed_bars=None, trace=None):
    trace={} if trace is None else trace
    stats={"runs":0,"changed":0,"removed":0,"added":0,"expanded":0,"gallop":0,"fast_driving":0,"midtempo_rock":0,
           "motifs_reused":0,"motif_rhythms_reused":0,"rests_reused":0}
    stats.update(status="not_requested", recognized_bars=0, eligible_bars=0)
    if not any(p.groove_triple_style in STYLES for p in plans):
        return measures,stats
    if warped:
        stats["status"]="warped_grid"
        return measures,stats
    data=analysis.model_dump(mode="json",include={"midi_measure_spans","drum_hits","gp_hints"})
    bars=_bars(data)
    if len(bars)!=len(measures) or len(plans)!=len(measures):
        stats["status"]="source_bar_count_mismatch"
        return measures,stats
    if any(abs(m.start_sec-b.start)>.001 or abs(m.end_sec-b.end)>.001 or
           (m.numerator,m.denominator)!=(b.numerator,b.denominator) for m,b in zip(measures,bars)):
        stats["status"]="source_geometry_mismatch"
        return measures,stats
    diagnostics={}
    runs=detect(data,diagnostics)
    stats["recognition"]=diagnostics
    stats["status"]="confirmed_runs" if runs else "no_confirmed_runs"
    stats["recognized_bars"]=sum(r.end-r.first for r in runs)
    stats["native_empty_chunks"]=0
    stats["selected_patterns"]={}
    stats["valid_proposals"]={}
    stats["recovery_bars"]=0
    stats["recovery_removed"]=0
    stats["fast_compound"]={"eligible":0,"selected":0,"bars":[],"patterns":{},"no_safe_candidate":0}
    from .fast_punk_phrases import fast_run, compound_candidate
    if strict_at is None:
        strict_at=strict_source_at
    rows=_groups(bars,data.get("drum_hits") or [])
    blocked=set(protected_bars)|_roll_bars(measures)
    bounds={t for sec in overrides.sections for t in (sec.start_sec,sec.end_sec)} if overrides else set()
    hat_full=bool(overrides and overrides.hihat_mode=="full")
    out=list(measures)
    double_claimed=set()
    if any(p.groove_triple_style==BLOCK_STYLE for p in plans):
        from .groove_doublepace import arrange_doublepace
        double_edits,double_claimed=arrange_doublepace(
            data,bars,measures,plans,candidates,blocked,bounds,strict_at,overrides,hat_full,trace,stats)
        double_ids=stats["doublepace_blocks"].get("source_bar_ids",[])
        stats["recognized_bars"]=len({i+1 for r in runs for i in range(r.first,r.end)}|set(double_ids))
        if double_ids:
            stats["status"]="doublepace_and_native" if runs else "doublepace_confirmed"
        if double_claimed:
            stats["eligible_bars"]+=len(double_claimed)
            if claimed_bars is not None:claimed_bars.update(double_claimed)
            for i,notes in double_edits.items():
                out[i]=measures[i].model_copy(update={"notes":notes})
    if not runs:return out,stats
    memory=MotifMemory(data,bars)
    block_motifs={}
    for run in runs:
        eligible=[]
        stats["runs"]+=1
        stats[run.family]+=1
        for i in range(run.first,run.end):
            m,p=measures[i],plans[i]
            trace.setdefault(i,{}).update(family=run.family,section=run.section)
            if (i in blocked or i in double_claimed or p.groove_triple_style not in STYLES or p.difficulty not in ("hard","oni","ura")
                or p.follow_mode!="drums" or p.is_blast_zone or p.free_timing or m.free_timing
                or len(m.notes)<16 or len(m.notes)%16 or p.low_energy_guitar
                or strict_at((m.start_sec+m.end_sec)/2,p,overrides)
                or any(m.start_sec<t<m.end_sec for t in bounds)):
                continue
            eligible.append(i)
            trace.setdefault(i,{})["native_eligible"]=True
        stats["eligible_bars"]+=len(eligible)
        # Partition on gaps/setting changes; don't carry cadence or density
        # budgets across a section override.
        chunks=[]
        for i in eligible:
            p=plans[i]
            key=settings_key(p)
            if not chunks or chunks[-1][0]!=key or chunks[-1][1][-1]!=i-1 or measures[i].start_sec in bounds:
                chunks.append((key,[i]))
            else: chunks[-1][1].append(i)
        for _,chunk in chunks:
            # GP-relative phase survives a fill or protected bar interrupting
            # a recognized run. Repeated sections can keep the same call/response.
            phases={i:memory.phase(i) for i in chunk}
            if plans[chunk[0]].groove_triple_style==BLOCK_STYLE:
                from .groove_blocks import arrange_chunk
                selected=arrange_chunk(measures,plans,candidates,rows,chunk,phases,
                                       hat_full,fast_run(run),trace,stats,
                                       motif_store=block_motifs,section_at=lambda i:memory.position(i)[0])
                if claimed_bars is not None:claimed_bars.update(chunk)
                for i,notes in selected.items():
                    out[i]=measures[i].model_copy(update={"notes":notes})
                continue
            keys={i:memory.key(i,measures[i],plans[i],rows[i],run.family) for i in chunk}
            recalls={i:memory.recall(keys[i],memory.position(i)[1],measures[i].notes) for i in chunk}
            selected={}
            families=list(reversed(list(_families(plans[chunk[0]]))))
            budgets={length:max(0,int(len(chunk)*min(1.,amount)+.5)) for length,amount in families if amount>0}
            proposals={}
            compounds={}
            fast_bars={i for i in chunk if fast_run(run) and plans[i].groove_triple_style==EXPANDED_STYLE}
            stats["fast_compound"]["eligible"]+=len(fast_bars)
            attempted=set()
            # Fast phrases have a shared ceiling and fixed GP-relative
            # slots. A failed candidate means retain the real beat.
            fast_cap=(len(chunk)+1)//2 if fast_bars else len(chunk)
            if fast_bars:
                fast_cap=min(fast_cap,sum(budgets.values()))
                stats["fast_compound"].setdefault("plain_reserved",0)
                stats["fast_compound"]["plain_reserved"]+=sum(phases[i]%4 in (0,2) for i in fast_bars)
            # Reserve only bars where actual tail recovery is safe.
            # Zero pattern budgets remain a no-op. A fully failed native
            # chunk still falls back to Classic, without thinning first.
            from .groove_recovery import recovery_candidate
            recovery={}
            if any(budgets.values()):
                for i in chunk:
                    candidate=recovery_candidate(measures[i],plans[i],i,candidates,rows[i],phases[i],hat_full,run.family)
                    if candidate is not None:
                        recovery[i]=candidate

            def propose(i,length,preferred=None):
                cache_key=(i,length,preferred)
                if cache_key in proposals:return proposals[cache_key]
                p=plans[i]
                phase=phases[i]
                if i in fast_bars:
                    if phase%4 in (0,2) or (length==2 and phase%4!=3):
                        return None
                    if length in (2,3):
                        attempted.add(i)
                        compound=compound_candidate(measures[i],p,i,candidates,rows[i],length,phase,hat_full,preferred)
                        candidate=None
                        if compound is not None:
                            candidate,groups=compound
                            compounds[i,tuple(candidate)]=groups
                            if preferred is None:
                                stats["valid_proposals"][length]=stats["valid_proposals"].get(length,0)+1
                        proposals[cache_key]=candidate
                        return candidate
                candidate=None
                alternatives=[]
                if p.groove_triple_style==EXPANDED_STYLE:
                    from .groove_expansion import expanded_candidate
                    candidate=expanded_candidate(measures[i],p,i,candidates,rows[i],length,phase,hat_full,run.family,preferred=preferred)
                    if candidate is not None:alternatives.append(candidate)
                    if (candidate is None or preferred is not None) and length==8:
                        candidate6=expanded_candidate(measures[i],p,i,candidates,rows[i],6,phase,hat_full,run.family,preferred=preferred)
                        if candidate6 is not None:alternatives.append(candidate6)
                if not alternatives or preferred is not None:
                    fallback=_candidate(measures[i],p,i,candidates,rows[i],length,phase,hat_full,preferred=preferred)
                    if fallback is not None:alternatives.append(fallback)
                # Preserve the usual expanded-first fallback order unless a
                # current safety-validated alternative matches the memory better.
                candidate=max(alternatives,key=lambda n:match_score(preferred,measures[i].notes,n)) if alternatives else None
                proposals[cache_key]=candidate
                if preferred is None and candidate is not None:
                    stats["valid_proposals"][length]=stats["valid_proposals"].get(length,0)+1
                return candidate

            def cadence_rank(i):
                phase=phases[i]
                cycle=8 if plans[i].groove_phrase_cadence=="call_resp_8bar" else 4
                if i in fast_bars:
                    return (phase%4==1,phase%cycle==1,-phase%4,-phase)
                return (memory.final_response(i,plans[i]),phase%cycle in (cycle-2,cycle-1),phase%cycle,-phase)

            # Revalidate remembered selections before assigning new motifs.
            # A recall never bypasses the source checks or a per-family budget.
            for length,_ in families:
                if not budgets.get(length):continue
                choices=[]
                for i in chunk:
                    old=recalls[i]
                    if i in selected or i in recovery or old is None or old.length!=length:continue
                    proposed=propose(i,length,old)
                    score=match_score(old,measures[i].notes,proposed) if proposed is not None else 0
                    if score:
                        choices.append((score,cadence_rank(i),i,proposed))
                for score,_,i,notes in sorted(choices,reverse=True)[:min(budgets[length],max(0,fast_cap-len(selected)))]:
                    selected[i]=(length,notes)
                    budgets[length]-=1
                    stats["motifs_reused"]+=1
                    if score==1:stats["motif_rhythms_reused"]+=1

            # Remember intentionally plain bars too. A short repeat may use
            # less than its theoretical quota to maintain the established rest.
            resting={i for i in chunk if recalls[i] is not None and recalls[i].length==0
                     and not memory.final_response(i,plans[i])}
            stats["rests_reused"]+=len(resting)
            for length,_ in families:
                if not budgets.get(length):continue
                choices=[]
                for i in chunk:
                    if i in selected or i in resting or i in recovery:continue
                    candidate=propose(i,length)
                    if candidate is not None:
                        choices.append((cadence_rank(i),i,candidate))
                for _,i,notes in sorted(choices,reverse=True)[:min(budgets[length],max(0,fast_cap-len(selected)))]:
                    selected[i]=(length,notes)
                    budgets[length]-=1

            stats["fast_compound"]["no_safe_candidate"]+=sum(
                not any(bar==i for bar,_ in compounds) for i in attempted)

            # A recognized groove is not necessarily arrangeable. If every
            # proposal failed, let the classic engine try instead. Once a
            # chunk has a playable motif, retain its intentional plain bars.
            if not selected and not resting and not fast_bars:
                for i in chunk:trace.setdefault(i,{})["native_result"]="no_valid_selection"
                stats["native_empty_chunks"]+=1
                continue
            if claimed_bars is not None:
                claimed_bars.update(chunk)

            # Store the initial successful arrangement locally for this build.
            # Never overwrite it with a later variation or a failed recall.
            for i in chunk:
                old=measures[i].notes
                length,notes=selected.get(i,(0,recovery.get(i,old)))
                memory.remember(keys[i],memory.position(i)[1],length,old,notes)
                trace.setdefault(i,{}).update(engine="native_burst" if length else ("recovery" if notes!=old else "native_plain"), pattern_target=length)
                if not length:
                    if notes!=old:
                        out[i]=measures[i].model_copy(update={"notes":notes})
                        stats["recovery_bars"]+=1
                        count=sum(a in HITS and b==0 for a,b in zip(old,notes))
                        stats["recovery_removed"]+=count
                        stats["removed"]+=count
                    continue
                groups=compounds.get((i,tuple(notes)))
                if groups:
                    fast=stats["fast_compound"]
                    fast["selected"]+=1
                    fast["bars"].append(i+1)
                    label="+".join(map(str,groups))
                    fast["patterns"][label]=fast["patterns"].get(label,0)+1
                    trace[i]["fast_compound"]=label
                stats["selected_patterns"][length]=stats["selected_patterns"].get(length,0)+1
                out[i]=measures[i].model_copy(update={"notes":notes})
                stats["changed"]+=1
                stats["removed"]+=sum(a in HITS and b==0 for a,b in zip(old,notes))
                added=sum(a==0 and b in HITS for a,b in zip(old,notes))
                stats["added"]+=added
                stats["expanded"]+=bool(added)
    return out,stats

def main():
    import argparse,json
    from pathlib import Path
    ap=argparse.ArgumentParser(description="Read-only source groove recognition.")
    ap.add_argument("workspaces",nargs="+",type=Path)
    args=ap.parse_args()
    for w in args.workspaces:
        data=json.loads((w/"analysis.json").read_text(encoding="utf-8-sig"))
        diagnostics={}
        runs=detect(data,diagnostics)
        print(f"{w.name}: {len(runs)} confirmed repeating runs")
        for r in runs:
            print(f"  bars {r.first+1}-{r.end}: {r.section} | {r.family} | {r.bpm:.1f} source BPM")
        if not runs: print("  No confirmed repeating 4/4 backbeats; source grid unchanged.")
        print("  Recognition:", diagnostics)
if __name__=="__main__":main()
