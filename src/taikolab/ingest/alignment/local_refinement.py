"""Bounded residual timing refinement, not a structural alignment solver.

A candidate may adjust an internal boundary by at most 30 ms. Require
class-aware one-to-one improvement and independent flux improvement,
retain exact anchors and reject global metric regression.
"""
from __future__ import annotations

from dataclasses import dataclass
from bisect import bisect_left, bisect_right
import numpy as np

from .matching import TimedEvent, match_ordered
from .intro_guard import _warp, _valid_knots

CLASSES = ("kick", "snare")


@dataclass(frozen=True)
class Evidence:
    expected: int
    actual: int
    hits35: int
    hits20: int
    error_ms: float
    p95_ms: float
    class35: tuple[int, int]
    class20: tuple[int, int]


def _events(hits):
    return sorted((TimedEvent(float(h.time_sec),h.drum_class) for h in hits
                   if h.drum_class in CLASSES),key=lambda h:h.time_sec)


def _evidence(expected, actual):
    broad=match_ordered(expected,actual,.035)
    tight=match_ordered(expected,actual,.020)
    residuals=[abs(x.residual_sec)*1000 for x in broad.matches]
    return Evidence(len(expected),len(actual),len(broad.matches),len(tight.matches),
                    float(np.mean(residuals)) if residuals else float("inf"),
                    float(np.percentile(residuals,95)) if residuals else float("inf"),
                    tuple(sum(m.event_class==c for m in broad.matches) for c in CLASSES),
                    tuple(sum(m.event_class==c for m in tight.matches) for c in CLASSES))


def _project(events,times):
    return [TimedEvent(float(t),h.event_class) for h,t in zip(events,times)]


def _warp_events(events,m,a):
    return _project(events,_warp([h.time_sec for h in events],m,a))


def _nonregress(new,old):
    return (new.hits35>=old.hits35 and new.hits20>=old.hits20
            and all(x>=y for x,y in zip(new.class35,old.class35))
            and all(x>=y for x,y in zip(new.class20,old.class20)))


def _flux_quality(expected,flux):
    """Mean class-band peak within ±10ms; outside audio receives no credit."""
    fps=float(flux["fps"])
    if not np.isfinite(fps) or fps<=0:
        raise ValueError("Invalid flux frame rate")
    values=[]
    for c,band in zip(CLASSES,("low","mid")):
        env=np.asarray(flux[band])
        if not env.size:
            raise ValueError("Empty flux")
        times=np.array([h.time_sec for h in expected if h.event_class==c])
        idx=np.round(times*fps).astype(int)
        peak=np.zeros(len(idx))
        for off in range(-max(1,round(.010*fps)),max(1,round(.010*fps))+1):
            j=idx+off
            valid=(j>=0)&(j<len(env))
            peak[valid]=np.maximum(peak[valid],env[j[valid]])
        values.extend(peak)
    return float(np.mean(values)) if values else 0.0


@dataclass(frozen=True)
class PolishResult:
    score_knots: np.ndarray
    audio_knots: np.ndarray
    changed: tuple[tuple[int,float], ...]
    before: Evidence | None
    after: Evidence | None
    reason: str


def polish_local_drift(m,a,bars,midi_hits,audio_hits,flux,*,protected_through=2):
    """Evaluate two-bar hinge candidates on the selected warp.

    No topology changes, no extra audio decode/ML, no leading/trailing
    boundary changes. Protected boundary indices are inclusive.
    """
    m=np.asarray(m,dtype=float); a=np.asarray(a,dtype=float)
    if len(bars)<5 or not _valid_knots(m,a):
        return PolishResult(m,a,(),None,None,"insufficient valid geometry")
    if flux is None:
        return PolishResult(m,a,(),None,None,"no independent onset flux")
    source=_events(midi_hits); actual=_events(audio_hits)
    if len(source)<12 or len(actual)<10:
        return PolishResult(m,a,(),None,None,"insufficient classified hits")
    edges=np.array([b[0] for b in bars]+[bars[-1][1]],dtype=float)
    if np.any(np.diff(edges)<=0) or any(abs(b[1]-c[0])>1e-6 for b,c in zip(bars,bars[1:])):
        return PolishResult(m,a,(),None,None,"nonmonotonic source bars")
    # Inserting existing piecewise-linear positions does not change the warp.
    km=np.unique(np.concatenate((m,edges)))
    ka=_warp(km,m,a)
    st=np.array([h.time_sec for h in source])
    at=[h.time_sec for h in actual]
    es=_warp(edges,km,ka)
    try:
        before=_evidence(_warp_events(source,km,ka),actual)
        candidates=[]
        # The last two source boundaries are protected, including the outro.
        for i in range(max(1,protected_through+1),len(bars)-1):
            lo,center,hi=edges[i-1:i+2]
            if min(es[i]-es[i-1],es[i+1]-es[i])<.30:
                continue
            s0,s1=np.searchsorted(st,[lo,hi],side="left")
            subset=source[s0:s1]
            if len(subset)<8:
                continue
            times=st[s0:s1]
            projected=_warp(times,km,ka)
            # Compare the same observed events for all candidates.
            r0=bisect_left(at,es[i-1]-.070)
            r1=bisect_right(at,es[i+1]+.070)
            reference=actual[r0:r1]
            baseline_events=_project(subset,projected)
            baseline=_evidence(baseline_events,reference)
            if baseline.hits35<max(5,int(.40*len(subset))):
                continue
            weight=np.where(times<=center,(times-lo)/(center-lo),(hi-times)/(hi-center))
            baseline_flux=_flux_quality(baseline_events,flux)
            if not np.isfinite(baseline_flux) or baseline_flux<.08:
                continue
            max_shift=min(.030,.035*(es[i]-es[i-1]),.035*(es[i+1]-es[i]))
            local=[]
            for delta in (-.030,-.020,-.010,.010,.020,.030):
                if abs(delta)>max_shift+1e-9:
                    continue
                shifted=_project(subset,projected+delta*weight)
                metric=_evidence(shifted,reference)
                if not _nonregress(metric,baseline):
                    continue
                gain=metric.hits20-baseline.hits20
                gain35=metric.hits35-baseline.hits35
                # A better nearest-hit count alone is insufficient. Need
                # tighter timing and a material reduction in residual.
                improvement=baseline.error_ms-metric.error_ms
                if not ((gain>=2 and improvement>=1.5)
                        or (gain35>=2 and gain>=1 and improvement>=1.0)):
                    continue
                f=_flux_quality(shifted,flux)
                if not np.isfinite(f) or f<baseline_flux+max(.005,.01*baseline_flux):
                    continue
                local.append((gain,gain35,improvement,f-baseline_flux,-abs(delta),delta))
            if local:
                candidates.append((max(local),i))
        # Non-overlapping two-bar spans; best supported candidates first.
        chosen=[]
        for rank,i in sorted(candidates,reverse=True):
            if any(abs(i-j)<2 for j,_ in chosen):
                continue
            chosen.append((i,rank[-1]))
            if len(chosen)>=max(1,min(32,len(bars)//5)):
                break
        if not chosen:
            return PolishResult(m,a,(),before,before,"no supported correction")
        result=ka.copy()
        for i,delta in chosen:
            lo,center,hi=edges[i-1:i+2]
            mask=(km>lo)&(km<hi)
            t=km[mask]
            w=np.where(t<=center,(t-lo)/(center-lo),(hi-t)/(hi-center))
            result[mask]+=delta*w
        if not _valid_knots(km,result):
            return PolishResult(m,a,(),before,before,"candidate not monotonic")
        after=_evidence(_warp_events(source,km,result),actual)
        if (not _nonregress(after,before) or after.error_ms>before.error_ms+.1
                or after.p95_ms>before.p95_ms+1.0):
            return PolishResult(m,a,(),before,before,"global evidence rejected correction")
        return PolishResult(km,result,tuple(sorted(chosen)),before,after,"accepted")
    except (ValueError,KeyError,TypeError,IndexError,OverflowError):
        return PolishResult(m,a,(),None,None,"invalid or over-budget matching evidence")


def class_audit(warped_hits,audio_hits,warped_bars):
    """Report independent class-aware recall/precision and unreliable windows.
    These assess detected transients, not independently annotated ground truth.
    """
    expected=_events(warped_hits); actual=_events(audio_hits)
    if not expected or not actual:
        return ("Class-aware audit: insufficient detected kick/snare evidence.",)
    try:
        e=_evidence(expected,actual)
        text=(f"Class-aware one-to-one: {100*e.hits20/e.expected:.1f}% recall ±20ms, "
              f"{100*e.hits35/e.expected:.1f}% recall ±35ms, "
              f"{100*e.hits35/e.actual:.1f}% precision ±35ms; "
              f"matched mean/p95 error {e.error_ms:.1f}/{e.p95_ms:.1f}ms "
              f"({e.hits35}/{e.expected} MIDI, {e.actual} audio).")
        counts = [sum(h.event_class==c for h in expected) for c in CLASSES]
        obs_counts = [sum(h.event_class==c for h in actual) for c in CLASSES]
        report=[text, "Per class ±35ms: "+", ".join(
            f"{c} {matched}/{n} MIDI, {observed} detected"
            for c,matched,n,observed in zip(CLASSES,e.class35,counts,obs_counts))]
        et=[h.time_sec for h in expected]; at=[h.time_sec for h in actual]
        low=[]; unknown=0
        for i in range(0,len(warped_bars),4):
            end=min(i+3,len(warped_bars)-1)
            s=warped_bars[i][0]; t=warped_bars[end][1]
            exp=expected[bisect_left(et,s):bisect_left(et,t)]
            obs=actual[bisect_left(at,s-.035):bisect_right(at,t+.035)]
            if len(exp)<6:
                unknown+=1
                continue
            match=match_ordered(exp,obs,.035)
            if len(match.matches)/len(exp)<.60:
                low.append(f"{i+1}-{end+1} ({len(match.matches)}/{len(exp)})")
        if low:
            report.append("Low one-to-one coverage, output bars (1-based): "+", ".join(low[:10])
                          +(f" (+{len(low)-10} more)" if len(low)>10 else ""))
        if unknown:
            report.append(f"{unknown} four-bar window(s) with insufficient MIDI drum evidence.")
        return tuple(report)
    except ValueError:
        return ("Class-aware audit unavailable: invalid or over-budget match evidence.",)
