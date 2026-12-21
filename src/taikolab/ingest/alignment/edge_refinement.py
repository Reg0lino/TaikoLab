"""Experimental pitch/onset-guided edge refinement.

Search bounded continuous warps at the two ends independently. The interior
is fixed, and a candidate needs held-out attack evidence, unique improvement
and non-regressing classified percussion. No MusicXML dependency.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

from .intro_guard import _warp, _valid_knots, _count_ordered, opening_valid

MAX_SHIFT = 2.5
MAX_WINDOW_SEC = 32.0


@dataclass(frozen=True)
class Features:
    origin: float
    step: float
    onset: np.ndarray
    chroma: np.ndarray  # 12 x frames; normalized maximum per frame
    bands: np.ndarray | None = None  # separate low/mid/high spectral flux


def read_features(path, start, end):
    """Decode only the requested strip of PCM and derive complementary features."""
    import librosa
    sr = 22050
    hop = 220
    if end <= start + 1:
        raise ValueError("Insufficient edge audio")
    y, _ = librosa.load(str(path), sr=sr, mono=True, offset=start, duration=end-start)
    if len(y) < sr or np.max(np.abs(y)) < 1e-5:
        raise ValueError("Silent or empty edge audio")
    # Short spectral flux for attack timing, longer chroma for identity.
    attack = np.abs(librosa.stft(y, n_fft=1024, hop_length=hop, center=True))
    log = np.log1p(attack)
    flux = np.maximum(0, np.diff(log, axis=1, prepend=log[:, :1]))
    env = np.mean(flux, axis=0)
    hz = np.arange(flux.shape[0]) * sr / 1024
    bands = []
    for low, high in ((45, 300), (300, 2200), (2200, 8000)):
        band = flux[(hz >= low) & (hz < high)].mean(axis=0)
        scale = np.percentile(band, 95)
        bands.append(np.clip(band / scale, 0, 1) if scale > 1e-9 else np.zeros_like(band))
    scale = np.percentile(env, 95)
    if scale <= 1e-9:
        raise ValueError("No detectable attack evidence")
    env = np.clip(env/scale,0,1)
    chroma = librosa.feature.chroma_stft(y=y,sr=sr,n_fft=4096,hop_length=hop,norm=np.inf)
    length = min(len(env),chroma.shape[1])
    return Features(start,hop/sr,env[:length],chroma[:,:length],np.asarray(bands)[:,:length])


def pitched_attacks(guide, lo, hi):
    """One vote per distinct attack, regardless of chord/track duplication."""
    grouped = {}
    for start, stop, note, drum in guide:
        if not drum and lo <= start < hi and stop-start >= .035:
            key = round(float(start),3)
            grouped.setdefault(key,set()).add(int(note)%12)
    times = np.array(sorted(grouped),dtype=float)
    weights = np.zeros((len(times),12),dtype=float)
    for i,t in enumerate(times):
        notes=grouped[t]
        for p in notes:
            weights[i,p]=1/len(notes)
    return times,weights


def _sample(feature, times, weights):
    """Attack peak in ±20 ms; pitch identity in sustained audio after attack."""
    x=np.asarray(times,dtype=float)
    f=np.asarray(feature.onset)
    c=np.asarray(feature.chroma)
    if feature.step<=0 or f.size<3 or c.shape!=(12,len(f)):
        raise ValueError("Invalid edge feature arrays")
    i=np.rint((x-feature.origin)/feature.step).astype(int)
    hit=np.zeros(len(x))
    for d in range(-max(1,round(.020/feature.step)),max(1,round(.020/feature.step))+1):
        j=i+d
        valid=(j>=0)&(j<len(f))
        hit[valid]=np.maximum(hit[valid],f[j[valid]])
    identity=np.zeros(len(x))
    # Two sustain samples provide a less onset-sensitive chord test.
    for lag in (.050,.100):
        j=np.rint((x+lag-feature.origin)/feature.step).astype(int)
        valid=(j>=0)&(j<len(f))
        identity[valid]+=np.sum(c[:,j[valid]].T*weights[valid],axis=1)*.5
    return hit,identity


def _weights(times, lo, hi, edge):
    portion=np.clip((np.asarray(times)-lo)/(hi-lo),0,1)
    if edge=="tail":
        portion=1-portion
    # Full displacement over outer third, taper to exact inner anchor.
    w=np.minimum(1.,(1-portion)*1.5)
    if edge=="intro":
        w=np.where(np.asarray(times)>=hi,0.,w)
    else:
        w=np.where(np.asarray(times)<=lo,0.,w)
    return w


@dataclass(frozen=True)
class EdgeChoice:
    delta: float
    reason: str
    attack_gain: float = 0.
    pitch_gain: float = 0.
    runner_gap: float = 0.


def _band_hits(feature, times):
    """Separate spectral regions; do not multiply votes for a chord."""
    bands = np.asarray(feature.bands, dtype=float)
    if bands.ndim != 2 or bands.shape != (3, len(feature.onset)):
        raise ValueError("Invalid multiband features")
    i = np.rint((np.asarray(times)-feature.origin)/feature.step).astype(int)
    result = np.zeros((len(i), 3))
    n = max(1, round(.020/feature.step))
    for d in range(-n, n+1):
        j = i+d
        ok = (j >= 0) & (j < bands.shape[1])
        result[ok] = np.maximum(result[ok], bands[:, j[ok]].T)
    return result


def chord_states(weights):
    """Count complete pitch-class sets, not the first maximum of a chord."""
    return len({tuple(np.flatnonzero(row > 0)) for row in weights if np.any(row > 0)})


def choose_shift(times, weights, m,a,lo,hi,edge,feature, admissible=lambda d:True):
    """Interleave held-out events; reject repeating/ambiguous shift hypotheses."""
    if len(times)<16:
        return EdgeChoice(0.,"insufficient attacks")
    if feature.step <= 0:
        return EdgeChoice(0., "invalid feature step")
    projected=_warp(times,m,a)
    w=_weights(times,lo,hi,edge)
    # Exclude attacks virtually pinned to the unchanged interior.
    use=w>=.25
    projected,weights,w=projected[use],weights[use],w[use]
    if len(w)<16:
        return EdgeChoice(0.,"insufficient moving attacks")
    states = chord_states(weights)
    # Repetitive riffs do not supply independent pitch-change evidence.
    # In this case require agreement in two separate spectral regions,
    # with one held-out block for each nearby training block.
    fallback = states < 3
    if fallback and feature.bands is None:
        return EdgeChoice(0., f"insufficient harmonic diversity ({states} chord states); no multiband evidence")
    train = (np.arange(len(w))//4)%2==0 if fallback else np.arange(len(w))%2==0
    test=~train
    if min(train.sum(),test.sum()) < 6:
        return EdgeChoice(0., "insufficient held-out attacks")
    def metrics(d):
        shifted = projected+d*w
        if not fallback:
            h,p=_sample(feature,shifted,weights)
        else:
            hits = _band_hits(feature, shifted)
            # Middle of three band strengths requires at least two bands.
            # Single-band pulses cannot dominate the median.
            h = np.median(hits, axis=1)
            p = np.mean(hits, axis=1)
        return np.array([h[train].mean(),p[train].mean(),h[test].mean(),p[test].mean()])
    base=metrics(0.)
    def rank(v):
        return .65*v[0]+.35*v[1]
    candidates=[]
    for delta in np.arange(-MAX_SHIFT,MAX_SHIFT+.001,.025):
        d=round(float(delta),4)
        if abs(d)<.025 or not admissible(d):
            continue
        v=metrics(d)
        candidates.append((rank(v),d,v))
    if not candidates:
        return EdgeChoice(0., f"no admissible edge candidates ({states} chord states, {len(w)} moving attacks)")
    best=max(candidates,key=lambda x:(x[0],-abs(x[1])))
    # Sub-frame search around the best training result only.
    for d in np.arange(best[1]-.02,best[1]+.021,.005):
        d=round(float(d),4)
        if abs(d)>MAX_SHIFT or abs(d)<.025 or not admissible(d):
            continue
        v=metrics(d)
        candidates.append((rank(v),d,v))
    score,d,v=max(candidates,key=lambda x:(x[0],-abs(x[1])))
    runner=max((r for r,other,_ in candidates if abs(other-d)>.16),default=rank(base))
    gap=score-max(runner,rank(base))
    gains=v-base
    mode = "multiband" if fallback else "chroma"
    detail=(f"{mode}, {states} chord states, {len(w)} attacks, trial {d:+.3f}s, "
            f"held-out attack {gains[2]:+.3f}, corroboration {gains[3]:+.3f}, margin {gap:.3f}")
    # Chroma and onset gains must corroborate on untouched attacks. In a
    # repeated riff, an almost-equivalent phase must never be forced.
    if gap < (.055 if fallback else .025):
        return EdgeChoice(0.,"ambiguous: "+detail)
    if min(gains[0],gains[2]) < (.12 if fallback else .06) or min(gains[1],gains[3]) < (.09 if fallback else .025):
        return EdgeChoice(0.,"insufficient independent improvement: "+detail)
    if fallback:
        # Cross-check each train/test block in individually measured bands,
        # instead of treating two averages of the same flux as independent.
        before = _band_hits(feature, projected)
        after = _band_hits(feature, projected+d*w)
        improves = np.minimum((after-before)[train].mean(axis=0),
                              (after-before)[test].mean(axis=0))
        if np.sum(improves >= .08) < 2:
            return EdgeChoice(0., "spectral bands disagree: "+detail)
    return EdgeChoice(d,"accepted "+detail,float(gains[2]),float(gains[3]),float(gap))


def candidate_knots(m,a,lo,hi,edge,delta):
    plateau=lo+(hi-lo)/3 if edge=="intro" else hi-(hi-lo)/3
    km=np.unique(np.concatenate((m,[lo,hi,plateau])))
    ka=_warp(km,m,a)+delta*_weights(km,lo,hi,edge)
    return km,ka


def _drums_nonregress(m,a,cm,ca,hits,actual,lo,hi):
    for c in ("kick","snare"):
        src=np.array(sorted(h.time_sec for h in hits if h.drum_class==c and lo<=h.time_sec<hi))
        if not len(src):
            continue
        ref=np.array(sorted(h.time_sec for h in actual if h.drum_class==c))
        b=_warp(src,m,a)
        n=_warp(src,cm,ca)
        for tolerance in (.035,.020):
            if _count_ordered(n,ref,tolerance)<_count_ordered(b,ref,tolerance):
                return False
    return True


def refine_edges(audio_path,m,a,bars,guide,midi_hits,audio_hits,duration,opening=None,reader=read_features):
    """Try a local edge warp; leave the accepted middle exactly unchanged.

    Bound each trial by original bar slopes and the existing authored intro
    constraint. Never displace previously in-range playable attacks outside
    the recording. Manual-offset imports bypass this caller.
    """
    m=np.asarray(m,float); a=np.asarray(a,float)
    if len(bars)<16 or not _valid_knots(m,a):
        return m,a,("Edge refinement skipped: insufficient geometry.",)
    edges=np.array([b[0] for b in bars]+[bars[-1][1]],float)
    if np.any(np.diff(edges)<=0):
        return m,a,("Edge refinement skipped: nonmonotonic bars.",)
    sounding=np.array(sorted({float(n[0]) for n in guide if n[0]>=0}),dtype=float)
    if not len(sounding):
        return m,a,("Edge refinement skipped: no sounding score events.",)
    active_end=min(edges[-1],max(sounding)+2.)
    end_index=min(len(bars),int(np.searchsorted(edges,active_end,side="left")))
    # Keep at least a four-bar fixed interior between the independently
    # refined edges. Use longer intro windows when an authored prefix exists.
    head_index=min(max(12,opening.prefix_index if opening else 12),
                   max(1,(end_index-4)//2))
    tail_index=max(head_index+4,end_index-12)
    if tail_index>=end_index:
        return m,a,("Edge refinement skipped: no independent tail.",)
    windows=(("intro",float(edges[0]),float(edges[head_index])),
             ("tail",float(edges[tail_index]),float(edges[end_index])))
    # A late score attack gap is a candidate boundary, not proof of an
    # audio pause. If the wide tail fails, work backward from the last
    # phrase with a fixed anchor at the score bar preceding that gap.
    tail_lo, tail_hi = windows[1][1:]
    tail_attacks = sounding[(sounding >= tail_lo) & (sounding < tail_hi)]
    gap_windows = []
    if len(tail_attacks) >= 24:
        intervals = np.diff(tail_attacks)
        threshold = max(.45, 3 * float(np.median(intervals)))
        for i in range(len(intervals)-16, 2, -1):
            if intervals[i] < threshold:
                continue
            # Use the bar boundary at/before the following phrase;
            # do not stretch the earlier song.
            anchor_index = int(np.searchsorted(edges, tail_attacks[i+1], side="right")-1)
            anchor = float(edges[anchor_index])
            if tail_lo + .8 < anchor < tail_hi - 2:
                gap_windows.append(("tail",anchor,tail_hi))
                break
    logs=[]
    accepted_edges = set()
    for window_index,(edge,lo,hi) in enumerate(windows+tuple(gap_windows)):
        if edge in accepted_edges:
            continue
        label = edge if window_index < 2 else "tail phrase"
        if window_index >= 2:
            logs.append(f"Edge tail phrase: retry after score attack gap, MIDI {lo:.2f}–{hi:.2f}s.")
        if hi-lo>MAX_WINDOW_SEC:
            logs.append(f"Edge {label}: skipped long window ({hi-lo:.1f}s).")
            continue
        t,weights=pitched_attacks(guide,lo,hi)
        if len(t)<16 and edge == "tail":
            t = np.array(sorted({round(float(h.time_sec), 3) for h in midi_hits
                                 if lo <= h.time_sec < hi and h.drum_class in ("kick","snare","tom","crash")}))
            weights = np.zeros((len(t),12))
        if len(t)<16:
            logs.append(f"Edge {label}: insufficient score attacks ({len(t)}).")
            continue
        old_edges=_warp(edges,m,a)
        active=sounding[(sounding>=lo)&(sounding<hi)]
        old_active=_warp(active,m,a)
        def geometry(delta):
            cm,ca=candidate_knots(m,a,lo,hi,edge,delta)
            if not _valid_knots(cm,ca):
                return False
            trial_edges=_warp(edges,cm,ca)
            relative=np.diff(trial_edges)/np.diff(old_edges)
            if np.any(relative<.78) or np.any(relative>1.22):
                return False
            if trial_edges[0]<min(0.,old_edges[0])-1e-7:
                return False
            if opening is not None and not opening_valid(cm,ca,bars,opening):
                return False
            corrected=_warp(active,cm,ca)
            in_range=(old_active>=0)&(old_active<=duration)
            if np.any((corrected[in_range]<0)|(corrected[in_range]>duration)):
                return False
            return True
        projected=_warp([lo,hi],m,a)
        start=max(0.,float(projected[0])-MAX_SHIFT-.2)
        end=min(duration,float(projected[1])+MAX_SHIFT+.3)
        try:
            feature=reader(audio_path,start,end)
            choice=choose_shift(t,weights,m,a,lo,hi,edge,feature,geometry)
        except (OSError,RuntimeError,ValueError,ImportError,ArithmeticError) as exc:
            logs.append(f"Edge {label}: unavailable ({exc}).")
            continue
        if not choice.delta:
            logs.append(f"Edge {label}: unchanged ({choice.reason}).")
            continue
        cm,ca=candidate_knots(m,a,lo,hi,edge,choice.delta)
        # Check all classified drum hits in the affected region with one-to-one
        # matching. This is a veto, not a score used to hunt another phase.
        if not _drums_nonregress(m,a,cm,ca,midi_hits,audio_hits,lo,hi):
            logs.append(f"Edge {label}: rejected {choice.reason}; drum evidence regressed.")
            continue
        m,a=cm,ca
        accepted_edges.add(edge)
        logs.append(f"Edge {label}: {choice.reason}; interior fixed.")
    return m,a,tuple(logs)
