"""Source-aware, bounded pin repair. The existing solver remains the legacy route."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from typing import Mapping, Sequence

import numpy as np

from .artifact import AlignmentArtifact


@dataclass(frozen=True)
class PinEvent:
    source_id: tuple[int, int]
    fraction: float  # fraction of nominal score TIME, preserves intra-bar tempo
    drum_class: str


@dataclass(frozen=True)
class PinTemplate:
    source_duration: float
    meter: tuple[int, int]
    events: tuple[PinEvent, ...]


def verify_pin_grid(artifact, base_slots, meters, count, start, end):
    """Require verified raw geometry for every bar through the requested span.

    Current dragged timestamps are not used to infer identity. A reconstructed,
    merged, inserted or meter-modified base grid is not a safe correspondence.
    """
    if not 0 <= start < end <= count or len(meters) != count:
        raise ValueError("Invalid pin grid topology")
    if count > len(base_slots) or count > len(artifact.output_bars):
        raise ValueError("Chart has bars not represented by source alignment")
    for i in range(count):
        slot, bar = base_slots[i], artifact.output_bars[i]
        if (slot.measure_idx != i
                or abs(slot.start_sec - bar.audio_start_sec) > 0.001
                or (start <= i < end and abs(slot.end_sec - bar.audio_end_sec) > 0.001)
                or (slot.numerator, slot.denominator) != (bar.numerator, bar.denominator)
                or tuple(meters[i]) != (bar.numerator, bar.denominator)):
            raise ValueError("Current chart grid does not correspond to the captured MIDI measures")


def build_pin_templates(
    artifact: AlignmentArtifact, start: int, end: int,
    drum_map: Mapping[int, str], aux_keywords: Sequence[str],
) -> tuple[PinTemplate, ...]:
    if not 0 <= start < end <= len(artifact.output_bars):
        raise ValueError("Invalid source pin range")
    # Event coordinates come from raw MIDI ticks and its exact tempo map.
    # Legacy split points are in score seconds, not necessarily integer ticks.
    tempos = artifact.source_tempos
    tempo_ticks = [p.tick for p in tempos]
    events_by_bar: dict[int, list[tuple[float, PinEvent]]] = {}
    seen: dict[str, float] = {}
    for e in sorted(artifact.source_events, key=lambda e: (e.tick, e.track_index, e.message_index)):
        if e.channel != 9 or any(k in artifact.track_names[e.track_index].lower() for k in aux_keywords):
            continue
        cls = drum_map.get(e.pitch, "unknown")
        if cls not in ("kick", "snare", "tom", "crash"):
            continue
        p = tempos[bisect_right(tempo_ticks, e.tick) - 1]
        t = float((Fraction(p.elapsed_microseconds) +
                   Fraction((e.tick - p.tick) * p.microseconds_per_quarter,
                            artifact.ticks_per_quarter)) / 1_000_000)
        # Mirror the legacy drum filter without changing raw event identities.
        if cls in seen and t - seen[cls] < 0.015:
            continue
        seen[cls] = t
        events_by_bar.setdefault(e.bar_id, []).append((t, PinEvent(
            (e.track_index, e.message_index), 0.0, cls,
        )))
    templates = []
    for b in artifact.output_bars[start:end]:
        if (b.lineage != "contained" or len(b.source_bar_ids) != 1
                or abs(b.audio_start_sec - b.full_audio_start_sec) > 1e-7
                or abs(b.audio_end_sec - b.full_audio_end_sec) > 1e-7):
            raise ValueError("Pinned range contains an ambiguous, padded or clipped source measure")
        raw = artifact.source_bars[b.source_bar_ids[0]]
        if (raw.numerator, raw.denominator) != (b.numerator, b.denominator):
            raise ValueError("Pinned range has conflicting source/output meter")
        dur = b.source_end_sec - b.source_start_sec
        bar_events = []
        for t, event in events_by_bar.get(raw.bar_id, ()):
            if b.source_start_sec - 1e-9 <= t < b.source_end_sec - 1e-9:
                bar_events.append(PinEvent(event.source_id, max(0.0, (t-b.source_start_sec)/dur),
                                           event.drum_class))
        templates.append(PinTemplate(dur, (b.numerator, b.denominator), tuple(bar_events)))
    return tuple(templates)


def _evidence(template, left, duration, flux, offset_sec):
    total = np.zeros(np.broadcast_shapes(np.shape(left), np.shape(duration)), dtype=float)
    if not template.events:
        return total
    weight_sum = 0.0
    fps = float(flux["fps"])
    for event in template.events:
        weight = {"kick": 1.0, "snare": 1.2, "tom": 0.9, "crash": 2.5}[event.drum_class]
        values = flux["low"] if event.drum_class == "kick" else flux["mid"]
        # Interpolation avoids changing feature samples at rounding boundaries.
        positions = (left + duration * event.fraction + offset_sec) * fps
        indices = np.floor(positions).astype(np.int64)
        valid = (positions >= 0) & (positions <= len(values)-1)
        lo = np.clip(indices, 0, len(values)-1)
        hi = np.minimum(lo+1, len(values)-1)
        alpha = positions-indices
        total += weight * np.where(valid, values[lo]*(1-alpha) + values[hi]*alpha, 0.0)
        weight_sum += weight
    return total / weight_sum


def solve_source_pins(barlines, start, end, templates, flux, *, offset_sec=0.0):
    """Bounded offline search using stable source templates and exact endpoints.

    Same two-band evidence as legacy, not an independent confidence metric.
    A candidate must improve observed evidence and stay within rate bounds;
    silent spans provide no evidence. Returns original grid when unsupported.
    """
    out = list(barlines)
    if not (0 <= start < end < len(out) and end-start >= 2
            and len(templates) == end-start
            and all(isfinite(t) and t >= 0 for t in out)
            and all(b > a for a, b in zip(out, out[1:])) and isfinite(offset_sec)):
        raise ValueError("Invalid pinned timing range")
    if len(templates) > 128:
        raise ValueError("Source-aware pin repair supports up to 128 measures per selection")
    if not flux or sum(len(t.events) for t in templates) < 2:
        return out
    fps = float(flux["fps"])
    if not isfinite(fps) or fps <= 0 or any(
        len(flux[k]) < 2 or not np.isfinite(flux[k]).all() for k in ("low", "mid")
    ):
        return out
    old = np.asarray(out[start:end+1], dtype=float)
    nominal = np.asarray([t.source_duration for t in templates], dtype=float)
    rate = (old[-1]-old[0])/nominal.sum()
    if not 0.45 <= rate <= 2.2:
        return out
    center = old[0] + np.r_[0.0, np.cumsum(nominal)] * rate
    center[-1] = old[-1]
    width = min(3.0, max(0.60, 0.04 * (old[-1]-old[0])))
    prev_times = np.array([old[0]])
    prev_rates = np.array([rate])
    costs = np.array([0.0])
    paths = [(float(old[0]),)]
    for i, template in enumerate(templates):
        if i == len(templates)-1:
            targets = np.array([old[-1]])  # hard right pin in the objective
        else:
            offsets = np.arange(-int(width*100), int(width*100)+1) * 0.01
            targets = np.unique(np.r_[center[i+1]+offsets, old[i+1]])
            targets = targets[(targets > old[0]) & (targets < old[-1])]
        if not len(targets):
            return out
        duration = targets[None, :] - prev_times[:, None]
        local = duration / nominal[i]
        n, d = template.meter
        valid = ((local >= max(0.45, rate*0.65)) & (local <= min(2.2, rate*1.45))
                 & (duration > max(0.15, 240*n/(d*500))) & (duration < 240*n/(d*20)))
        if not valid.any():
            return out
        safe_duration = np.where(valid, duration, 0.0)
        support = _evidence(template, prev_times[:, None], safe_duration, flux, offset_sec)
        step_cost = (costs[:, None] - 3.5*support + 2.0*(local-rate)**2
                     + 12.0*(local-prev_rates[:, None])**2)
        step_cost[~valid] = np.inf
        parent = np.argmin(step_cost, axis=0)
        best = step_cost[parent, np.arange(len(targets))]
        # Keep a bounded set of time candidates. T3 will expand rate hypotheses.
        choice = np.argsort(best, kind="stable")[:48]
        choice = choice[np.isfinite(best[choice])]
        if not len(choice):
            return out
        paths = [paths[parent[j]] + (float(targets[j]),) for j in choice]
        prev_rates = local[parent[choice], choice]
        prev_times = targets[choice]
        costs = best[choice]
    solved = np.array(paths[int(np.argmin(costs))])
    # Relative evidence comparison, not ground truth. No changes on ties.
    def score(edges):
        return sum(float(_evidence(t, edges[i], edges[i+1]-edges[i], flux, offset_sec))
                   for i, t in enumerate(templates) if t.events)
    support_count = sum(bool(t.events) for t in templates)
    if score(solved) <= score(old) + 0.01*support_count:
        return out
    for k in range(1, len(solved)-1):
        out[start+k] = round(float(solved[k]), 4)
    for i, template in enumerate(templates):
        dur = out[start+i+1]-out[start+i]
        n,d = template.meter
        if dur <= 0.15 or not 20 < 240*n/(d*dur) < 500:
            return list(barlines)
    return out
