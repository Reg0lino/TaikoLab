"""Deterministic tom-only mapping. MIDI pitch is a kit ID, not measured Hz."""
from __future__ import annotations

TOM_PITCHES = (41, 43, 45, 47, 48, 50)
TOM_FIELDS = ("tom_mode", "tom_ka_bias", "tom_alternate")


def tom_settings(overrides, section, difficulty):
    """Course-specific section > shared section > global defaults."""
    rule = section.difficulty_rules.get(difficulty) if section is not None else None
    defaults = ("legacy", .5, False)
    values = []
    for field, default in zip(TOM_FIELDS, defaults):
        values.append(next((v for obj in (rule, section, overrides)
                            if obj is not None and (v := getattr(obj, field, None)) is not None), default))
    return tuple(values)


def pitched_tom_target(pitch, bias, fallback="don"):
    """0 = all Don; .5 = split low/high toms; 1 = all Ka."""
    if bias <= 0:
        return "don"
    if bias >= 1:
        return "kat"
    if pitch not in TOM_PITCHES:
        if bias == .5:
            return "kat" if fallback in ("kat", "big_kat") else "don"
        return "kat" if bias > .5 else "don"
    rank = TOM_PITCHES.index(pitch)
    return "kat" if bias >= (len(TOM_PITCHES) - rank - .5) / len(TOM_PITCHES) else "don"


def alternate_tom_runs(placed, slots):
    """Alternate consecutive mapped toms, starting from their pitch-derived color.

    Non-tom hit, policy change, or a gap exceeding one local quarter resets.
    Explicit alternation protects its color choices even in Creative mode.
    """
    from taikolab.schemas import TaikoNote

    previous = None
    previous_ka = False
    for cand in sorted(placed.values(), key=lambda c: (c.time_sec, c.measure_idx, c.slot_idx)):
        if cand.source != "drum:tom" or not cand.tom_alternate:
            previous = None
            continue
        is_big = cand.note_type in (TaikoNote.BIG_DON, TaikoNote.BIG_KAT)
        if previous is not None and cand.time_sec - previous.time_sec <= 60 / max(1, slots[cand.measure_idx].bpm) + 1e-6:
            ka = not previous_ka
        else:
            ka = cand.note_type in (TaikoNote.KAT, TaikoNote.BIG_KAT)
        cand.note_type = (TaikoNote.BIG_KAT if is_big else TaikoNote.KAT) if ka else (TaikoNote.BIG_DON if is_big else TaikoNote.DON)
        previous, previous_ka = cand, ka
