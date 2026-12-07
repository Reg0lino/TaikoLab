"""Sprint D1 tests: Sub-bar section split precision, solo drum-fill breakthrough, and runtime logging."""

from pathlib import Path
from fastapi.testclient import TestClient

from taikolab.arranger.difficulty import build_course
from taikolab.arranger.mapper_drums import map_drum_hits
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.arranger.section_builder import build_measure_plans
from taikolab.config import load_config
from taikolab.schemas import (
    BeatEvent,
    DrumHit,
    EnergyPoint,
    OnsetEvent,
    SectionOverride,
    SongAnalysis,
    SongOverrides,
    TaikoNote,
    TempoRegion,
)
from taikolab.ui.server import create_app


def test_midbar_section_split_precision_and_invert():
    # Single 4/4 bar 0.0 -> 2.0s; section splits EXACTLY at 1.0s (beat 3)
    slot = MeasureSlot(measure_idx=0, start_sec=0.0, end_sec=2.0, bpm=120.0, numerator=4, denominator=4, grid_size=16)
    analysis = SongAnalysis(
        song_id="midbar",
        title="Midbar Split",
        audio_path="a.wav",
        duration_sec=2.0,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i == 0)) for i in range(4)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=2.0, bpm=120.0)],
        drum_hits=[
            DrumHit(time_sec=0.0, drum_class="kick", velocity=0.9),
            DrumHit(time_sec=0.5, drum_class="snare", velocity=0.9),
            DrumHit(time_sec=1.0, drum_class="kick", velocity=0.9),
            DrumHit(time_sec=1.5, drum_class="snare", velocity=0.9),
        ],
        energy_curve=[EnergyPoint(time_sec=1.0, drums_rms=0.7)],
    )
    cfg = load_config("punk_gallop")
    # First half: drums (not inverted); Second half (1.0s..2.0s): drums with invert_colors=True
    overrides = SongOverrides(
        song_id="midbar",
        sections=[
            SectionOverride(start_sec=0.0, end_sec=1.0, label="Part A", follow_mode="drums", invert_colors=False),
            SectionOverride(start_sec=1.0, end_sec=2.0, label="Part B", follow_mode="drums", invert_colors=True),
        ],
    )
    course = build_course(analysis, [slot], "hard", cfg, overrides)
    notes = course.measures[0].notes
    # Beat 1 (slot 0, kick) stays DON (not inverted); Beat 3 (slot 8, kick) flips to KAT (inverted)!
    assert notes[0] in (TaikoNote.DON, TaikoNote.BIG_DON)
    assert notes[8] in (TaikoNote.KAT, TaikoNote.BIG_KAT)


def test_solo_drum_fill_breakthrough_in_vocal_break():
    slots = [
        MeasureSlot(measure_idx=0, start_sec=0.0, end_sec=2.0, bpm=120.0, numerator=4, denominator=4, grid_size=16),
    ]
    # Vocal break bar, but with an unmistakable 5-hit snare/tom fill in the 2nd half!
    hits = [
        DrumHit(time_sec=1.00, drum_class="snare", velocity=0.9),
        DrumHit(time_sec=1.125, drum_class="snare", velocity=0.9),
        DrumHit(time_sec=1.25, drum_class="tom", velocity=0.9),
        DrumHit(time_sec=1.375, drum_class="tom", velocity=0.9),
        DrumHit(time_sec=1.50, drum_class="snare", velocity=0.95),
    ]
    analysis = SongAnalysis(
        song_id="aliens",
        title="Aliens Fill",
        audio_path="a.wav",
        duration_sec=2.0,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i == 0)) for i in range(4)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=2.0, bpm=120.0)],
        drum_hits=hits,
        vocal_events=[OnsetEvent(time_sec=0.25, strength=0.8)],
        energy_curve=[EnergyPoint(time_sec=1.0, drums_rms=0.5, vocals_rms=0.7)],
    )
    cfg = load_config("punk_gallop")
    overrides = SongOverrides(
        song_id="aliens",
        sections=[SectionOverride(start_sec=0.0, end_sec=2.0, label="Vocal Break", follow_mode="vocals")],
    )
    plans = build_measure_plans(slots, analysis, "hard", cfg, overrides)
    placed = map_drum_hits(hits, slots, plans, cfg, overrides=overrides)
    # Solo fill should break through even though the section follows vocals!
    assert len(placed) >= 4


def test_client_log_writes_runtime_log(tmp_path, monkeypatch):
    cfg = load_config("punk_gallop")
    fake_root = tmp_path / "proj"
    (fake_root / "configs").mkdir(parents=True)
    cfg.root_dir = fake_root
    monkeypatch.setattr("taikolab.ui.server.load_config", lambda preset=None: cfg.model_copy(deep=True))

    app = create_app()
    client = TestClient(app)
    r = client.post("/api/client-log", json={"level": "error", "message": "Test audio decode err", "stack": "trace"})
    assert r.status_code == 200
    log_file = fake_root / "deployment-logs" / "runtime.log"
    assert log_file.is_file()
    assert "Test audio decode err" in log_file.read_text(encoding="utf-8")
