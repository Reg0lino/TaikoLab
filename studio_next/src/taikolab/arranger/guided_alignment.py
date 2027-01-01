"""Read-only, bounded source-aware timing proposal from a persistent anchor."""
from __future__ import annotations

import numpy as np

STEP = .020
RADIUS = .80
MIN_GAIN = .035


def audio_evidence(path):
    import librosa
    from scipy.ndimage import gaussian_filter1d, maximum_filter1d
    from scipy.signal import stft, find_peaks

    y, sr = librosa.load(str(path), sr=22050, mono=True)
    if len(y) < sr // 2:
        raise ValueError("Audio is too short for alignment.")
    hop = 110
    f, t, spec = stft(y, fs=sr, nperseg=512, noverlap=512-hop, boundary="zeros")
    mag = np.log1p(1000*np.abs(spec))
    flux = np.maximum(0, np.diff(mag, axis=1, prepend=mag[:, :1]))
    bands = []
    for lo, hi in [(35, 220), (250, 5000)]:
        e = flux[(f >= lo) & (f < hi)].mean(axis=0)
        local = maximum_filter1d(e, size=201)
        norm = e / np.maximum(local, max(1e-5, np.percentile(e, 85)*.5))
        peaks, _ = find_peaks(norm, height=.16, prominence=.08, distance=5)
        impulses = np.zeros_like(norm)
        impulses[peaks] = np.clip(norm[peaks], 0, 1)
        # Soft +/- 25 ms timing tolerance, with maxima rather than counted extra hits.
        evidence = maximum_filter1d(impulses, size=5)
        bands.append(np.clip(gaussian_filter1d(evidence, sigma=1.8), 0, 1))
    return t, np.asarray(bands), len(y)/sr


def source_templates(analysis, mapping, count):
    spans = analysis.midi_measure_spans
    hits = sorted((h.time_sec, int(h.drum_class == "snare")) for h in analysis.drum_hits
                  if h.source == "tab" and h.drum_class in ("kick", "snare"))
    result = []
    times = np.array([h[0] for h in hits])
    for group in mapping[:count]:
        a, b = spans[group[0]].start_sec, spans[group[-1]].end_sec
        left, right = np.searchsorted(times, [a, b])
        # Deduplicate class/position; do not let double-coded hits dominate.
        events = sorted(set((round((t-a)/(b-a), 5), k) for t,k in hits[left:right]))
        result.append((b-a, events))
    return result


def score_bar(a, b, events, t, bands):
    result = np.zeros(np.broadcast_shapes(np.shape(a), np.shape(b)))
    if not events:
        return result
    for k in (0, 1):
        phases = [p for p,c in events if c == k]
        if not phases:
            continue
        for phase in phases:
            result += np.interp(a + (b-a)*phase, t, bands[k], left=0, right=0)
    return result/len(events)


def propose(times, templates, meters, start, locks, t, bands, audio_duration, offset=0., fixed_tail=False):
    """DP on barline offsets. Baseline zero is always a candidate; no whole-bar jumps."""
    original = np.asarray(times, dtype=float)
    n = len(original)-1
    if not 0 <= start < n or start not in locks:
        raise ValueError("Select a locked starting measure.")
    shifts = np.arange(-round(RADIUS/STEP), round(RADIUS/STEP)+1)*STEP
    zero = len(shifts)//2
    prev = np.full(len(shifts), -np.inf)
    prev[zero] = 0.
    backs = []
    active = 0
    baseline_scores = []
    end_limit = max(audio_duration, original[-1]+offset)
    for i in range(start, n):
        dur, events = templates[i]
        good = len(events) >= 3 and len({k for _,k in events}) == 2
        a = original[i]+shifts[:,None]+offset
        b = original[i+1]+shifts[None,:]+offset
        length = b-a
        olddur = original[i+1]-original[i]
        pulse = 240*meters[i][0]/meters[i][1]
        delta = shifts[None,:]-shifts[:,None]
        # Conservative tempo change per bar and gentle preference for source tempo.
        limit = min(.24, max(.055, olddur*.14))
        valid = (np.abs(delta) <= limit+1e-9) & (length >= .12) & (pulse/np.maximum(length,.001)>25) & (pulse/np.maximum(length,.001)<480)
        valid &= (b <= end_limit+1e-8) & (a >= 0)
        if i+1 in locks or (fixed_tail and i+1==n):
            valid &= np.arange(len(shifts))[None,:] == zero
        # Don't invent timing drift during a sparse or drumless bar.
        if not good:
            valid &= np.abs(delta)<1e-9
        evidence = score_bar(a,b,events,t,bands) if good else np.zeros_like(length)
        baseline_scores.append(float(evidence[zero,zero]))
        active += int(good)
        penalty = .12*np.abs(delta)/max(limit,.001) + .018*np.abs(shifts[None,:])/RADIUS
        if good:
            # The captured source bar duration is a soft prior, not ground truth.
            penalty += .025*np.minimum(2.,np.abs(length-dur)/max(dur,.12))
        values = np.where(valid, prev[:,None]+evidence-penalty, -np.inf)
        back = np.argmax(values, axis=0)
        prev = values[back,np.arange(len(shifts))]
        backs.append(back)
    if not np.isfinite(prev).any() or active < 3:
        return list(times), {"reason":"Insufficient reliable drum evidence or no safe path.", "evidence_bars":active}
    j = int(np.argmax(prev))
    path = [j]
    for back in reversed(backs):
        j = int(back[j])
        path.append(j)
    path.reverse()
    proposed = original.copy()
    proposed[start:] += shifts[path]
    # Restore exact lock values, including floating point representation.
    for i in locks:
        proposed[i] = original[i]
    if fixed_tail:
        proposed[-1] = original[-1]
    new_scores = []
    for i in range(start,n):
        _, events=templates[i]
        if len(events)>=3 and len({k for _,k in events})==2:
            new_scores.append(float(score_bar(proposed[i]+offset, proposed[i+1]+offset, events,t,bands)))
        else:
            new_scores.append(0.)
    gain = (sum(new_scores)-sum(baseline_scores))/active
    summary = {"evidence_bars":active, "before":round(sum(baseline_scores)/active,3),
               "after":round(sum(new_scores)/active,3), "gain":round(gain,3)}
    if gain < MIN_GAIN or sum(x-y>.10 for x,y in zip(baseline_scores,new_scores)) > active*.18:
        return list(times), {**summary,"reason":"No sufficiently supported improvement. Grid unchanged."}
    changed = np.abs(proposed-original)>.001
    summary.update(changed_barlines=int(changed.sum()), max_move_ms=round(float(np.abs(proposed-original).max())*1000),
                   reason="Audio onset agreement improved in a bounded forward search. Verify by ear.")
    return proposed.tolist(), summary


def _class_peaks(t,bands):
    """Sharper onset proxies from the same flux evidence (not ground truth)."""
    from scipy.signal import find_peaks
    if len(t)<3:return (np.array([]),np.array([]))
    step=float(np.median(np.diff(t)))
    if not np.isfinite(step) or step<=0:return (np.array([]),np.array([]))
    output=[]
    for band in bands[:2]:
        positive=band[band>0]
        floor=max(.035,.12*float(np.percentile(positive,75))) if len(positive) else .035
        peaks,_=find_peaks(band,height=floor,prominence=.015,distance=max(1,round(.030/step)))
        output.append(t[peaks])
    return output


def _unique_matches(grid,templates,start,end,offset,peaks,tolerance=.035):
    """Ordered, one-to-one same-class event matching. No repeated credit."""
    targets=[[],[]]
    counts={i:0 for i in range(start,end)}
    for i in range(start,end):
        _,events=templates[i]
        if len(events)<2 or len({k for _,k in events})<2:continue
        for phase,k in events:
            time=grid[i]+(grid[i+1]-grid[i])*phase+offset
            targets[k].append((time,i))
            counts[i]+=1
    matched={i:0 for i in counts}
    for rows,onsets in zip(targets,peaks):
        j=0
        for time,i in sorted(rows):
            while j<len(onsets) and onsets[j]<time-tolerance:j+=1
            if j<len(onsets) and onsets[j]<=time+tolerance:
                matched[i]+=1
                j+=1
    return counts,matched


def audit_candidate(old,new,templates,start,end,offset,t,bands):
    """Guard already-good windows against overly optimistic onset scores."""
    peaks=_class_peaks(t,bands)
    counts,before=_unique_matches(old,templates,start,end,offset,peaks)
    _,after=_unique_matches(new,templates,start,end,offset,peaks)
    total=sum(counts.values());a=sum(before.values());b=sum(after.values())
    summary={"method":"same-class flux peaks; heuristic, not independent ground truth",
             "tolerance_ms":35,"expected":total,"before_matches":a,"after_matches":b,
             "before_recall":round(a/max(1,total),3),"after_recall":round(b/max(1,total),3),
             "regressed_windows":[],"status":"low_evidence"}
    if total<24 or a<8:return summary
    for left in range(start,end,4):
        right=min(end,left+4)
        n=sum(counts[i] for i in range(left,right))
        if n<12:continue
        x=sum(before[i] for i in range(left,right));y=sum(after[i] for i in range(left,right))
        if x/n>=.60 and x-y>=4 and (x-y)/n>=.20:
            summary["regressed_windows"].append({"first_bar":left+1,"last_bar":right,
                "before":round(x/n,3),"after":round(y/n,3),"lost_matches":x-y})
    if summary["regressed_windows"] or (a/total>=.50 and a-b>=5 and (a-b)/total>=.07):
        summary["status"]="regression"
    else:
        summary["status"]="no_material_regression"
    return summary


def guided_preview(analysis, overrides, chart, source_index, audio_path, *, folder=None, mode="raw_midi_reseed", scope="to_end"):
    from taikolab.arranger.alignment_anchors import validate_anchors, verify_chart
    validate_anchors(analysis, overrides, chart)
    mapping, first = verify_chart(analysis, overrides, chart)
    if any(m.free_timing for m in first):
        raise ValueError("Guided repair requires a numbered musical grid without free-timing bars.")
    if any(abs(a.end_sec-b.start_sec)>.001 for a,b in zip(first,first[1:])):
        raise ValueError("Guided repair requires contiguous measures.")
    by_source = {g[0]:i for i,g in enumerate(mapping)}
    locks = {by_source[a.source_bar_index] for a in overrides.alignment_anchors}
    start = by_source.get(source_index)
    if start is None or start not in locks:
        raise ValueError("Select an existing locked MIDI source bar.")
    if scope=="to_end":
        end=len(first)
    elif scope=="next_anchor":
        later=[i for i in locks if i>start]
        if not later:raise ValueError("Lock a later source bar before using the next-anchor range.")
        end=min(later)
    else:
        raise ValueError("Unknown alignment scope.")
    if end-start > 600:
        raise ValueError("Guided repair currently supports up to 600 measures after the anchor.")
    times = [m.start_sec for m in first]+[first[-1].end_sec]
    if mode == "raw_midi_reseed":
        if folder is None:
            raise ValueError("Raw MIDI reconstruction requires the workspace folder.")
        templates = raw_templates(analysis,mapping,len(first),folder)
        solver = rebuild_from_source
    elif mode == "local_polish":
        templates = source_templates(analysis,mapping,len(first))
        solver = propose
    else:
        raise ValueError("Unknown anchor alignment mode.")
    from pathlib import Path
    audio_path=Path(audio_path)
    stat=audio_path.stat()
    t,bands,duration = audio_evidence(audio_path)
    current=audio_path.stat()
    if (stat.st_size,stat.st_mtime_ns)!=(current.st_size,current.st_mtime_ns):
        raise ValueError("Source audio changed during analysis; retry with the original recording.")
    cached=float(analysis.duration_sec)
    if cached>0 and abs(cached-duration)>max(1.0,cached*.01):
        raise ValueError(f"Decoded audio duration ({duration:.2f}s) differs from cached analysis ({cached:.2f}s). Verify the original recording before realigning.")
    offset=(overrides.global_offset_ms or 0)/1000
    scoped_locks={i for i in locks if i<=end}
    scoped,summary=solver(times[:end+1],templates[:end],[(m.numerator,m.denominator) for m in first[:end]],
                         start,scoped_locks,t,bands,duration,offset,
                         fixed_tail=scope=="next_anchor" or overrides.trim_end_sec is not None)
    result=list(scoped)+times[end+1:]
    # The entire accepted grid must remain reconstructible and preserve both
    # sides of a bounded repair, regardless of the solver's implementation.
    fixed=set(range(start+1))|locks
    if scope=="next_anchor" or overrides.trim_end_sec is not None:
        fixed.update(range(end,len(times)))
    if (len(result)!=len(times) or not np.isfinite(result).all() or
        any(abs(result[i]-times[i])>1e-7 for i in fixed) or
        any(result[i+1]-result[i]<.12-1e-7 for i in range(start,end))):
        raise ValueError("Alignment proposal violates a saved anchor or grid boundary; no change made.")
    summary.setdefault("mode",mode)
    summary.update(scope=scope,end_bar=end,source_anchor_bar=source_index+1,
                   anchor_audio_sec=round(times[start]+offset,4))
    report=audit_candidate(times,result,templates,start,end,offset,t,bands)
    summary["match_audit"]=report
    if result!=times and report["status"]=="regression":
        summary["candidate_changed_barlines"]=summary.get("changed_barlines",0)
        summary["changed_barlines"]=0
        summary["reason"]="Candidate rejected: one-to-one onset matching detected a material regression. Existing grid unchanged. Try a shorter locked range."
        result=list(times)
    # Verify the exact future grid before returning. Notes and all course metadata stay intact.
    if result != times:
        ov=overrides.model_copy(deep=True)
        ov.barline_times=result
        if ov.trim_end_sec is not None:
            ov.trim_end_sec=result[-1]
        proposed=chart.model_copy(deep=True)
        for course in proposed.courses:
            for i,m in enumerate(course.measures):
                m.start_sec,m.end_sec=result[i:i+2]
                m.bpm=240*m.numerator/(m.denominator*(m.end_sec-m.start_sec))
        validate_anchors(analysis,ov,proposed)
        # Verify other boundaries are reconstructible, not just locks.
        verify_chart(analysis,ov,proposed)
    summary["start_bar"]=start
    summary["locked_barlines"]=len(locks)
    return {"barline_times":result, "changed":result!=times, "summary":summary}


def raw_templates(analysis, mapping, count, folder):
    """Rebuild duration + hit phases from verified raw MIDI, not its previous audio warp."""
    import hashlib
    import mido
    from taikolab.ingest.alignment.artifact import load_alignment_artifact

    artifact = load_alignment_artifact(folder)
    if artifact is None:
        raise ValueError("No verified captured alignment artifact. Cannot reconstruct source timing.")
    paths = [folder/"input.mid", folder/"input.midi"]
    path = next((p for p in paths if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==artifact.midi_sha256), None)
    if path is None:
        raise ValueError("Original staged MIDI is missing or differs from captured alignment.")
    # Check retained audio geometry against the capture before trusting its source coordinates.
    outputs = list(artifact.output_bars)
    spans = analysis.midi_measure_spans
    resolved=[]
    j=0
    for idx,span in enumerate(spans):
        while j<len(outputs) and outputs[j].audio_end_sec < span.end_sec-.025:
            j+=1
        if j>=len(outputs):
            raise ValueError("Captured output-to-MIDI mapping is incomplete.")
        b=outputs[j]
        if (abs(b.audio_start_sec-span.start_sec)>.025 or abs(b.audio_end_sec-span.end_sec)>.025
            or (b.numerator,b.denominator)!=(span.numerator,span.denominator)
            or b.source_end_sec<=b.source_start_sec):
            raise ValueError("Captured source geometry is clipped or differs from analysis. Numbered repair is unsafe.")
        a,c=float(b.source_start_sec),float(b.source_end_sec)
        full=float(b.full_audio_end_sec-b.full_audio_start_sec)
        if full<=0:
            raise ValueError("Captured raw span duration is invalid.")
        if abs(b.audio_start_sec-b.full_audio_start_sec)>.001 or abs(b.audio_end_sec-b.full_audio_end_sec)>.001:
            if idx not in (0,len(spans)-1):
                raise ValueError("Internal clipped MIDI span; source reconstruction is unsafe.")
            a,c=(a+(c-a)*(b.audio_start_sec-b.full_audio_start_sec)/full,
                 a+(c-a)*(b.audio_end_sec-b.full_audio_start_sec)/full)
        resolved.append((a,c))
        j+=1
    if any(abs(a[1]-b[0])>.015 for a,b in zip(resolved,resolved[1:])):
        raise ValueError("Captured raw source spans are not contiguous.")
    # Mido iteration integrates the original tempo map into seconds.
    hits=[]; clock=0.
    for msg in mido.MidiFile(str(path)):
        clock+=msg.time
        if (msg.type=="note_on" and msg.velocity>0 and msg.channel==9
            and msg.note in (35,36,37,38,40)):
            hits.append((clock,int(msg.note not in (35,36))))
    hit_times=np.array([t for t,k in hits])
    result=[]
    for group in mapping[:count]:
        a,b=resolved[group[0]][0],resolved[group[-1]][1]
        left,right=np.searchsorted(hit_times,[a-1e-7,b-1e-7])
        events=sorted(set((round(max(0.,(t-a)/(b-a)),6),k) for t,k in hits[left:right]))
        result.append((b-a,events))
    if not any(events for _,events in result):
        raise ValueError("No raw MIDI kick/snare events could be verified.")
    return result


def source_seed(times, templates, start, locks, fixed_tail=False):
    """Exact selected anchor; subsequent pins partition the raw tempo map."""
    old=np.asarray(times,dtype=float)
    seed=old.copy()
    n=len(templates)
    fixed=sorted({i for i in locks if start<=i<n}|({n} if fixed_tail else set()))
    if not fixed or fixed[0]!=start:
        raise ValueError("Select a locked starting measure.")
    for left,right in zip(fixed,fixed[1:]+[n]):
        if left==right:continue
        cumulative=np.r_[0.,np.cumsum([d for d,_ in templates[left:right]])]
        ratio=(old[right]-old[left])/cumulative[-1] if right in fixed else 1.
        if not .65<=ratio<=1.5:
            raise ValueError("Locked interval is incompatible with the raw MIDI tempo map.")
        seed[left:right+1]=old[left]+cumulative*ratio
        if right in fixed:seed[right]=old[right]
    return seed


def rebuild_from_source(times, templates, meters, start, locks, t, bands, audio_duration, offset=0., fixed_tail=False):
    """Constrained raw-tempo-seeded DP with a free end and independent old-grid comparison."""
    old=np.asarray(times,dtype=float)
    seed=source_seed(times,templates,start,locks,fixed_tail)
    n=len(templates)
    # 20ms lattice near the raw source forecast. Local step constraints prevent
    # arbitrary phase jumps, yet successive errors may accumulate over many bars.
    step=.020
    radius=3.
    shifts=np.arange(-round(radius/step),round(radius/step)+1)*step
    z=len(shifts)//2
    states=np.arange(len(shifts))
    prev=np.full(len(shifts),-np.inf);prev[z]=0.
    end_limit=max(audio_duration,old[-1]+offset)
    backs=[]; evidence_indices=[]
    fixed=set(locks)|({n} if fixed_tail else set())
    for i in range(start,n):
        dur,events=templates[i]
        good=len(events)>=2 and len({p for p,k in events})>=2
        nominal=seed[i+1]-seed[i]
        limit=min(.40,max(.06,nominal*.18))
        # predecessor indices for each possible end; restrict per-measure stretch.
        steps=np.arange(-int(limit/step),int(limit/step)+1)
        pred=states[:,None]+steps[None,:]
        valid=(pred>=0)&(pred<len(shifts))
        pred=np.clip(pred,0,len(shifts)-1)
        a=seed[i]+shifts[pred]+offset
        b=seed[i+1]+shifts[:,None]+offset
        length=b-a
        pulse=240*meters[i][0]/meters[i][1]
        valid &= (length>=.12)&(pulse/np.maximum(length,.001)>25)&(pulse/np.maximum(length,.001)<480)
        valid &= (a>=0)&(b<=end_limit+1e-8)
        if i+1 in fixed:valid &= states[:,None]==z
        if not good:valid &= steps[None,:]==0
        evidence=score_bar(a,b,events,t,bands) if good else np.zeros_like(length)
        if good:evidence_indices.append(i)
        # Favor consistent durations and discourage unsupported drift.
        penalty=.14*np.abs(length-nominal)/max(limit,.001)+.015*np.abs(shifts[:,None])/radius
        values=np.where(valid,prev[pred]+evidence-penalty,-np.inf)
        best=np.argmax(values,axis=1)
        prev=values[states,best]
        backs.append(pred[states,best])
    if not np.isfinite(prev).any() or len(evidence_indices)<3:
        return list(times),{"reason":"Raw MIDI search found no safe path or insufficient drum evidence. Existing grid unchanged.","evidence_bars":len(evidence_indices)}
    j=int(np.argmax(prev));path=[j]
    for back in reversed(backs):
        j=int(back[j]);path.append(j)
    path.reverse()
    proposal=seed.copy();proposal[start:]+=shifts[path]
    proposal[:start+1]=old[:start+1]
    for i in fixed:proposal[i]=old[i]
    def scores(grid):
        return np.array([float(score_bar(grid[i]+offset,grid[i+1]+offset,templates[i][1],t,bands)) for i in evidence_indices])
    before,after=scores(old),scores(proposal)
    gain=float(np.mean(after-before))
    summary={"evidence_bars":len(evidence_indices),"before":round(float(before.mean()),3),
             "after":round(float(after.mean()),3),"gain":round(gain,3),"mode":"raw_midi_reseed",
             "source_seed_end_sec":round(float(seed[-1]+offset),3),
             "existing_end_sec":round(float(old[-1]+offset),3),
             "proposed_end_sec":round(float(proposal[-1]+offset),3),
             "max_seed_shift_ms":round(float(np.max(np.abs(seed-old)))*1000)}
    # Evaluate against existing chart, not seed. Require gains across the range
    # rather than allowing a few dramatic wins to mask many degraded bars.
    worse=int(np.sum(after<before-.12))
    summary["worse_evidence_bars"]=worse
    if gain<.035 or worse>len(before)*.20 or float(after.mean())<.25:
        return list(times),{**summary,"reason":"Raw-source reconstruction did not improve enough over the existing grid. No change made."}
    # If the search runs into its radius limit, don't present a truncated solution.
    if any(abs(shifts[k])>=radius-step for k in path):
        return list(times),{**summary,"reason":"Raw-source search reached its drift limit. Add a later lock and retry; no change made."}
    summary.update(changed_barlines=int(np.sum(np.abs(proposal-old)>.001)),
                   max_move_ms=round(float(np.max(np.abs(proposal-old)))*1000),
                   reason="Reconstructed from raw MIDI tempo and locked audio anchor. Onset agreement improved; verify by ear.")
    return proposal.tolist(),summary
