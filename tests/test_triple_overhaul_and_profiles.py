"""Tests for 0% triple shutoff (including 3/4), Don-weighted pockets, and built-in slider profiles."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from taikolab.arranger.groove_triples import _find_pockets, _try_apply_pocket, apply_groove_triples
from taikolab.arranger.section_builder import MeasurePlan, build_measure_plans
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.config import load_config
from taikolab.schemas import (
    BeatEvent,
    ChartControlSettings,
    ChartMeasure,
    DrumHit,
    SongAnalysis,
    SongOverrides,
    TaikoNote,
    TempoRegion,
)
from taikolab.ui.server import BUILTIN_SLIDER_PROFILES, create_app

_DON = TaikoNote.DON.value
_KAT = TaikoNote.KAT.value
_HIT_CODES = {_DON, _KAT, TaikoNote.BIG_DON.value, TaikoNote.BIG_KAT.value}


def _has_three_consecutive_hits(notes: list[int], step: int = 1) -> bool:
    run = 0
    for i in range(0, len(notes), step):
        if notes[i] in _HIT_CODES:
            run += 1
            if run >= 3:
                return True
        else:
            run = 0
    return False


def test_zero_percent_triples_writes_zero_triples_even_in_3_4_with_doubles():
    # 3/4 song (e.g., Silver and Cold style): 12-slot measures, beat 1 Don, beat 2 Kat, beat 3 Don
    base_34 = [_DON, 0, 0, 0, _KAT, 0, 0, 0, _DON, 0, 0, 0]
    measures = [
        ChartMeasure(
            measure_idx=i,
            start_sec=i * 1.5,
            end_sec=(i + 1) * 1.5,
            bpm=120.0,
            numerator=3,
            denominator=4,
            notes=list(base_34),
        )
        for i in range(8)
    ]
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=0.65,
            groove_triple_complexity=0.50,
            groove_triple_style="hybrid",
        )
        for i in range(8)
    ]

    result = apply_groove_triples(measures, {}, plans, "oni")
    for m in result:
        assert not _has_three_consecutive_hits(m.notes), (
            f"Measure {m.measure_idx} leaked 3 consecutive hits when triples=0%: {m.notes}"
        )


def test_zero_percent_triples_in_4_4_with_doubles_writes_zero_triples():
    # 4/4 standard punk beat
    base_44 = [_DON, 0, 0, 0, _KAT, 0, 0, 0, _DON, 0, _DON, 0, _KAT, 0, 0, 0]
    measures = [
        ChartMeasure(
            measure_idx=i,
            start_sec=i * 1.4,
            end_sec=(i + 1) * 1.4,
            bpm=170.0,
            numerator=4,
            denominator=4,
            notes=list(base_44),
        )
        for i in range(8)
    ]
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=0.80,
            groove_triple_complexity=0.40,
            groove_triple_style="hybrid",
        )
        for i in range(8)
    ]

    result = apply_groove_triples(measures, {}, plans, "oni")
    for m in result:
        assert not _has_three_consecutive_hits(m.notes), (
            f"4/4 measure {m.measure_idx} leaked triples when triples=0%: {m.notes}"
        )


def test_ura_inherits_zero_percent_triples_from_oni():
    cfg = load_config()
    slots = [
        MeasureSlot(i, i * 1.5, (i + 1) * 1.5, 120.0, 3, 4, 12)
        for i in range(4)
    ]
    analysis = SongAnalysis(
        song_id="test-34",
        title="Silver Test",
        artist="Test",
        audio_path="a.wav",
        duration_sec=6.0,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 3 == 0)) for i in range(12)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=6.0, bpm=120.0, numerator=3, denominator=4)],
        drum_hits=[DrumHit(time_sec=0.0, drum_class="kick", velocity=0.9)],
    )
    overrides = SongOverrides(
        song_id="test-34",
        groove_triple_density_by_course={"easy": 0.0, "normal": 0.0, "hard": 0.0, "oni": 0.0},
        groove_double_density_by_course={"easy": 0.0, "normal": 0.0, "hard": 0.0, "oni": 0.0},
    )
    plans = build_measure_plans(slots, analysis, "ura", cfg, overrides)
    assert all(p.groove_triple_density == 0.0 for p in plans)
    assert all(p.groove_double_density == 0.0 for p in plans)


def test_pockets_favor_triple_dons_over_upbeat_triple_kas():
    # Standard mid-tempo punk / surf beat: d___k___d_d_k___
    base_beat = [_DON, 0, 0, 0, _KAT, 0, 0, 0, _DON, 0, _DON, 0, _KAT, 0, 0, 0]
    pockets = _find_pockets(base_beat, None, 1)
    kinds = {k for k, _ in pockets}
    assert "surf_mid_don" in kinds

    don_triples = 0
    kat_upbeat_triples = 0
    for seed in range(24):
        notes = list(base_beat)
        applied = _try_apply_pocket(notes, None, step_unit=1, complexity=0.25, variant_seed=seed, difficulty="hard")
        assert applied
        if notes[0:3] == [_DON, _DON, _DON] or notes[6:9] == [_DON, _DON, _DON] or notes[8:11] == [_DON, _DON, _DON]:
            don_triples += 1
        if notes[2:5] == [_KAT, _KAT, _KAT]:
            kat_upbeat_triples += 1

    assert don_triples >= 18, f"Expected strong Don triple dominance, got {don_triples}/24"
    assert don_triples > kat_upbeat_triples * 3


def test_builtin_descriptive_profiles_validate_and_serve_without_breaking_user_profiles():
    assert len(BUILTIN_SLIDER_PROFILES) >= 5
    for name, raw in BUILTIN_SLIDER_PROFILES.items():
        validated = ChartControlSettings.model_validate(raw)
        assert validated.target_highway_speed is not None or all(
            course in validated.target_highway_speed_by_course
            for course in ("easy", "normal", "hard", "oni")
        ), name

    app = create_app()
    client = TestClient(app)

    res = client.get("/api/slider-profiles")
    assert res.status_code == 200
    body = res.json()
    assert "profiles" in body
    assert "builtin_profiles" in body
    assert "Drum Fidelity" in body["builtin_profiles"]
    assert "MIDI Test - P - Vocal Sustain" in body["builtin_profiles"]
    assert body["builtin_profiles"] == BUILTIN_SLIDER_PROFILES

    w_res = client.get("/api/wizard/state")
    assert w_res.status_code == 200
    assert "builtin_profiles" in w_res.json()

def test_tja_writer_handles_slow_1_8_pickup_and_fast_mathcore_meters(tmp_path):
    from taikolab.exporters.tja_writer import write_tja_file
    from taikolab.schemas import ChartDifficulty, TaikoChart
    from taikolab.ui.tja_editor import load_tja

    measures = [
        # Bar 0: slow 1/8 intro pickup (e.g. Milk Lizard 0.250 -> 3.042, 10.7 BPM)
        ChartMeasure(
            measure_idx=0,
            start_sec=0.250,
            end_sec=3.042,
            bpm=25.0,
            numerator=1,
            denominator=8,
            notes=[0, 0, 0, 0, 0, 0, 0, 0],
        ),
        # Bar 1: fast 17/8 mathcore bar
        ChartMeasure(
            measure_idx=1,
            start_sec=3.042,
            end_sec=5.592,
            bpm=200.0,
            numerator=17,
            denominator=8,
            notes=[1 if i % 4 == 0 else 0 for i in range(34)],
        ),
        # Bar 2: rapid 2/4 at 420 BPM
        ChartMeasure(
            measure_idx=2,
            start_sec=5.592,
            end_sec=5.878,
            bpm=419.58,
            numerator=2,
            denominator=4,
            notes=[1, 0, 2, 0, 1, 0, 2, 0],
        ),
    ]
    chart = TaikoChart(
        title="Milk Lizard Test",
        subtitle="Dillinger",
        wave_filename="audio.wav",
        offset_sec=0.250,
        base_bpm=200.0,
        courses=[ChartDifficulty(difficulty="easy", level_stars=4, measures=measures)],
    )
    out_tja = tmp_path / "milk.tja"
    write_tja_file(chart, out_tja, normalize_scroll=True)
    text = out_tja.read_text(encoding="utf-8")
    assert "#DELAY" in text

    doc = load_tja(out_tja)
    assert len(doc.chart.courses[0].measures) == 3
    assert abs(doc.chart.courses[0].measures[1].start_sec - 3.042) < 0.015
    assert abs(doc.chart.courses[0].measures[2].end_sec - 5.878) < 0.015

def test_off_grid_free_placement_in_17_8_and_odd_meters_without_lcm_crash(tmp_path):
    from taikolab.arranger.difficulty import build_course
    from taikolab.exporters.tja_writer import write_tja_file
    from taikolab.ui.tja_editor import apply_tja_edits, load_tja

    cfg = load_config()
    slots = [
        MeasureSlot(0, 0.0, 2.55, 200.0, 17, 8, 34),
        MeasureSlot(1, 2.55, 3.60, 200.0, 7, 8, 14),
    ]
    analysis = SongAnalysis(
        song_id="math-17-8",
        title="Mathcore Test",
        artist="Test",
        audio_path="a.wav",
        duration_sec=3.60,
        beats=[BeatEvent(time_sec=i * 0.30, is_downbeat=(i == 0)) for i in range(12)],
        tempo_regions=[
            TempoRegion(start_sec=0.0, end_sec=2.55, bpm=200.0, numerator=17, denominator=8),
            TempoRegion(start_sec=2.55, end_sec=3.60, bpm=200.0, numerator=7, denominator=8),
        ],
        drum_hits=[DrumHit(time_sec=0.0, drum_class="kick", velocity=0.95)],
    )
    # Place multiple arbitrary off-grid 240-slot edits in both 17/8 (len=34) and 7/8 (len=14)
    # plus a 1/64 edit (lcm(34, 240, 64) > 4096 previously crashed!)
    overrides = SongOverrides(
        song_id="math-17-8",
        note_edits={
            "hard:0:p37/240": 1,
            "hard:0:p53/240": 2,
            "hard:0:p19/64": 3,
            "hard:1:p113/240": 2,
        },
    )
    course = build_course(analysis, slots, "hard", cfg, overrides)
    # The bounded fallback must preserve all 34 original measure slots exactly.
    assert len(course.measures[0].notes) == 4080
    assert len(course.measures[0].notes) % 34 == 0
    assert course.measures[0].notes[629] == 1
    assert course.measures[0].notes[901] == 2
    assert course.measures[0].notes[1211] == 3
    assert len(course.measures[1].notes) % 240 == 0
    assert course.measures[1].notes[113 * (len(course.measures[1].notes) // 240)] == 2

    # Round-trip through TJA write + tja_editor off-grid edits
    from taikolab.schemas import TaikoChart

    tja_file = tmp_path / "math.tja"
    write_tja_file(
        TaikoChart(title="Math", subtitle="Test", wave_filename="a.wav", base_bpm=200.0, courses=[course]),
        tja_file,
    )
    doc = load_tja(tja_file)
    edited = apply_tja_edits(
        doc,
        SongOverrides(song_id="math", note_edits={"hard:0:p101/240": 1, "hard:1:p7/240": 2}),
    )
    assert edited.courses[0].measures[0].notes[101 * (len(edited.courses[0].measures[0].notes) // 240)] == 1
    assert edited.courses[0].measures[1].notes[7 * (len(edited.courses[0].measures[1].notes) // 240)] == 2


def _manual_edit_grid_test_inputs():
    cfg = load_config()
    slots = [
        MeasureSlot(0, 0.0, 2.55, 200.0, 17, 8, 34),
        MeasureSlot(1, 2.55, 3.60, 200.0, 7, 8, 14),
    ]
    analysis = SongAnalysis(
        song_id="manual-grid-regression",
        title="Manual Grid Regression",
        artist="Test",
        audio_path="a.wav",
        duration_sec=3.60,
        beats=[BeatEvent(time_sec=i * 0.30, is_downbeat=(i == 0)) for i in range(12)],
        tempo_regions=[
            TempoRegion(start_sec=0.0, end_sec=2.55, bpm=200.0, numerator=17, denominator=8),
            TempoRegion(start_sec=2.55, end_sec=3.60, bpm=200.0, numerator=7, denominator=8),
        ],
        drum_hits=[DrumHit(time_sec=0.0, drum_class="kick", velocity=0.95)],
    )
    return cfg, analysis, slots


def test_off_grid_deletion_does_not_force_manual_grid_expansion():
    from taikolab.arranger.difficulty import build_course

    cfg, analysis, slots = _manual_edit_grid_test_inputs()
    overrides = SongOverrides(
        song_id="manual-grid-regression",
        note_edits={"hard:0:p1/256": 0},
    )

    course = build_course(analysis, slots, "hard", cfg, overrides)

    assert len(course.measures[0].notes) == 34
    assert course.measures[0].notes[0] != 0


def test_off_grid_deletion_cancels_quantized_source_when_manual_note_moves():
    from taikolab.arranger.difficulty import build_course

    cfg, analysis, slots = _manual_edit_grid_test_inputs()
    overrides = SongOverrides(
        song_id="manual-grid-regression",
        note_edits={
            # The original manual placement is rounded to slot 3458 on the
            # 4080-slot bounded grid. The editor's deletion key represents that
            # rendered slot exactly, but has a different fraction and denominator.
            "hard:0:p217/256": 1,
            "hard:0:p1729/2040": 0,
            "hard:0:p1/255": 1,
        },
    )

    course = build_course(analysis, slots, "hard", cfg, overrides)

    assert len(course.measures[0].notes) == 4080
    assert course.measures[0].notes[3458] == 0
    assert course.measures[0].notes[16] == 1

def test_repeated_off_grid_moves_tombstone_each_previous_logical_position():
    from taikolab.arranger.difficulty import build_course

    cfg, analysis, slots = _manual_edit_grid_test_inputs()
    overrides = SongOverrides(
        song_id="manual-grid-regression",
        note_edits={
            # Simulate two successive moves. Each previous logical location is
            # tombstoned, and only the final destination remains active.
            "hard:0:p217/256": 0,
            "hard:0:p1/255": 0,
            "hard:0:p2/255": 1,
        },
    )

    course = build_course(analysis, slots, "hard", cfg, overrides)
    notes = course.measures[0].notes

    # Only the active denominator (255) determines expansion here:
    # lcm(34, 255) = 510. The deleted 217/256 and 1/255 keys must not
    # force the old 4080-slot expansion.
    assert len(notes) == 510
    assert notes[2] == 0       # first moved-away position is empty
    assert notes[4] == 1       # final destination (2/255 of 510)
    assert notes[432] == 0     # original 217/256 position is empty


def test_exact_positioned_deletion_applies_on_original_grid_without_expansion():
    from taikolab.arranger.difficulty import build_course

    cfg, analysis, slots = _manual_edit_grid_test_inputs()
    overrides = SongOverrides(
        song_id="manual-grid-regression",
        note_edits={"hard:0:p0/1": 0},
    )

    course = build_course(analysis, slots, "hard", cfg, overrides)

    assert len(course.measures[0].notes) == 34
    assert course.measures[0].notes[0] == 0


def test_bounded_manual_grid_rejects_placements_that_quantize_to_same_slot():
    from taikolab.arranger.difficulty import build_course

    cfg, analysis, slots = _manual_edit_grid_test_inputs()
    overrides = SongOverrides(
        song_id="manual-grid-regression",
        note_edits={
            "hard:0:p1/256": 1,
            "hard:0:p1/255": 2,
        },
    )

    with pytest.raises(ValueError, match="collid"):
        build_course(analysis, slots, "hard", cfg, overrides)


def test_section_zero_percent_isolation_does_not_bleed_from_neighbor_section():
    base_44 = [_DON, 0, 0, 0, _KAT, 0, 0, 0, _DON, 0, _DON, 0, _KAT, 0, 0, 0]
    measures = [
        ChartMeasure(
            measure_idx=i,
            start_sec=i * 1.4,
            end_sec=(i + 1) * 1.4,
            bpm=170.0,
            numerator=4,
            denominator=4,
            notes=list(base_44),
        )
        for i in range(8)
    ]
    # Section 1 (bars 0..3): triples=100%, doubles=100%
    # Section 2 (bars 4..7): triples=0%, doubles=0% -> MUST remain completely untouched!
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=1.0 if i < 4 else 0.0,
            groove_double_density=1.0 if i < 4 else 0.0,
            groove_triple_complexity=0.50,
            groove_triple_style="full_phrases",
        )
        for i in range(8)
    ]

    result = apply_groove_triples(measures, {}, plans, "oni")
    for i in range(4, 8):
        assert result[i].notes == base_44, f"Section 2 bar {i} leaked triples/doubles from Section 1!"


def test_section_free_timing_rebuilds_with_240_slots_without_meter_snapping():
    from taikolab.arranger.difficulty import build_course
    from taikolab.schemas import SectionOverride

    cfg = load_config()
    slots = [
        MeasureSlot(0, 0.0, 2.0, 120.0, 4, 4, 16),
        MeasureSlot(1, 2.0, 4.0, 120.0, 4, 4, 16),
    ]
    # Hit at 2.371s is strictly off any 16th-note (0.125s) boundary in bar 1
    analysis = SongAnalysis(
        song_id="free-sec-test",
        title="Free Section",
        artist="Test",
        audio_path="a.wav",
        duration_sec=4.0,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(8)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=4.0, bpm=120.0, numerator=4, denominator=4)],
        drum_hits=[
            DrumHit(time_sec=0.0, drum_class="kick", velocity=0.95),
            DrumHit(time_sec=2.371, drum_class="snare", velocity=0.95),
        ],
    )
    overrides = SongOverrides(
        song_id="free-sec-test",
        sections=[
            SectionOverride(start_sec=0.0, end_sec=2.0, label="Normal", free_timing=False),
            SectionOverride(start_sec=2.0, end_sec=4.0, label="Free Rubato", free_timing=True, barline_off=True),
        ],
    )
    course = build_course(analysis, slots, "hard", cfg, overrides)
    assert len(course.measures[0].notes) == 16
    assert course.measures[0].free_timing is False
    assert len(course.measures[1].notes) == 240
    assert course.measures[1].free_timing is True
    assert course.measures[1].barline_off is True

    # Verify the hit at 2.371s landed within 5ms of exact real time (2.0 + 44.5/240 * 2.0)
    placed_slots = [idx for idx, n in enumerate(course.measures[1].notes) if n != 0]
    assert len(placed_slots) == 1
    placed_time = 2.0 + (placed_slots[0] / 240.0) * 2.0
    assert abs(placed_time - 2.371) < 0.006