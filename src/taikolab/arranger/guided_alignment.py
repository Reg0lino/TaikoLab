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


def guided_preview(analysis, overrides, chart, source_index, audio_path):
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
    if len(first)-start > 600:
        raise ValueError("Guided repair currently supports up to 600 measures after the anchor.")
    times = [m.start_sec for m in first]+[first[-1].end_sec]
    templates = source_templates(analysis,mapping,len(first))
    t,bands,duration = audio_evidence(audio_path)
    result, summary = propose(times, templates, [(m.numerator,m.denominator) for m in first],
        start, locks, t,bands,duration, (overrides.global_offset_ms or 0)/1000,
        fixed_tail=overrides.trim_end_sec is not None)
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
