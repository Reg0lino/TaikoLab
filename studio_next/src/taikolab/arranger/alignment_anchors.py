"""Persistent source-indexed alignment constraints. No alignment is run here."""
from __future__ import annotations

TIME_EPS = .001
GEOMETRY_EPS = .025


def source_groups(analysis, overrides):
    from taikolab.arranger.quantizer import midi_grid_problem, build_base_and_warped_slots
    from taikolab.arranger.meter_pairing import groups
    problem=midi_grid_problem(analysis)
    if problem:
        raise ValueError("Cannot verify numbered MIDI bars: "+problem)
    spans=analysis.midi_measure_spans
    if overrides.meter_pair_starts or overrides.meter_pair_singletons:
        if overrides.meter_pair_source_count!=len(spans):
            raise ValueError("Paired source count differs from the captured MIDI grid.")
        mapping=list(groups(len(spans),overrides.meter_pair_starts))
    else:
        mapping=[(i,) for i in range(len(spans))]
    base,warped=build_base_and_warped_slots(analysis,overrides)
    if len(base)!=len(mapping) or len(warped)!=len(mapping):
        raise ValueError("Current source grid cannot be mapped to numbered MIDI bars.")
    for slot,g in zip(base,mapping):
        a,b=spans[g[0]],spans[g[-1]]
        if abs(slot.start_sec-a.start_sec)>GEOMETRY_EPS or abs(slot.end_sec-b.end_sec)>GEOMETRY_EPS:
            raise ValueError("Source grid geometry differs from captured MIDI spans. Resolve the grid before locking anchors.")
    return mapping,warped


def verify_chart(analysis, overrides, chart):
    mapping,warped=source_groups(analysis,overrides)
    if not chart.courses or not chart.courses[0].measures:
        raise ValueError("No chart grid is available.")
    first=chart.courses[0].measures
    if len(first)>len(mapping) or (len(first)!=len(mapping) and overrides.trim_end_sec is None):
        raise ValueError("Chart bar count does not match the captured MIDI mapping.")
    for i,m in enumerate(first):
        w=warped[i]
        end=min(w.end_sec,overrides.trim_end_sec) if overrides.trim_end_sec is not None else w.end_sec
        if (m.measure_idx!=i or (m.numerator,m.denominator)!=(w.numerator,w.denominator)
            or abs(m.start_sec-w.start_sec)>GEOMETRY_EPS or abs(m.end_sec-end)>GEOMETRY_EPS):
            raise ValueError(f"Chart bar #{i} differs from the accepted source grid. Save corrected barlines first.")
    for c in chart.courses:
        if len(c.measures)!=len(first) or any(
            (m.measure_idx,m.numerator,m.denominator)!=(f.measure_idx,f.numerator,f.denominator)
            or abs(m.start_sec-f.start_sec)>TIME_EPS or abs(m.end_sec-f.end_sec)>TIME_EPS
            for m,f in zip(c.measures,first)):
            raise ValueError("Difficulties do not share a single numbered grid.")
    return mapping,first


def validate_anchors(analysis, overrides, chart):
    anchors=overrides.alignment_anchors
    if not anchors:return
    mapping,first=verify_chart(analysis,overrides,chart)
    by_source={g[0]:i for i,g in enumerate(mapping)}
    for anchor in anchors:
        i=by_source.get(anchor.source_bar_index)
        if (anchor.alignment_id!=analysis.alignment_id or i is None or i>=len(first)
            or analysis.midi_measure_spans[anchor.source_bar_index].solver_bar_index!=anchor.solver_bar_index):
            raise ValueError("Alignment anchor no longer matches the captured MIDI source. Unlock it before changing the grid.")
        m=first[i]
        absolute=m.start_sec+(overrides.global_offset_ms or 0)/1000
        if m.free_timing or abs(absolute-anchor.audio_time_sec)>TIME_EPS:
            raise ValueError(f"Operation would move locked source bar {anchor.source_bar_index+1}. Unlock the anchor first.")
        if not 0<=absolute<analysis.duration_sec:
            raise ValueError("Alignment anchor lies outside the decoded audio.")


def make_anchor(analysis, overrides, chart, chart_bar_index):
    from taikolab.schemas import AlignmentAnchor
    mapping,first=verify_chart(analysis,overrides,chart)
    if not 0<=chart_bar_index<len(first):
        raise ValueError("Choose the start of a chart measure, not the final barline.")
    validate_anchors(analysis,overrides,chart)
    m=first[chart_bar_index]
    source=mapping[chart_bar_index][0]
    span=analysis.midi_measure_spans[source]
    t=m.start_sec+(overrides.global_offset_ms or 0)/1000
    if m.free_timing or not 0<=t<analysis.duration_sec:
        raise ValueError("Anchor must be a musical downbeat inside the decoded audio.")
    if any(a.source_bar_index==source for a in overrides.alignment_anchors):
        raise ValueError("This source bar is already locked.")
    return AlignmentAnchor(source_bar_index=source,solver_bar_index=span.solver_bar_index,
                           alignment_id=analysis.alignment_id,audio_time_sec=t)
