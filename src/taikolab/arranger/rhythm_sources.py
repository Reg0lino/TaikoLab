"""Explicit source policy for chart generation; never mutate the alignment evidence."""
from __future__ import annotations

MODES = {
    "drums": frozenset(("drums",)),
    "vocals": frozenset(("vocals",)),
    "guitar": frozenset(("guitar",)),
    "hybrid": frozenset(("drums", "guitar")),
    "drums_vocals": frozenset(("drums", "vocals")),
    "vocals_guitar": frozenset(("vocals", "guitar")),
    "all_balanced": frozenset(("drums", "vocals", "guitar")),
    "chaos_roll": frozenset(("drums",)),
}
MODE_FOR = {sources: mode for mode, sources in MODES.items() if mode != "chaos_roll"}
ORDER = ("drums", "vocals", "guitar")


def explicit_rule(overrides, difficulty, section, fallback_mode=None):
    """Return (policy, mode) or None for legacy/automatic arrangement.
    
    On opted-in courses, unmarked section rules inherit the course. A marked
    section can deliberately override it unless the course disables exceptions.
    """
    if overrides is None:
        return None
    course = overrides.difficulty_overrides.get(difficulty)
    if section is not None and (course is None or course.honor_section_sources):
        rule = section.difficulty_rules.get(difficulty) or section
        if rule.source_policy in ("strict", "preferred") and rule.follow_mode in MODES:
            return rule.source_policy, rule.follow_mode
    if course is not None and course.source_policy in ("strict", "preferred"):
        mode = course.follow_mode or fallback_mode
        if mode in MODES:
            return course.source_policy, mode
    return None


def sources_present(analysis, slot):
    def has(events):
        return any(slot.start_sec <= e.time_sec < slot.end_sec for e in events)
    return frozenset(s for s, events in (
        ("drums", analysis.drum_hits), ("vocals", analysis.vocal_events),
        ("guitar", analysis.guitar_events)) if has(events))


def select_mode(policy, mode, present):
    selected = MODES[mode]
    if policy == "preferred" and not selected.intersection(present) and present:
        return MODE_FOR.get(present, "all_balanced")
    return mode


def allowed_mode(mode, permitted):
    return bool(MODES.get(mode, frozenset())) and MODES[mode] <= permitted


def choose_phrase_voice(permitted, present, lead, style, bar_index):
    voices = [s for s in ORDER if s in permitted]
    preferred = "guitar" if lead == "instruments" else lead
    if preferred in voices:
        voices.remove(preferred)
        voices.insert(0, preferred)
    elif lead == "auto":
        voices.sort(key=lambda s: s not in present)
    if not voices:
        raise ValueError("No permitted rhythm sources")
    if style == "adaptive":
        return next((s for s in voices if s in present), voices[0])
    length = 2 if style == "alt_2bar" else 4
    return voices[(bar_index // length) % len(voices)]


def candidate_source(label):
    if label.startswith(("drum:", "vocal_anchor:")):
        return "drums"
    if label.startswith("vocal"):
        return "vocals"
    if label.startswith("guitar"):
        return "guitar"
    return None
