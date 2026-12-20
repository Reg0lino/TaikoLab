import pytest

from taikolab.arranger.quantizer import (
    MeasureSlot, build_base_and_warped_slots, time_to_measure_slot,
    slots_to_empty_measures,
)
from taikolab.arranger.midi_subdivisions import mixed_midi_grid
from taikolab.schemas import BeatEvent, DrumHit, MidiMeasureSpan, SongAnalysis, TempoRegion


def analysis_for(positions, bpm=205, meter=(4, 4), version=1, source="tab"):
    num, den = meter
    duration = 240 * num / (den * bpm)
    return SongAnalysis(
        song_id="synthetic", title="Synthetic", audio_path="test.wav", duration_sec=duration,
        alignment_id="synthetic", midi_subdivision_version=version,
        midi_measure_spans=(MidiMeasureSpan(solver_bar_index=0, start_sec=0,
                            end_sec=duration, numerator=num, denominator=den),),
        beats=[BeatEvent(time_sec=0, is_downbeat=True)],
        tempo_regions=[TempoRegion(start_sec=0, end_sec=duration, bpm=bpm,
                                   numerator=num, denominator=den)],
        drum_hits=[DrumHit(time_sec=p*duration, drum_class="snare", source=source)
                   for p in positions],
    )


@pytest.mark.parametrize("bpm", [135, 205, 260, 300])
@pytest.mark.parametrize("positions", [
    [0, 1/12, 2/12, 3/12, 1/2, 3/4],
    [0, 1/16, 2/16, 3/16, 1/2, 3/4, 10/12, 11/12],
    [i/12 for i in range(12)],
])
def test_triplets_preserve_authored_locations_and_44_meter(bpm, positions):
    a = analysis_for(positions, bpm)
    base, warped = build_base_and_warped_slots(a)
    s = warped[0]
    assert len(base) == len(warped) == 1
    assert (s.numerator, s.denominator, s.grid_size) == (4, 4, 48)
    assert s.midi_triplet_evidence
    assert s.start_sec == 0 and s.end_sec == a.duration_sec
    assert s.bpm == pytest.approx(bpm)
    assert len(slots_to_empty_measures(warped)[0].notes) == 48
    for hit in a.drum_hits:
        idx, pos = time_to_measure_slot(hit.time_sec, warped)
        assert idx == 0
        assert pos / s.grid_size * s.end_sec == pytest.approx(hit.time_sec)


def test_mixed_32nd_and_sixteenth_triplet():
    a = analysis_for([0, 1/32, 3/32, 1/24, 5/24, 1/2])
    _, slots = build_base_and_warped_slots(a)
    assert slots[0].grid_size == 96
    for hit in a.drum_hits:
        _, p = time_to_measure_slot(hit.time_sec, slots)
        assert p/96*slots[0].end_sec == pytest.approx(hit.time_sec)


@pytest.mark.parametrize("meter,straight,ternary,expected", [
    ((3, 4), 12, 18, 36), ((5, 4), 20, 30, 60),
    ((6, 8), 12, 18, 36), ((9, 8), 18, 27, 54),
])
def test_odd_and_compound_meters(meter, straight, ternary, expected):
    slot = MeasureSlot(0, 0, 1, 180, *meter, straight)
    assert mixed_midi_grid(slot, straight, [0, 1/ternary, 2/ternary]) == expected


def test_straight_32nds_and_single_chord_do_not_vote_triplets():
    slot = MeasureSlot(0, 0, 1, 240, 4, 4, 16)
    assert mixed_midi_grid(slot, 16, [i/32 for i in range(32)]) is None
    assert mixed_midi_grid(slot, 16, [0, 1/12, 1/12 + .0001, 1/4]) is None


@pytest.mark.parametrize("version,source", [(None, "tab"), (1, "adtof")])
def test_legacy_and_audio_only_keep_existing_fast_grid(version, source):
    a = analysis_for([0, 1/12, 2/12, 3/12], version=version, source=source)
    _, slots = build_base_and_warped_slots(a)
    assert slots[0].grid_size == 16
    assert not slots[0].midi_triplet_evidence
