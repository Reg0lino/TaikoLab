"""Opt-in structural protection, gated by score geometry and onset agreement."""
from __future__ import annotations

from dataclasses import dataclass
from math import isclose
from pathlib import Path

from .musicxml_score import read_musicxml
from .musicxml_reconciliation import reconcile
from .musicxml_projection import onset_evidence


@dataclass(frozen=True)
class ScoreProtection:
    source_sha256: str
    xml_sha256: str
    midi_to_xml: tuple[int | None, ...]  # 1-based written IDs
    protected_indices: frozenset[int]  # original legacy solver indices
    xml_meters: tuple[tuple[int, int], ...]
    onset_coverage: tuple[float, float]
    hit_coverage: tuple[float, float]


def validate_protection(score, midi, legacy_bars) -> ScoreProtection:
    """Reject ambiguous mapping, weak onset evidence, and legacy geometry drift.

    Do not consider drum pitch agreement a gate: kits/exporters may encode
    the same attack using different percussion MIDI pitches.
    """
    report = reconcile(score, midi)
    mapping = report["midi_to_xml"]
    if not mapping:
        raise ValueError("MusicXML performed geometry not verified: " + report["status"])
    evidence = onset_evidence(score, midi, mapping)
    onset = (evidence["xml_onset_coverage"], evidence["midi_onset_coverage"])
    hits = (evidence["xml_pitch_agnostic_hit_coverage"], evidence["midi_pitch_agnostic_hit_coverage"])
    if evidence["matched_onsets"] < 32 or any(v is None or v < .95 for v in (*onset,*hits)):
        raise ValueError("MusicXML/MIDI onset or hit-count agreement below safety gate")
    protected = set()
    for i, wi in enumerate(mapping):
        if wi is None:
            continue
        if i >= len(legacy_bars):
            raise ValueError("Legacy solver omits authored bars")
        b = midi.bars[i]
        start,end,_,n,d = legacy_bars[i]
        if ((n,d)!=(b.numerator,b.denominator)
            or not isclose(start, midi.seconds_at(b.start_tick), rel_tol=0, abs_tol=1e-5)
            or not isclose(end, midi.seconds_at(b.end_tick), rel_tol=0, abs_tol=1e-5)):
            raise ValueError(f"Legacy solver and MIDI geometry diverge at bar {i+1}")
        protected.add(i)
    meters = tuple(b.meter for b in score.parts[0].measures)
    return ScoreProtection(midi.source_sha256,score.source_sha256,tuple(mapping),
                           frozenset(protected),meters,onset,hits)


def load_protection(path: Path, midi, legacy_bars) -> ScoreProtection:
    if midi is None or not midi.source_sha256:
        raise ValueError("No immutable MIDI score available")
    return validate_protection(read_musicxml(path),midi,legacy_bars)


def gp_mapping(protection: ScoreProtection, gp_meters):
    """Map verified written identities to GP only when all written meters agree."""
    if len(gp_meters)!=len(protection.xml_meters) or any(
            tuple(gp_meters.get(i,()))!=meter for i,meter in enumerate(protection.xml_meters)):
        return None
    return tuple(wi-1 if wi is not None else None for wi in protection.midi_to_xml)
