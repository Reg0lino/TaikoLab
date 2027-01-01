"""Read-only musical phase alternatives on an already accepted MIDI warp.

This is NOT a repair or recording-version classifier. Each alternative
projects the same authored percussion events onto nearby compatible output
bars. The observed class-aware matches are evidence for review, not truth.
No audio decode, neural inference, new dependency, or geometry mutation.
"""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Sequence

from .matching import TimedEvent, match_ordered

CLASSES = ("kick", "snare")
WINDOW = 4
MAX_SHIFT = 8
MAX_WINDOWS = 256
MAX_EVENTS = 512


@dataclass(frozen=True)
class Evidence:
    expected: int
    observed: int
    matched35: int
    matched20: int

    @property
    def recall(self) -> float:
        return self.matched35 / self.expected if self.expected else 0.0

    @property
    def precision(self) -> float:
        return self.matched35 / self.observed if self.observed else 0.0

    @property
    def f35(self) -> float:
        n = self.expected + self.observed
        return 2 * self.matched35 / n if n else 0.0

    @property
    def f20(self) -> float:
        n = self.expected + self.observed
        return 2 * self.matched20 / n if n else 0.0

    @property
    def score(self) -> float:
        return .7 * self.f35 + .3 * self.f20


@dataclass(frozen=True)
class PhaseWindow:
    start: int                 # zero-based retained output index
    end: int                   # exclusive
    status: Literal["supported", "low_evidence", "ambiguous", "alternative", "weak", "unsearchable"]
    baseline: Evidence | None = None
    shift: int = 0             # output bars, MIDI events projected earlier (-) / later (+)
    candidate: Evidence | None = None
    runner_up_margin: float = 0.0
    half_gains: tuple[float, float] = (0.0, 0.0)
    alternatives_tested: int = 0


@dataclass(frozen=True)
class PhaseRun:
    start: int
    end: int
    shift: int
    windows: int


@dataclass(frozen=True)
class PhaseAudit:
    windows: tuple[PhaseWindow, ...]
    runs: tuple[PhaseRun, ...]
    total_windows: int
    reason: str = ""
    algorithm_version: Literal[1] = 1


def _events(hits):
    return sorted((TimedEvent(float(h.time_sec), h.drum_class) for h in hits
                   if h.drum_class in CLASSES and isfinite(float(h.time_sec))),
                  key=lambda h: h.time_sec)


def _snap_rounded_score_hits(events, bars):
    # DrumHit timestamps were rounded to 0.1ms by the importer. Prevent
    # an authored downbeat being assigned to the previous output measure
    # solely due to that rounding. Never snap observed audio hits.
    edges = sorted({b[0] for b in bars} | {b[1] for b in bars})
    result = []
    for h in events:
        i = bisect_left(edges, h.time_sec)
        near = edges[max(0,i-1):min(len(edges),i+1)]
        t = min(near,key=lambda x: abs(x-h.time_sec)) if near else h.time_sec
        result.append(TimedEvent(t if abs(t-h.time_sec) <= .000051 else h.time_sec,
                                 h.event_class))
    return sorted(result,key=lambda h:h.time_sec)


def _slice(events, times, start, end):
    return events[bisect_left(times, start):bisect_left(times, end)]


def _measure_evidence(expected, observed):
    if len(expected) > MAX_EVENTS or len(observed) > MAX_EVENTS:
        raise ValueError("Phase window event budget exceeded")
    broad = match_ordered(expected, observed, .035, max_candidate_pairs=16000)
    tight = match_ordered(expected, observed, .020, max_candidate_pairs=16000)
    return Evidence(len(expected), len(observed), len(broad.matches), len(tight.matches))


def _valid_window(bars, ids, start):
    if start < 0 or start + WINDOW > len(bars):
        return False
    span = bars[start:start+WINDOW]
    for j, b in enumerate(span):
        # Production spans carry unclipped start and duration in fields 5/6.
        if (len(b) < 7 or not all(isfinite(float(x)) for x in b)
                or b[1] - b[0] < .30 or b[3] <= 0 or b[4] <= 0
                or abs(b[0] - b[5]) > .001
                or abs(b[1] - (b[5] + b[6])) > .001):
            return False
        if j and (abs(span[j-1][1] - b[0]) > .001
                  or ids[start+j] != ids[start+j-1]+1):
            return False
    return True


def _compatible(bars, ids, start, target):
    if not _valid_window(bars, ids, target):
        return False
    for j in range(WINDOW):
        a, b = bars[start+j], bars[target+j]
        if (a[3:5] != b[3:5] or ids[target+j]-ids[start+j] != target-start
                or not .75 <= (b[1]-b[0])/(a[1]-a[0]) <= 1.33):
            return False
    return True


def _project(parts, bars, start, target):
    """Keep each event's fractional position in its own accepted measure."""
    result = []
    for j, events in enumerate(parts):
        a, b = bars[start+j], bars[target+j]
        ratio = (b[1]-b[0])/(a[1]-a[0])
        result.append([TimedEvent(b[0]+(h.time_sec-a[0])*ratio, h.event_class)
                       for h in events])
    return result


def _grade(parts, bars, target, actual, atimes):
    # Compare within the same half-open audio intervals for every candidate.
    # In particular, an observation cannot be counted on both sides of a split.
    exp1, exp2 = parts[0]+parts[1], parts[2]+parts[3]
    obs1 = _slice(actual, atimes, bars[target][0], bars[target+2][0])
    obs2 = _slice(actual, atimes, bars[target+2][0], bars[target+3][1])
    e1, e2 = _measure_evidence(exp1, obs1), _measure_evidence(exp2, obs2)
    return (Evidence(e1.expected+e2.expected, e1.observed+e2.observed,
                     e1.matched35+e2.matched35, e1.matched20+e2.matched20),
            (e1, e2))


def _window(bars, ids, start, expected, etimes, actual, atimes):
    end = start + WINDOW
    if not _valid_window(bars, ids, start):
        return PhaseWindow(start, end, "unsearchable")
    parts = [_slice(expected, etimes, bars[i][0], bars[i][1])
             for i in range(start, end)]
    all_events = [h for part in parts for h in part]
    if (len(all_events) < 12 or len(parts[0]+parts[1]) < 5
            or len(parts[2]+parts[3]) < 5
            or any(sum(h.event_class == c for h in all_events) < 2 for c in CLASSES)):
        return PhaseWindow(start, end, "low_evidence")
    baseline, base_halves = _grade(parts, bars, start, actual, atimes)
    candidates = []
    for shift in range(-MAX_SHIFT, MAX_SHIFT+1):
        if not shift or not _compatible(bars, ids, start, start+shift):
            continue
        try:
            ev, halves = _grade(_project(parts, bars, start, start+shift),
                                bars, start+shift, actual, atimes)
        except ValueError:
            continue
        if ev.observed < 8 or any(h.observed < 4 for h in halves):
            continue
        candidates.append((ev, halves, shift))
    if not candidates:
        return PhaseWindow(start, end, "unsearchable", baseline)
    candidates.sort(key=lambda c: (-c[0].score, abs(c[2]), c[2]))
    candidate, halves, shift = candidates[0]
    margin = candidate.score - max(baseline.score,
                                   candidates[1][0].score if len(candidates)>1 else 0.0)
    gains = tuple(h.score-b.score for h, b in zip(halves, base_halves))
    gain = candidate.score-baseline.score
    plausible = candidate.score >= .55 and candidate.recall >= .60 and candidate.precision >= .45
    # A single lucky fill or repeated punk groove is insufficient.
    if (plausible and gain >= .12 and margin >= .055
            and min(gains) >= .04 and min(h.recall for h in halves) >= .50):
        status = "alternative"
    elif plausible and (abs(gain) <= .055 or (gain >= .12 and margin < .055)):
        status = "ambiguous"
    elif baseline.observed < 8:
        status = "low_evidence"
    elif baseline.score >= .55 and baseline.recall >= .60:
        status = "supported"
    else:
        status = "weak"
    return PhaseWindow(start, end, status, baseline, shift, candidate, margin,
                       gains, len(candidates))


def _runs(windows):
    runs = []
    current = []
    for w in windows:
        if (w.status != "alternative" or
                (current and (current[-1].end != w.start or current[-1].shift != w.shift))):
            if len(current) >= 2:
                runs.append(PhaseRun(current[0].start, current[-1].end,
                                     current[0].shift, len(current)))
            current = []
        if w.status == "alternative":
            current.append(w)
    if len(current) >= 2:
        runs.append(PhaseRun(current[0].start, current[-1].end,
                             current[0].shift, len(current)))
    return tuple(runs)


def audit_phases(warped_bars: Sequence, kept_solver_indices: Sequence[int],
                 warped_hits, audio_hits) -> PhaseAudit:
    """Bounded exhaustive whole-bar phase screen; immutable inputs.

    Four non-overlapping measures per window; compare ±1..8 measures.
    Windows with clipped/gapped/reordered source geometry are not searched.
    """
    bars = tuple(tuple(b) for b in warped_bars)
    ids = tuple(kept_solver_indices)
    n = len(bars)//WINDOW
    if len(ids) != len(bars) or any(y <= x for x, y in zip(ids, ids[1:])):
        return PhaseAudit((), (), n, "invalid retained solver identities")
    if (len(bars) < 2*WINDOW or any(len(b) < 7 or not all(isfinite(float(x)) for x in b) for b in bars)
            or any(y[0] < x[1]-.001 for x, y in zip(bars, bars[1:]))):
        return PhaseAudit((), (), n, "insufficient or invalid output geometry")
    expected, actual = _snap_rounded_score_hits(_events(warped_hits), bars), _events(audio_hits)
    if len(expected) < 12 or len(actual) < 8:
        return PhaseAudit((), (), n, "insufficient classified drum evidence")
    et, at = [h.time_sec for h in expected], [h.time_sec for h in actual]
    stride = max(1, (n+MAX_WINDOWS-1)//MAX_WINDOWS)
    windows = []
    for i in range(0, n, stride):
        start = i*WINDOW
        try:
            windows.append(_window(bars, ids, start, expected, et, actual, at))
        except (ValueError, OverflowError):
            windows.append(PhaseWindow(start, start+WINDOW, "unsearchable"))
    return PhaseAudit(tuple(windows), _runs(windows), n)


def summarize(report: PhaseAudit) -> tuple[str, ...]:
    if report.reason:
        return ("Phase audit unavailable: "+report.reason+".",)
    counts = {s: sum(w.status == s for w in report.windows) for s in
              ("supported", "ambiguous", "alternative", "weak", "low_evidence", "unsearchable")}
    lines = [
        "Phase audit (read-only, +/-8 output bars): "
        + f"{len(report.windows)}/{report.total_windows} four-bar windows; "
        + ", ".join(f"{n} {s.replace('_',' ')}" for s, n in counts.items())
        + ". Detected percussion is not ground truth."
    ]
    for run in report.runs[:8]:
        lines.append(f"Sustained phase review: output bars {run.start+1}-{run.end} "
                     f"match audio at {run.shift:+d} bars ({run.windows} adjacent windows). "
                     "Possible phase/version mismatch; no correction applied.")
    alternatives = [w for w in report.windows if w.status == "alternative"]
    for w in alternatives[:12]:
        lines.append(f"Phase candidate output bars {w.start+1}-{w.end} -> "
                     f"{w.start+w.shift+1}-{w.end+w.shift} ({w.shift:+d} bars): "
                     f"one-to-one score {w.baseline.score:.2f}->{w.candidate.score:.2f}, "
                     f"+/-35ms recall {w.baseline.recall:.0%}->{w.candidate.recall:.0%}, "
                     f"margin {w.runner_up_margin:.2f}. Review only.")
    if len(alternatives) > 12:
        lines.append(f"{len(alternatives)-12} additional candidate windows not printed.")
    if not alternatives:
        lines.append("No uniquely supported whole-bar alternative found; this is not proof of correct alignment.")
    return tuple(lines)
