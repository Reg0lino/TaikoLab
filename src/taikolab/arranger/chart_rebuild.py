"""Rearrange cached analysis against the active editor's immutable bar geometry."""
from __future__ import annotations

from math import isclose

from taikolab.arranger.difficulty import build_course
from taikolab.arranger.quantizer import MeasureSlot, build_base_and_warped_slots
from taikolab.arranger.roll_integrity import balloon_positions
from taikolab.config import AppConfig, apply_chart_controls_to_config
from taikolab.schemas import DifficultyLevel, SongAnalysis, SongOverrides, TaikoChart


def geometry(measure):
    return (measure.measure_idx, measure.start_sec, measure.end_sec,
            measure.bpm, measure.numerator, measure.denominator)


def rebuild_locked_chart(
    analysis: SongAnalysis, cfg: AppConfig, overrides: SongOverrides,
    snapshot: TaikoChart, difficulties: list[DifficultyLevel] | None = None,
    keep_manual_edits: bool = True,
) -> tuple[TaikoChart, SongOverrides]:
    """Keep the chart clock and unselected courses exactly; never silently re-grid."""
    chart = snapshot.model_copy(deep=True)
    ov = overrides.model_copy(deep=True)
    available = {c.difficulty for c in chart.courses}
    selected = available if difficulties is None else set(difficulties)
    if not selected or not selected <= available or len(available) != len(chart.courses):
        raise ValueError("Select existing chart difficulties to rebuild.")
    apply_chart_controls_to_config(cfg, ov)
    # Reconstruct the original source-to-bar mapping only, not the output grid.
    base, warped = build_base_and_warped_slots(analysis, ov)
    if not base or len(base) != len(warped):
        raise ValueError("Could not match cached analysis to the chart's grid.")
    if not keep_manual_edits:
        ov.note_edits = {k: v for k, v in ov.note_edits.items()
                         if k.partition(":")[0] not in selected}
        for difficulty in selected:
            ov.balloon_counts_by_course.pop(difficulty, None)

    for index, old in enumerate(chart.courses):
        if old.difficulty not in selected:
            continue
        count = len(old.measures)
        if not count or count > len(base) or (count != len(base) and ov.trim_end_sec is None):
            raise ValueError(f"{old.difficulty}: cached source bars do not match the existing chart. No re-grid performed.")
        if ov.trim_end_sec is not None and not isclose(
            old.measures[-1].end_sec, ov.trim_end_sec, abs_tol=0.025, rel_tol=0
        ):
            raise ValueError(f"{old.difficulty}: chart end and saved trim differ. Resolve the trim first.")
        frozen = []
        for i, measure in enumerate(old.measures):
            src = base[i]
            if (measure.measure_idx != i or src.measure_idx != i
                    or (measure.numerator, measure.denominator) != (src.numerator, src.denominator)):
                raise ValueError(f"{old.difficulty}: source bar {i + 1} cannot be matched safely.")
            if i and not isclose(old.measures[i-1].end_sec, measure.start_sec, abs_tol=1e-6, rel_tol=0):
                raise ValueError(f"{old.difficulty}: noncontiguous chart bars; rebuild cancelled.")
            frozen.append(MeasureSlot(i, measure.start_sec, measure.end_sec, measure.bpm,
                                      measure.numerator, measure.denominator, warped[i].grid_size))
        # Legacy slot-index edits cannot safely be interpreted on a new note subdivision.
        if keep_manual_edits and any(
            k.startswith(old.difficulty + ":") and not k.rsplit(":", 1)[-1].startswith("p")
            for k in ov.note_edits
        ):
            raise ValueError(f"{old.difficulty}: legacy slot edits cannot be safely reapplied. Use Replace manual edits or cancel.")
        rebuilt = build_course(analysis, frozen, old.difficulty, cfg, ov,
                               base_slots=base[:count],
                               rule_difficulty=ov.course_sources.get(old.difficulty, old.difficulty),
                               repair_manual_rolls=True)
        if len(rebuilt.measures) != count:
            raise ValueError("Rebuild changed the measure count.")
        if [geometry(m) for m in rebuilt.measures] != [geometry(m) for m in old.measures]:
            raise ValueError("Rebuild changed chart timing; result discarded.")
        for previous, new in zip(old.measures, rebuilt.measures):
            # Preserve editing/visual markers, not just bar times.
            new.gogo = previous.gogo
            new.barline_off = previous.barline_off
            new.free_timing = previous.free_timing
            new.scroll = previous.scroll
        if old.difficulty in ov.balloon_counts_by_course:
            # Old custom counts belong to their original starts, not to a new
            # balloon at the same list index after density changes.
            positions = balloon_positions(old.measures)
            counts = ov.balloon_counts_by_course[old.difficulty]
            previous_counts = dict(zip(positions, counts)) if len(positions) == len(counts) else {}
            rebuilt.balloon_counts = [
                previous_counts.get(position, automatic)
                for position, automatic in zip(balloon_positions(rebuilt.measures), rebuilt.balloon_counts)
            ]
            ov.balloon_counts_by_course[old.difficulty] = list(rebuilt.balloon_counts)
        chart.courses[index] = rebuilt
    return chart, ov
