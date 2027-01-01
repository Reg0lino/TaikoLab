"""Conservative protection for an unanchored opening before the first core drums.

All evidence operates in score/audio seconds. A silent or auxiliary-only
prefix is not permission to compress its measures. Phase alternatives are
accepted only with independent, class-aware, whole-song evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

CORE = frozenset(("kick", "snare", "tom", "crash"))
MATCH_CLASSES = ("kick", "snare")


def first_core_bar(bars, hits):
    first = min((h.time_sec for h in hits if h.drum_class in CORE), default=None)
    if first is None:
        return None
    return next((i for i, b in enumerate(bars) if b[0]-0.005 <= first < b[1]-0.005), None)


def _first_cluster(hits):
    times = sorted(set(float(h.time_sec) for h in hits if h.drum_class in MATCH_CLASSES))
    for i in range(len(times)-3):
        if times[i+3]-times[i] <= 1.8:
            return times[i]
    return None


def _count_ordered(expected, actual, tolerance=0.035):
    """Maximum cardinality, one-to-one ordered matches on a 1D tolerance."""
    i = j = count = 0
    while i < len(expected) and j < len(actual):
        if actual[j] < expected[i]-tolerance:
            j += 1
        elif actual[j] > expected[i]+tolerance:
            i += 1
        else:
            count += 1
            i += 1
            j += 1
    return count


def _class_arrays(hits):
    return {c: np.array(sorted(float(h.time_sec) for h in hits if h.drum_class == c))
            for c in MATCH_CLASSES}


def _warp(times, m, a):
    times = np.asarray(times, dtype=float)
    result = np.interp(times, m, a)
    left, right = times < m[0], times > m[-1]
    result[left] = a[0]+(times[left]-m[0])*(a[1]-a[0])/(m[1]-m[0])
    result[right] = a[-1]+(times[right]-m[-1])*(a[-1]-a[-2])/(m[-1]-m[-2])
    return result


def _valid_knots(m,a):
    return (len(m)==len(a) and len(m)>=2 and np.all(np.isfinite(m))
            and np.all(np.isfinite(a)) and np.all(np.diff(m)>0)
            and np.all(np.diff(a)>0))


@dataclass(frozen=True)
class IntroEvidence:
    entry_sec: float
    audio_entry_sec: float
    early_matches: int
    early_total: int
    global_matches: int
    global_total: int
    segment_matches: tuple[int, ...]
    segment_totals: tuple[int, ...]
    segment_tight: tuple[int, ...]


def _evidence(m, a, bars, midi_arrays, audio_arrays, audio_entry, first_bar):
    # Score the first four drum-bearing measures, then independent score thirds.
    start = bars[first_bar][0]
    stop = bars[min(len(bars)-1,first_bar+3)][1]
    entry = min(float(t[0]) for t in midi_arrays.values() if len(t))
    boundaries = np.linspace(start, bars[-1][1], 4)
    early_matches = early_total = total = matched = 0
    seg_matches = [0]*3
    seg_totals = [0]*3
    seg_tight = [0]*3
    for c in MATCH_CLASSES:
        t = midi_arrays[c]
        ref = audio_arrays[c]
        w = _warp(t,m,a)
        total += len(t)
        matched += _count_ordered(w,ref)
        sel = (t >= start-1e-5)&(t < stop-1e-5)
        early_total += int(sel.sum())
        early_matches += _count_ordered(w[sel],ref)
        for i in range(3):
            mask = (t >= boundaries[i]-1e-5) & ((t < boundaries[i+1]-1e-5) if i<2 else (t <= boundaries[i+1]+1e-5))
            seg_totals[i] += int(mask.sum())
            seg_matches[i] += _count_ordered(w[mask],ref)
            seg_tight[i] += _count_ordered(w[mask],ref,tolerance=0.015)
    return IntroEvidence(float(_warp([entry],m,a)[0]),audio_entry,early_matches,
                         early_total,matched,total,tuple(seg_matches),tuple(seg_totals),tuple(seg_tight))


def _credible(candidate, baseline):
    """Early entry must be independently supported without harming later thirds."""
    if candidate.early_total < 8 or candidate.early_matches < 6:
        return False
    if candidate.early_matches / candidate.early_total < 0.55:
        return False
    if abs(candidate.entry_sec-candidate.audio_entry_sec) > 0.15:
        return False
    if baseline.entry_sec-candidate.entry_sec < 0.25:
        return False
    if candidate.early_matches < baseline.early_matches-1:
        return False
    # Require a nearly non-inferior full-track class-aware result and reject
    # candidates whose aggregate disguises a worse independent song third.
    if candidate.global_matches < baseline.global_matches-max(1,int(0.005*baseline.global_total)):
        return False
    return (all(c >= b-max(1,int(0.02*n)) for c,b,n in
                zip(candidate.segment_matches,baseline.segment_matches,baseline.segment_totals))
            and all(c >= b-max(1,int(0.02*n)) for c,b,n in
                    zip(candidate.segment_tight,baseline.segment_tight,baseline.segment_totals)))


def choose_intro_candidate(m, candidates, bars, midi_hits, audio_hits):
    """Prefer a credible earlier entry among already-computed DP candidates.
    No extra full-song DP pass and no change for songs with core drums in bar 0.
    Return (audio knots, original solver score, changed).
    """
    best = max(candidates,key=lambda x:x[1])
    i = first_core_bar(bars,midi_hits)
    entry = _first_cluster(audio_hits)
    if i is None or i == 0 or entry is None or not _valid_knots(m,best[0]):
        return *best, False
    ma, aa = _class_arrays(midi_hits), _class_arrays(audio_hits)
    if not any(len(v) for v in ma.values()):
        return *best, False
    baseline = _evidence(m,best[0],bars,ma,aa,entry,i)
    eligible=[]
    for a,pct in candidates:
        if not _valid_knots(m,a):
            continue
        e = _evidence(m,a,bars,ma,aa,entry,i)
        if _credible(e,baseline):
            eligible.append((e.global_matches,e.early_matches,-abs(e.entry_sec-entry),a,pct))
    if not eligible:
        return *best, False
    _,_,_,a,pct=max(eligible,key=lambda x:x[:3])
    return a,pct,True


def read_prefix_flux(audio_path, seconds):
    """Small full-mix spectral-onset envelope, independent of drum isolation."""
    try:
        import soundfile as sf
        with sf.SoundFile(str(audio_path)) as stream:
            sr=stream.samplerate
            y=stream.read(min(stream.frames,int(sr*min(30.0,max(6.0,seconds)))),
                          dtype="float32",always_2d=True)
        # Limit cost at high sample rates; no resampling or ML dependencies.
        stride=max(1,int(sr)//24000)
        y=y[::stride]
        sr=sr/stride
        hop=max(1,round(sr*0.01))
        frame=2*hop
        if len(y)<frame*4:
            return None
        # Average channel magnitudes rather than summing potentially
        # phase-opposed stereo samples. Window timestamp is its center.
        frames=np.lib.stride_tricks.sliding_window_view(y,frame,axis=0)[::hop]
        mag=np.mean(np.abs(np.fft.rfft(frames*np.hanning(frame),axis=-1)),axis=1)
        log=np.log1p(mag)
        novelty=np.mean(np.maximum(0,np.diff(log,axis=0,prepend=log[:1])),axis=1)
        scale=float(np.percentile(novelty,95))
        if scale<=1e-8:
            return None
        return np.clip(novelty/scale,0,2),hop/sr,frame/(2*sr)
    except (OSError,RuntimeError,ValueError):
        return None


def _aux_score(times, feature):
    if feature is None or len(times)<6:
        return 0.0
    env,step,origin=feature
    indices=np.round((np.asarray(times)-origin)/step).astype(int)
    # Out-of-range source onsets receive zero rather than endpoint evidence.
    peaks=np.zeros(len(indices))
    for delta in range(-4,5):
        i=indices+delta
        valid=(i>=0)&(i<len(env))
        peaks[valid]=np.maximum(peaks[valid],env[i[valid]])
    return float(np.mean(peaks))


@dataclass(frozen=True)
class OpeningConstraint:
    prefix_index: int
    seed_sec: float
    max_start_sec: float | None
    evidence_score: float

    def allows(self, t):
        return bool(np.isfinite(t) and t >= -1e-8 and
                    (self.max_start_sec is None or t <= self.max_start_sec+1e-8))


def make_opening_constraint(bars, midi_hits, guide, feature):
    """Protect authored, nonempty pre-drum bars, even with weak audio evidence.

    A first detected kick/snare cluster is not a reliable opening anchor when
    the score contains scratches/samples or quiet instruments before it.
    """
    i = first_core_bar(bars,midi_hits)
    if i is None or i == 0:
        return None
    start = bars[0][0]
    prefix = bars[i][0]
    onsets = np.array(sorted(set(round(float(n[0]),4) for n in guide
                                 if start-1e-5 <= n[0] < prefix-1e-5)))
    if not len(onsets):
        return None
    # No audio proof: keep a nonnegative start, with a zero-based seed but
    # no guessed upper bound on a legitimate silent recording lead-in.
    seed=0.0
    ceiling=None
    score=0.0
    if feature is not None and len(onsets)>=6:
        env,step,origin=feature
        # Quiet opening scratches may be much weaker than the ensuing
        # drum entrance. Estimate an early local threshold independently
        # of the loud part, while rejecting near-zero numerical noise.
        early=env[:max(1,min(len(env),int((prefix-start)/step)))]
        threshold=max(0.05,min(0.45,float(np.percentile(early,90))*0.6))
        peaks=np.flatnonzero(env>=threshold)
        if len(peaks):
            first=float(peaks[0]*step+origin)
            nominal=max(0.0,first-(onsets[0]-start))
            # Only compare candidate starts in the vicinity of audible
            # activity at the recording opening, not a later drum groove.
            lo=max(0.0,nominal-0.15)
            hi=nominal+0.35
            candidates=[]
            for offset in np.arange(lo,hi+0.001,0.01):
                for rate in (0.94,1.0,1.06):
                    value=_aux_score(offset+(onsets-start)*rate,feature)
                    candidates.append((value,-abs(offset-nominal),float(offset)))
            if candidates:
                score,_,candidate=max(candidates)
                if score>=0.45:
                    seed=candidate
                    # Require evidence for the upper bound, but don't
                    # claim the envelope is a calibrated exact downbeat.
                    ceiling=hi+0.10
    return OpeningConstraint(i,seed,ceiling,score)


def opening_valid(m,a,bars,opening):
    if opening is None:
        return True
    m=np.asarray(m,dtype=float); a=np.asarray(a,dtype=float)
    if not _valid_knots(m,a) or not 0 < opening.prefix_index < len(bars):
        return False
    edges=np.array([b[0] for b in bars[:opening.prefix_index+1]])
    time=_warp(edges,m,a)
    rates=np.diff(time)/np.diff(edges)
    return (opening.allows(float(time[0]))
            and bool(np.all((rates>=0.84)&(rates<=1.18))))


def guard_intro(m, a, bars, midi_hits, audio_hits, auxiliary_onsets=(), prefix_flux=None, opening=None):
    """Evaluate an earlier phase and repair only unsupported prefix slopes.
    Never change the downstream warp just to make the prefix fit.
    """
    m=np.asarray(m,dtype=float)
    a=np.asarray(a,dtype=float)
    i=first_core_bar(bars,midi_hits)
    if i is None or i==0 or not _valid_knots(m,a):
        return m,a,()
    logs=[]
    prefix=float(bars[i][0])
    start=float(bars[0][0])
    if prefix-start < 0.25:
        return m,a,()
    # Expand the knot grid at the exact score downbeats in the prefix.
    expanded=np.unique(np.concatenate((m,[b[0] for b in bars[:i+1]])))
    warped=_warp(expanded,m,a)
    m,a=expanded,warped
    aux_times=np.array(sorted(set(t for t in auxiliary_onsets if start <= t < prefix)))
    entry=_first_cluster(audio_hits)
    ma,aa=_class_arrays(midi_hits),_class_arrays(audio_hits)
    if opening is not None and entry is not None and entry < 0.84*(prefix-start)-0.15:
        logs.append(f"first audio cluster {entry:.3f}s lies inside authored pre-drum opening; "
                    "not used as drum-entry anchor")
        entry=None
    if entry is not None and any(len(v) for v in ma.values()):
        baseline=_evidence(m,a,bars,ma,aa,entry,i)
        delta=entry-baseline.entry_sec
        logs.append(f"intro drum entry: source-warp {baseline.entry_sec:.3f}s, first audio cluster {entry:.3f}s")
        # Only test small earlier phase shifts, not arbitrary offsets. A
        # recording edit needs a structural candidate rather than translation.
        if -4.0 <= delta <= -0.25:
            eligible=[]
            for shift in np.arange(delta-0.05,delta+0.051,0.01):
                cand=a+float(shift)
                # A phase fix cannot discard a whole prefix.
                if _warp([start],m,cand)[0] < -0.08 or not opening_valid(m,cand,bars,opening):
                    continue
                e=_evidence(m,cand,bars,ma,aa,entry,i)
                if _credible(e,baseline):
                    eligible.append((e.global_matches,e.early_matches,_aux_score(_warp(aux_times,m,cand),prefix_flux),-abs(e.entry_sec-entry),float(shift),cand))
            if eligible:
                _,_,_,_,shift,a=max(eligible,key=lambda x:x[:4])
                logs.append(f"accepted earlier class-aware phase: {shift:+.3f}s")
            else:
                logs.append("earlier intro phase unresolved; kept downstream warp")
    prefix_edges=np.array([b[0] for b in bars[:i+1]],dtype=float)
    audio_edges=_warp(prefix_edges,m,a)
    slopes=np.diff(audio_edges)/np.diff(prefix_edges)
    # Estimate rate from the first few core-drum bars, not absolute BPM.
    after=np.array([b[0] for b in bars[i:min(len(bars),i+4)]]+
                   [bars[min(len(bars)-1,i+3)][1]],dtype=float)
    after_rate=float(np.median(np.diff(_warp(after,m,a))/np.diff(after)))
    rate=float(np.clip(after_rate,0.88,1.14))
    if np.any((slopes < 0.80*rate)|(slopes > 1.25*rate)):
        anchor=float(audio_edges[-1])
        projected=anchor-(prefix-start)*rate
        if projected >= -0.08 and (opening is None or opening.allows(projected)):
            # Prefer a nearby rate only if untuned full-mix onset evidence
            # is materially stronger. Never infer extreme tempo from it.
            if prefix_flux is not None and len(aux_times)>=6:
                base_score=_aux_score(anchor+(aux_times-prefix)*rate,prefix_flux)
                options=[(base_score,rate)]
                for trial in np.arange(max(0.88,rate-0.05),min(1.14,rate+0.05)+0.001,0.005):
                    trial_start=anchor-(prefix-start)*trial
                    if trial_start >= -0.08 and (opening is None or opening.allows(trial_start)):
                        options.append((_aux_score(anchor+(aux_times-prefix)*trial,prefix_flux),float(trial)))
                score,trial=max(options,key=lambda x:(x[0],-abs(x[1]-rate)))
                if score >= base_score+0.12 and score >= base_score*1.15:
                    rate=trial
                    projected=anchor-(prefix-start)*rate
                    logs.append("opening rate supported by auxiliary onset evidence")
            mask=m < prefix
            a=a.copy()
            a[mask]=anchor+(m[mask]-prefix)*rate
            logs.append(f"protected {i} opening measure(s), {slopes.min():.3f}-{slopes.max():.3f}x -> {rate:.3f}x; "
                        f"first grid {projected:.3f}s; drum-entry anchor unchanged")
        else:
            logs.append("opening compression unresolved: preserving full prefix would precede audio")
    aux_count=sum(start <= t < prefix for t in auxiliary_onsets)
    if aux_count:
        logs.append(f"{aux_count} auxiliary MIDI onsets retained before drums (alignment only)")
    return m,a,tuple(logs)


def missing_source_summary(artifact):
    used={i for b in artifact.output_bars for i in b.source_bar_ids}
    missing=sorted(set(range(len(artifact.source_bars)))-used)
    if not missing:
        return None
    missing_ids=set(missing)
    count=sum(e.bar_id in missing_ids for e in artifact.source_events)
    return (f"{len(missing)} raw MIDI measure(s) not represented in retained output "
            f"(1-based: {', '.join(str(i+1) for i in missing[:32])}"
            f"{' ...' if len(missing)>32 else ''}); {count} raw note-on events")
