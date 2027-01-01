"""Conservative authored-grid protection for strict Oni/Ura drum passages."""
from __future__ import annotations

from taikolab.arranger.quantizer import time_to_measure_slot
from taikolab.arranger.rhythm_sources import explicit_rule
from taikolab.arranger.section_builder import _find_section_override

CORE = frozenset(("kick", "snare", "tom", "crash"))
MIN_AUTHORED_GAP = .035  # 35 ms floor, not an unrestricted playability bypass


def strict_drums_at(time_sec, plan, overrides):
    if plan.difficulty not in ("oni", "ura") or plan.follow_mode != "drums":
        return False
    section = _find_section_override(time_sec, overrides)
    return explicit_rule(overrides, plan.difficulty, section, plan.course_source_mode) == ("strict", "drums")


def authored_cell(time_sec, slots, plans, overrides):
    """Only claim an authored subdivision close to an existing grid line."""
    loc = time_to_measure_slot(time_sec, slots)
    if loc is None:
        return None
    m, s = loc
    slot = slots[m]
    plan = plans[m]
    if plan.free_timing or not strict_drums_at(time_sec, plan, overrides):
        return None
    if not strict_drums_at(slot.start_sec + (slot.end_sec-slot.start_sec)*s/slot.grid_size,
                          plan, overrides):
        return None
    step = (slot.end_sec-slot.start_sec)/slot.grid_size
    if step <= 0:
        return None
    target = slot.start_sec+s*step
    if abs(target-time_sec) > min(.012, .20*step)+1e-8:
        return None
    return loc, target


def preserve_authored_pair(a, b, slots, plans, overrides):
    if a.source != "tab" or b.source != "tab" or a.drum_class not in CORE or b.drum_class not in CORE:
        return False
    if abs(a.time_sec-b.time_sec) < MIN_AUTHORED_GAP-1e-8:
        return False
    first = authored_cell(a.time_sec, slots, plans, overrides)
    second = authored_cell(b.time_sec, slots, plans, overrides)
    return bool(first and second and first[0] != second[0] and
                abs(first[1]-second[1]) >= MIN_AUTHORED_GAP-1e-8)


def authored_candidate_cells(candidates, slots, plans, overrides, analysis):
    """Identify actual authored core hits, not synthetic or merely nearby notes."""
    if analysis is None or overrides is None:
        return set()
    authored = {(h.time_sec, h.drum_class) for h in analysis.drum_hits
                if h.source == "tab" and h.drum_class in CORE}
    result = set()
    for loc, cand in candidates.items():
        if not cand.source.startswith("drum:"):
            continue
        drum_class = cand.source.split(":", 1)[1]
        if drum_class == "slam":
            has_note = any((cand.time_sec, c) in authored for c in CORE)
        else:
            has_note = (cand.time_sec, drum_class) in authored
        if not has_note:
            continue
        position = authored_cell(cand.time_sec, slots, plans, overrides)
        if position and position[0] == loc:
            result.add(loc)
    return result
