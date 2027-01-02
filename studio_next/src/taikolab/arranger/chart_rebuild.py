"""Rearrange cached analysis against the active editor's immutable bar geometry."""
from __future__ import annotations

from math import isclose, isfinite
from fractions import Fraction

from taikolab.arranger.difficulty import build_course
from taikolab.arranger.quantizer import MeasureSlot, build_base_and_warped_slots
from taikolab.arranger.roll_integrity import balloon_positions
from taikolab.config import AppConfig, apply_chart_controls_to_config
from taikolab.schemas import DifficultyLevel, SongAnalysis, SongOverrides, TaikoChart


def geometry(measure):
    return (measure.measure_idx, measure.start_sec, measure.end_sec,
            measure.bpm, measure.numerator, measure.denominator)


def _section_mask(measures, ranges):
    """Use the same midpoint convention as the section inspector."""
    return {m.measure_idx for m in measures if any(
        start <= (m.start_sec + m.end_sec) / 2 < end for start, end in ranges)}


def _check_scope_rolls(measures, mask):
    """Never splice a roll across a changed/unchanged bar boundary."""
    active = None
    for m in measures:
        inside = m.measure_idx in mask
        if active is not None and active != inside:
            raise ValueError("A roll crosses the section replacement boundary. Expand the section or remove that roll first.")
        for note in m.notes:
            if note in (5, 6, 7, 9):
                active = inside
            elif note == 8:
                active = None


def _replace_section_measures(old, rebuilt, mask):
    _check_scope_rolls(old.measures, mask)
    _check_scope_rolls(rebuilt.measures, mask)
    old_counts = dict(zip(balloon_positions(old.measures), old.balloon_counts))
    new_counts = dict(zip(balloon_positions(rebuilt.measures), rebuilt.balloon_counts))
    rebuilt.source_bar_trace={**{i:v for i,v in old.source_bar_trace.items() if i not in mask},
                              **{i:v for i,v in rebuilt.source_bar_trace.items() if i in mask}}
    rebuilt.measures = [new if new.measure_idx in mask else prior
                        for prior, new in zip(old.measures, rebuilt.measures)]
    rebuilt.balloon_counts = [
        (new_counts if pos[0] in mask else old_counts).get(pos, 10)
        for pos in balloon_positions(rebuilt.measures)
    ]
    return rebuilt


def _check_scoped_source_spacing(old, rebuilt, mask, minimum_gap_ms):
    """A scoped edit cannot create a new unsafe edge with unchanged notes."""
    def attacks(course):
        for m in course.measures:
            for j,n in enumerate(m.notes):
                if n in (1,2,3,4):
                    f=Fraction(j,len(m.notes))
                    yield (m.measure_idx,f,m.start_sec+float(f)*(m.end_sec-m.start_sec))
    prior={(bar,f) for bar,f,_ in attacks(old)}
    previous=None
    for bar,f,t in attacks(rebuilt):
        if previous is not None:
            a,af,at=previous
            if ((a in mask)!=(bar in mask) and t-at<minimum_gap_ms/1000-1e-8
                    and ((a,af) not in prior or (bar,f) not in prior)):
                raise ValueError("Source section rebuild creates a too-close hit at a selection boundary; expand the selection.")
        previous=bar,f,t


def rebuild_locked_chart(
    analysis: SongAnalysis, cfg: AppConfig, overrides: SongOverrides,
    snapshot: TaikoChart, difficulties: list[DifficultyLevel] | None = None,
    keep_manual_edits: bool = True,
    section_ranges: list[tuple[float, float]] | None = None,
    diagnostic_events: list[dict] | None = None,
) -> tuple[TaikoChart, SongOverrides]:
    """Keep the chart clock and unselected courses exactly; never silently re-grid."""
    chart = snapshot.model_copy(deep=True)
    ov = overrides.model_copy(deep=True)
    available = {c.difficulty for c in chart.courses}
    selected = available if difficulties is None else set(difficulties)
    if not selected or not selected <= available or len(available) != len(chart.courses):
        raise ValueError("Select existing chart difficulties to rebuild.")
    # Copy/move in Course Manager intentionally links the new course to its
    # source. A whole-course Ura rebuild is an explicit request for Ura rules.
    # Keep section-only edits and unselected courses on their existing mapping.
    ura_previous_source = None
    if section_ranges is None and "ura" in selected:
        linked = ov.course_sources.get("ura")
        if linked is not None and linked != "ura":
            ura_previous_source = ov.course_sources.pop("ura")
    apply_chart_controls_to_config(cfg, ov)
    # Reconstruct the original source-to-bar mapping only, not the output grid.
    base, warped = build_base_and_warped_slots(analysis, ov)
    if not base or len(base) != len(warped):
        raise ValueError("Could not match cached analysis to the chart's grid.")
    masks = {}
    if section_ranges is not None:
        if keep_manual_edits:
            raise ValueError("Section replacement must explicitly replace manual edits in scope.")
        if not section_ranges or any(not isfinite(a) or not isfinite(b) or b <= a
                                     for a, b in section_ranges):
            raise ValueError("Select valid section ranges.")
        masks = {c.difficulty: _section_mask(c.measures, section_ranges)
                 for c in chart.courses if c.difficulty in selected}
        if not all(masks.values()):
            raise ValueError("No chart bars fall inside the selected section.")
        def retain_edit(key):
            parts = key.split(":")
            if len(parts) != 3 or parts[0] not in masks:
                return True
            try:
                return int(parts[1]) not in masks[parts[0]]
            except ValueError:
                return True
        ov.note_edits = {k: v for k, v in ov.note_edits.items() if retain_edit(k)}
        # Candidate balloon counts must come from its generated positions, not stale list indices.
        for difficulty in selected:
            ov.balloon_counts_by_course.pop(difficulty, None)
    elif not keep_manual_edits:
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
            # Preserve clock and free-timing semantics. A scoped section rebuild
            # may deliberately change its visual/arrangement rules.
            new.free_timing = previous.free_timing
            if section_ranges is None:
                new.gogo = previous.gogo
                new.barline_off = previous.barline_off
                new.scroll = previous.scroll
        if diagnostic_events is not None:
            report = rebuilt.build_report or {}
            diagnostic_events.append({
                "difficulty": old.difficulty,
                "scope": "whole-song candidate; only selected bars applied" if section_ranges is not None else "generated course candidate",
                "engines": report.get("engines", {}),
                "groove": report.get("groove") or {},
                "section_motifs": report.get("section_motifs") or {},
                "effective_limits": report.get("effective_limits"),
                "active_recovery": report.get("active_recovery"),
                "roll_spacing": report.get("roll_spacing"),
                "extended_rolls": report.get("extended_rolls"),
                "roll_evidence": report.get("roll_evidence"),
                "effective_controls": report.get("effective_controls"),
                "midi_routing": report.get("midi_routing"),
                "course_unlinked_from": ura_previous_source if old.difficulty == "ura" else None,
            })
        if section_ranges is not None:
            rebuilt = _replace_section_measures(old, rebuilt, masks[old.difficulty])
            if ov.source_arrangement is not None:
                _check_scoped_source_spacing(old,rebuilt,masks[old.difficulty],
                    cfg.hori.min_gap_ms_for(ov.course_sources.get(old.difficulty,old.difficulty)))
            from .roll_spacing import enforce as enforce_roll_spacing
            before_counts = dict(zip(balloon_positions(rebuilt.measures), rebuilt.balloon_counts))
            scope_indices = {i for i, m in enumerate(rebuilt.measures) if m.measure_idx in masks[old.difficulty]}
            scoped_spacing = enforce_roll_spacing(rebuilt.measures, old.difficulty, ov,
                min_roll=cfg.hori.min_roll_duration_sec, scope=scope_indices)
            rebuilt.balloon_counts = [before_counts.get(pos, 10) for pos in balloon_positions(rebuilt.measures)]
            if diagnostic_events is not None:
                diagnostic_events[-1]["scoped_roll_spacing"] = scoped_spacing
            # Course-level rating should not be replaced by a rating for a different,
            # entirely regenerated chart. The scoped edit updates actual diagnostics.
            rebuilt.level_stars = old.level_stars
            # A whole-candidate trace is not a report for the final spliced chart.
            rebuilt.build_report = None
            ov.balloon_counts_by_course[old.difficulty] = list(rebuilt.balloon_counts)
        elif old.difficulty in ov.balloon_counts_by_course:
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
