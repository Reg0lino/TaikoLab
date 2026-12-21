"""Read-only, resolution-invariant chart metrics inspired by TJAPlaylister.

One playable course/path at a time. Quarter-note distances determine groups;
seconds determine physical density. Neither input nor chart exports are changed.
"""
from collections import Counter
from fractions import Fraction
from math import isfinite

VERSION = 2
MAX_GROUP_GAP = Fraction(1, 2)  # eighth-note or closer
FAMILIES = ("single", "double", "triple", "quad", "mini_stream", "stream")


def _family(n):
    return FAMILIES[n - 1] if n <= 4 else ("mini_stream" if n < 8 else "stream")


def _peak(times, window):
    left = best = 0
    for right, t in enumerate(times):
        while left < right and t - times[left] >= window - 1e-9:
            left += 1
        best = max(best, right - left + 1)
    return round(best / window, 2)


def analyze_chart_dna(course):
    """Accept a ChartDifficulty (or compatible object); return JSON-safe metrics.

    Maximal groups join adjacent hits no farther than an eighth note apart,
    including across contiguous barlines. A gap in audio geometry, special note,
    or free-timing bar breaks groups. Free-timing hits count as unclassified,
    not guessed metric rhythms. Count overlapping motifs separately.
    """
    groups = Counter()
    group_hits = Counter()
    signatures = {family: Counter() for family in FAMILIES}
    interval_counts = Counter()
    windows = {3: Counter(), 4: Counter()}
    colors = Counter()
    specials = Counter()
    meter_bars = Counter()
    free_timing_bars = free_timing_hits = special_overlap_hits = 0
    unclassified = big = color_changes = transitions = gallop_candidates = 0
    times = []
    run = []
    gaps = []
    longest = 0
    last_end = None
    beat = Fraction(0)
    special_active = False

    def flush():
        nonlocal longest, color_changes, transitions, gallop_candidates
        if not run:
            return
        n = len(run)
        family = _family(n)
        groups[family] += 1
        group_hits[family] += n
        longest = max(longest, n)
        pattern = "".join(h[1] for h in run)
        # Bound individual signature size; preserve actual run length separately.
        if n <= 32:
            signatures[family][pattern] += 1
        transitions += n - 1
        color_changes += sum(a != b for a, b in zip(pattern, pattern[1:]))
        for size, counts in windows.items():
            for index in range(n - size + 1):
                counts[pattern[index:index + size]] += 1
        for a, b in zip(gaps, gaps[1:]):
            if min(a, b) > 0 and max(a, b) / min(a, b) in (2, 3):
                gallop_candidates += 1
        run.clear()
        gaps.clear()

    for m in course.measures:
        start, end = float(m.start_sec), float(m.end_sec)
        if not (isfinite(start) and isfinite(end) and end > start):
            raise ValueError("Chart DNA needs finite, positive measure durations")
        if last_end is not None and start < last_end - 1e-6:
            raise ValueError("Chart DNA needs non-overlapping ordered measures")
        if last_end is not None and abs(start - last_end) > 1e-6:
            flush()
        span = Fraction(4 * m.numerator, m.denominator)
        # 4/4 is a real meter even when supplied as the schema default.
        # Free-timing bars carry placeholder geometry, not a trusted meter.
        if m.free_timing:
            free_timing_bars += 1
        else:
            meter_bars[f"{m.numerator}/{m.denominator}"] += 1
        if m.free_timing:
            flush()
        for i, code in enumerate(m.notes):
            if code == 0:
                continue
            if code not in (1, 2, 3, 4):
                flush()
                if code in (5, 6, 7, 9):
                    specials[str(code)] += 1
                    special_active = True
                elif code == 8:
                    special_active = False
                continue
            pos = Fraction(i, len(m.notes))
            q = beat + span * pos
            t = start + float(pos) * (end - start)
            color = "D" if code in (1, 3) else "K"
            times.append(t)
            colors[color] += 1
            big += code in (3, 4)
            if m.free_timing or special_active:
                flush()
                unclassified += 1
                if m.free_timing:
                    free_timing_hits += 1
                else:
                    special_overlap_hits += 1
                continue
            if run:
                gap = q - run[-1][0]
                if not 0 < gap <= MAX_GROUP_GAP:
                    flush()
                else:
                    gaps.append(gap)
                    interval_counts[str(gap)] += 1
            run.append((q, color))
        if m.free_timing:
            flush()
        beat += span
        last_end = end
    flush()
    total = len(times)
    duration = (course.measures[-1].end_sec - course.measures[0].start_sec
                if course.measures else 0)
    return {
        "version": VERSION,
        "difficulty": str(course.difficulty),
        "total_hits": total,
        "don": colors["D"], "ka": colors["K"], "big": big,
        "unclassified_hits": unclassified,
        "free_timing_hits": free_timing_hits,
        "special_overlap_hits": special_overlap_hits,
        "total_bars": len(course.measures),
        "meter_bar_counts": dict(meter_bars),
        "free_timing_bars": free_timing_bars,
        "duration_seconds": round(duration, 6),
        "average_nps": round(total / duration, 2) if duration else 0,
        "peak_nps": {str(w): _peak(times, w) for w in (0.5, 1.0, 2.0)},
        "minimum_interval_ms": round(min((b-a)*1000 for a,b in zip(times, times[1:])), 3) if total > 1 else None,
        "groups": dict(groups),
        "group_hits": dict(group_hits),
        "top_patterns": {f: signatures[f].most_common(6) for f in FAMILIES},
        "longest_group": longest,
        "overlapping_triples": sum(windows[3].values()),
        "overlapping_quads": sum(windows[4].values()),
        "dense_gap_quarter_beats": dict(interval_counts),
        "color_change_share": round(color_changes / transitions, 4) if transitions else 0,
        "gallop_candidates": gallop_candidates,
        "special_starts": dict(specials),
    }
