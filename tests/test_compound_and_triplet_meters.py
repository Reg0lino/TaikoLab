"""Phase 3 tests: 6/8 & 4/4 triplet (24/48-slot) auto-detection and compound-meter phrasing."""

from taikolab.arranger.engine import arrange_song
from taikolab.arranger.quantizer import build_measure_slots
from taikolab.config import load_config
from taikolab.schemas import BeatEvent, DrumHit, SongAnalysis, SongOverrides, TempoRegion


def test_4_4_bar_with_triplet_feel_upgrades_to_24_slot_grid():
    cfg = load_config("taiko_auto")
    bar_dur = 2.0
    beats = [BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(16)]
    drums = []
    for b in range(4):
        s = b * bar_dur
        for beat in range(4):
            bt = s + beat * 0.5
            drums.append(DrumHit(time_sec=round(bt, 4), drum_class="kick", velocity=0.9))
            drums.append(DrumHit(time_sec=round(bt + 0.5 / 3.0, 4), drum_class="snare", velocity=0.85))
            drums.append(DrumHit(time_sec=round(bt + 1.0 / 3.0, 4), drum_class="kick", velocity=0.85))

    analysis = SongAnalysis(
        song_id="triplet-44",
        title="Triplet 4/4",
        audio_path="audio.wav",
        duration_sec=8.0,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=8.0, bpm=120.0, numerator=4, denominator=4)],
        drum_hits=drums,
    )
    slots = build_measure_slots(analysis)
    assert all(s.grid_size == 24 for s in slots)

    chart = arrange_song(analysis, cfg)
    hard = next(c for c in chart.courses if c.difficulty == "hard")
    assert len(hard.measures[0].notes) == 24
    assert hard.measures[0].notes[0] != 0
    assert hard.measures[0].notes[2] != 0
    assert hard.measures[0].notes[4] != 0


def test_mixed_16th_and_triplet_4_4_bar_upgrades_to_48_slot_grid():
    beats = [BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(4)]
    drums = [
        DrumHit(time_sec=0.0, drum_class="kick", velocity=0.9),
        DrumHit(time_sec=0.125, drum_class="snare", velocity=0.9),
        DrumHit(time_sec=0.375, drum_class="kick", velocity=0.9),
        DrumHit(time_sec=1.0, drum_class="snare", velocity=0.9),
        DrumHit(time_sec=1.1667, drum_class="kick", velocity=0.9),
        DrumHit(time_sec=1.3333, drum_class="snare", velocity=0.9),
        DrumHit(time_sec=1.6667, drum_class="kick", velocity=0.9),
        DrumHit(time_sec=1.8333, drum_class="snare", velocity=0.9),
    ]
    analysis = SongAnalysis(
        song_id="mixed-48",
        title="Mixed 48",
        audio_path="audio.wav",
        duration_sec=2.0,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=2.0, bpm=120.0, numerator=4, denominator=4)],
        drum_hits=drums,
    )
    slots = build_measure_slots(analysis)
    assert slots[0].grid_size == 48


def test_6_8_compound_grooves_support_strong_beats_and_triples():
    cfg = load_config("taiko_auto")
    bar_68 = 240.0 * 6 / (8 * 120.0)
    beats = []
    drums = []
    for m in range(6):
        s = m * bar_68
        beats.append(BeatEvent(time_sec=s, is_downbeat=True))
        beats.append(BeatEvent(time_sec=s + 0.75, is_downbeat=False))
        drums.append(DrumHit(time_sec=s, drum_class="kick", velocity=0.95))
        drums.append(DrumHit(time_sec=s + 0.75, drum_class="snare", velocity=0.95))

    analysis = SongAnalysis(
        song_id="compound-68",
        title="Compound 6/8",
        audio_path="audio.wav",
        duration_sec=6 * bar_68,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=6 * bar_68, bpm=120.0, numerator=6, denominator=8)],
        drum_hits=drums,
    )
    ov = SongOverrides(
        song_id="compound-68",
        groove_triple_density_by_course={"hard": 1.0},
    )
    chart = arrange_song(analysis, cfg, overrides=ov)
    hard = next(c for c in chart.courses if c.difficulty == "hard")
    assert all(m.numerator == 6 and m.denominator == 8 for m in hard.measures)
    # Isolated pulse anchors alone must not invent a six-hit groove.
    assert all(sum(n in (1, 2, 3, 4) for n in m.notes) == 2 for m in hard.measures)
    assert all(m.notes[0] and m.notes[len(m.notes) // 2] for m in hard.measures)

    # Two real attacks a native 16th apart from the missing middle cell
    # support completing a single Hard triple; preserve all original attacks.
    supported = analysis.model_copy(deep=True)
    for i in range(6):
        supported.drum_hits.extend([
            DrumHit(time_sec=i * bar_68 + .25, drum_class="kick", velocity=.95),
            DrumHit(time_sec=i * bar_68 + 1.0, drum_class="snare", velocity=.95),
        ])
    supported.drum_hits.sort(key=lambda hit: hit.time_sec)
    off = ov.model_copy(update={"groove_triple_density_by_course": {"hard": 0.0}})
    baseline = next(c for c in arrange_song(supported, cfg, overrides=off).courses if c.difficulty == "hard")
    developed = next(c for c in arrange_song(supported, cfg, overrides=ov).courses if c.difficulty == "hard")
    added = 0
    for before, after in zip(baseline.measures, developed.measures):
        assert (before.start_sec, before.end_sec, before.bpm, before.numerator, before.denominator) == (
            after.start_sec, after.end_sec, after.bpm, after.numerator, after.denominator)
        assert len(before.notes) == len(after.notes) == 12
        assert all(not n or after.notes[j] == n for j, n in enumerate(before.notes))
        new_hits = [j for j, n in enumerate(after.notes) if n and not before.notes[j]]
        assert len(new_hits) <= 1
        for j in new_hits:
            assert j in (1, 7) and all(after.notes[j-1:j+2])
        added += len(new_hits)
    assert added > 0
