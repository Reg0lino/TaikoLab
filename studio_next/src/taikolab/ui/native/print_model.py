"""Native selection-only MIDI printing on the existing session chart."""
from taikolab.arranger.rhythm_print import (
    RhythmPrintRequest, preview_midi_rhythm_print, apply_midi_rhythm_print,
)
from taikolab.arranger.chart_rebuild import geometry
from taikolab.exporters.diagnostics import analyze_course
from taikolab.source_intent import MidiSelection
from .preview_model import CoursePreview, _course, _validate_rolls


def section_bars(course,sections):
    """Whole-bar midpoint ownership, matching locked section rebuilding."""
    result=[]
    owner=None;first=1
    for i,m in enumerate(course.measures,1):
        midpoint=(m.start_sec+m.end_sec)/2
        index=next((j for j,s in enumerate(sections) if s.start_sec<=midpoint<s.end_sec),None)
        if index!=owner:
            if owner is not None:
                result.append((sections[owner].label or f"Section {owner+1}",first,i-1))
            owner=index;first=i
    if owner is not None:
        result.append((sections[owner].label or f"Section {owner+1}",first,len(course.measures)))
    return result


def make_request(course,data,track_ids,first,last,mode,color,cells):
    if not 1<=first<=last<=len(course.measures):raise ValueError("Select a valid inclusive bar range.")
    if data.domain!="Aligned audio time" or data.midi_type==2:raise ValueError("Verified aligned MIDI is required.")
    if not track_ids:raise ValueError("Check at least one MIDI track.")
    if not set(track_ids)<={t.id for t in data.tracks}:raise ValueError("Unknown MIDI track selection.")
    return RhythmPrintRequest(difficulty=course.difficulty,
        midi=MidiSelection(sha256=data.sha256,track_ids=tuple(track_ids)),
        start_sec=course.measures[first-1].start_sec,end_sec=course.measures[last-1].end_sec,
        mode=mode,color=color,cells_per_quarter=cells)


def build_print_preview(context,chart,overrides,request):
    """Calculate a transactional candidate in memory, never publish."""
    context.check()
    old=_course(chart,request.difficulty)
    cfg=context.cfg.model_copy(deep=True)
    preview=preview_midi_rhythm_print(context.analysis,cfg,overrides,chart,request)
    if not preview.changes:raise ValueError("No chart changes: selected attacks are absent or already present.")
    candidate,updated,report=apply_midi_rhythm_print(context.analysis,cfg,overrides,chart,request,preview.token)
    current=_course(candidate,request.difficulty)
    if [geometry(m) for m in old.measures]!=[geometry(m) for m in current.measures]:
        raise ValueError("MIDI print changed locked timing.")
    _validate_rolls(candidate)
    context.check()
    report={**report,"range":[request.start_sec,request.end_sec]}
    return CoursePreview(request.difficulty,chart,candidate,updated,vars(analyze_course(old)),
                         vars(analyze_course(current)),{"rhythm_print":report},True)
