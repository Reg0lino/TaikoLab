"""Tests for fast punk skate & gallop full-measure phrases and Hybrid style."""

from taikolab.arranger.groove_triples import apply_groove_triples, _hard_phrase_patterns, _oni_phrase_patterns
from taikolab.arranger.mapper_drums import PlacedCandidate
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.schemas import ChartMeasure, TaikoNote

_DON = TaikoNote.DON.value
_KAT = TaikoNote.KAT.value


def test_hard_phrases_have_no_consecutive_doubles_and_anchor_downbeat():
    # Verify EVERY pattern in both Hard and Oni starts strictly on Beat 1 (Slot 0)
    for p_set in (_hard_phrase_patterns(), _oni_phrase_patterns()):
        for part1, part2 in p_set:
            assert part1[0] in (_DON, _KAT), "Phrase Part 1 must start on Beat 1 (Slot 0)"
            assert part2[0] in (_DON, _KAT), "Phrase Part 2 must start on Beat 1 (Slot 0)"

    # Verify Hard patterns NEVER have isolated doubles (streak == 2). Only singles (1) and triples (3+).
    for part1, part2 in _hard_phrase_patterns():
        for pat in (part1, part2):
            i = 0
            while i < len(pat):
                if pat[i] != 0:
                    streak = 0
                    for k in range(i, len(pat)):
                        if pat[k] != 0: streak += 1
                        else: break
                    assert streak != 2, f"Hard phrase contains forbidden isolated double of length 2 at index {i}: {pat}"
                    i += streak
                else:
                    i += 1


def test_punk_skate_beat_full_measure_phrases_alternate_cleanly():
    skate_notes = [
        _DON, 0, 0, 0,
        _KAT, 0, _DON, _DON,
        0, 0, _KAT, 0,
        _DON, 0, _KAT, _DON,
    ]
    measures = [
        ChartMeasure(
            measure_idx=i,
            start_sec=i * 1.333,
            end_sec=(i + 1) * 1.333,
            bpm=180.0,
            numerator=4,
            denominator=4,
            notes=list(skate_notes),
        )
        for i in range(8)
    ]
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            groove_triple_density=0.70,
            groove_triple_style="full_phrases",
        )
        for i in range(8)
    ]

    out = apply_groove_triples(measures, {}, plans, "hard")
    assert out[0].notes == skate_notes
    assert out[1].notes == skate_notes
    assert out[2].notes != skate_notes
    assert out[3].notes != skate_notes
    assert out[2].notes[:3] == [_KAT, _KAT, _KAT]
    assert out[4].notes == skate_notes
    assert out[5].notes == skate_notes


def test_sparse_intro_is_not_corrupted_by_full_measure_phrases():
    intro_notes = [_DON, 0, 0, 0, _KAT, 0, 0, 0, _KAT, 0, 0, 0, 0, 0, 0, 0]
    measures = [
        ChartMeasure(
            measure_idx=i,
            start_sec=i * 1.333,
            end_sec=(i + 1) * 1.333,
            bpm=180.0,
            numerator=4,
            denominator=4,
            notes=list(intro_notes),
        )
        for i in range(4)
    ]
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            groove_triple_density=0.70,
            groove_triple_style="full_phrases",
        )
        for i in range(4)
    ]

    out = apply_groove_triples(measures, {}, plans, "hard")
    for m in out:
        assert m.notes == intro_notes
