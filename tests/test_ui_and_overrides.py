from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from taikolab.schemas import (
    BeatEvent,
    DrumHit,
    SectionOverride,
    SongAnalysis,
    SongOverrides,
    TaikoNote,
    TempoRegion,
)
from taikolab.ui.server import create_app


def test_section_shift_and_manual_note_edits_api(tmp_path: Path, monkeypatch):
    # Create a tiny synthetic workspace song inside tmp_path and point config workspace_dir to it
    song_dir = tmp_path / "ui_test_song"
    song_dir.mkdir()
    sr = 22050
    import wave
    with wave.open(str(song_dir / "audio.wav"), "wb") as wav:
        wav.setparams((1, 2, sr, 0, "NONE", ""))
        wav.writeframes(bytes(2 * sr * 4))

    analysis = SongAnalysis(
        song_id="ui_test_song",
        title="UI Test",
        artist="Tester",
        audio_path="audio.wav",
        duration_sec=4.0,
        energy_curve=[{"time_sec": 0.0}],
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(8)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=4.0, bpm=120.0, numerator=4, denominator=4)],
        drum_hits=[DrumHit(time_sec=0.5, drum_class="kick", velocity=0.9, source="tab")],
    )
    (song_dir / "analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")

    # Monkeypatch load_config inside ui.server so workspace points to tmp_path
    from taikolab import config as cfg_mod
    real_load = cfg_mod.load_config

    def fake_load(preset_name=None, root_dir=None):
        c = real_load(preset_name, root_dir)
        c.settings.workspace_dir = str(tmp_path)
        return c

    import taikolab.ui.server as srv_mod
    monkeypatch.setattr(srv_mod, "load_config", fake_load)

    client = TestClient(create_app())
    r_list = client.get("/api/songs")
    assert r_list.status_code == 200
    assert any(s["song_id"] == "ui_test_song" for s in r_list.json()["songs"])

    assert client.get("/api/songs/ui_test_song").status_code == 409
    published = client.post("/api/songs/ui_test_song/arrange", json=SongOverrides(song_id="ui_test_song").model_dump())
    assert published.status_code == 200, published.text
    r_get = client.get("/api/songs/ui_test_song")
    assert r_get.status_code == 200
    payload = r_get.json()
    assert len(payload["chart"]["courses"]) >= 3
    assert payload["reference_hits"] == [
        {"time_sec": 0.5, "drum_class": "kick", "velocity": 0.9}
    ]

    # Test section shift + manual note edit survival through POST /arrange
    ov = SongOverrides(
        song_id="ui_test_song",
        preset="punk_gallop",
        sections=[SectionOverride(start_sec=0.0, end_sec=4.0, label="Intro", offset_shift_ms=50.0)],
        note_edits={"hard:0:2": TaikoNote.BIG_KAT.value},
    )
    r_arr = client.post("/api/songs/ui_test_song/arrange", json=ov.model_dump())
    assert r_arr.status_code == 200
    hard = [c for c in r_arr.json()["chart"]["courses"] if c["difficulty"] == "hard"][0]
    assert hard["measures"][0]["notes"][2] == TaikoNote.BIG_KAT.value

    r_fine = client.post(
        "/api/songs/ui_test_song/arrange",
        json=SongOverrides(
            song_id="ui_test_song",
            preset="punk_gallop",
            note_edits={"hard:0:p1/64": TaikoNote.KAT.value},
        ).model_dump(),
    )
    assert r_fine.status_code == 200
    fine_hard = next(c for c in r_fine.json()["chart"]["courses"] if c["difficulty"] == "hard")
    assert len(fine_hard["measures"][0]["notes"]) % 64 == 0
    assert fine_hard["measures"][0]["notes"][len(fine_hard["measures"][0]["notes"]) // 64] == TaikoNote.KAT.value

    balloon_overrides = SongOverrides(
        song_id="ui_test_song",
        preset="punk_gallop",
        note_edits={
            "hard:0:p1/16": TaikoNote.BALLOON.value,
            "hard:0:p3/16": TaikoNote.END.value,
            "hard:0:p5/16": TaikoNote.BALLOON.value,
            "hard:0:p7/16": TaikoNote.END.value,
            "hard:0:p9/16": TaikoNote.BALLOON.value,
            "hard:0:p11/16": TaikoNote.END.value,
        },
        fill_roll_density_by_course={"hard": 0.0},
        balloon_counts_by_course={"hard": [10, 12, 15]},
    )
    r_balloon = client.post(
        "/api/songs/ui_test_song/arrange",
        json=balloon_overrides.model_dump(),
    )
    assert r_balloon.status_code == 200
    assert "BALLOON:10,12,15" in (song_dir / "ui_test_song.tja").read_text(encoding="utf-8")

    invalid_balloon = SongOverrides(
        song_id="ui_test_song",
        preset="punk_gallop",
        note_edits={"hard:0:p1/16": TaikoNote.BALLOON.value},
        balloon_counts_by_course={"hard": [10]},
    )
    r_invalid = client.post(
        "/api/songs/ui_test_song/arrange",
        json=invalid_balloon.model_dump(),
    )
    assert r_invalid.status_code == 422
def test_wizard_overrides_populate_default_sections_and_apply_chart_controls(tmp_path: Path, monkeypatch):
    song_dir = tmp_path / "wizard_song"
    song_dir.mkdir()
    sr = 22050
    import wave
    with wave.open(str(song_dir / "audio.wav"), "wb") as wav:
        wav.setparams((1, 2, sr, 0, "NONE", ""))
        wav.writeframes(bytes(2 * sr * 4))

    analysis = SongAnalysis(
        song_id="wizard_song",
        title="Wizard Song",
        artist="Tester",
        audio_path="audio.wav",
        duration_sec=4.0,
        energy_curve=[{"time_sec": 0.0}],
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(8)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=4.0, bpm=120.0, numerator=4, denominator=4)],
        drum_hits=[DrumHit(time_sec=0.5, drum_class="kick", velocity=0.82, source="tab")],
    )
    (song_dir / "analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")

    # Wizard writes overrides.json without sections and with custom slider settings
    (song_dir / "overrides.json").write_text(
        SongOverrides(
            song_id="wizard_song",
            preset="punk_gallop",
            target_highway_speed=130.0,
            big_note_threshold=0.70,
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )

    from taikolab import config as cfg_mod
    real_load = cfg_mod.load_config

    def fake_load(preset_name=None, root_dir=None):
        c = real_load(preset_name, root_dir)
        c.settings.workspace_dir = str(tmp_path)
        return c

    import taikolab.ui.server as srv_mod
    monkeypatch.setattr(srv_mod, "load_config", fake_load)

    client = TestClient(create_app())
    assert client.get("/api/songs/wizard_song").status_code == 409
    # Explicit generation from the saved wizard settings (GET must stay read-only).
    from taikolab.ui.server import _default_sections_from_analysis
    settings = SongOverrides.model_validate_json((song_dir / "overrides.json").read_text(encoding="utf-8"))
    settings.sections = _default_sections_from_analysis(analysis)
    published = client.post("/api/songs/wizard_song/arrange", json=settings.model_dump())
    assert published.status_code == 200, published.text
    r_get = client.get("/api/songs/wizard_song")
    assert r_get.status_code == 200
    payload = r_get.json()
    assert len(payload["overrides"]["sections"]) >= 1
    hard = next(c for c in payload["chart"]["courses"] if c["difficulty"] == "hard")
    assert TaikoNote.BIG_DON.value in hard["measures"][0]["notes"]
    tja_text = (song_dir / "wizard_song.tja").read_text(encoding="utf-8")
    assert "#SCROLL 1.083" in tja_text
def test_chart_control_sliders_persist_and_apply_through_ui_arrange(tmp_path: Path, monkeypatch):
    song_dir = tmp_path / "slider_song"
    song_dir.mkdir()
    sr = 22050
    sf.write(str(song_dir / "audio.wav"), np.zeros(sr * 4, dtype=np.float32), sr)

    drums = []
    for bar in range(8):
        start = bar * 1.0
        for b in range(4):
            drums.append(DrumHit(time_sec=start + b * 0.25, drum_class="kick" if b % 2 == 0 else "snare", velocity=0.85))
    analysis = SongAnalysis(
        song_id="slider_song",
        title="Slider Song",
        artist="Tester",
        audio_path="audio.wav",
        duration_sec=8.0,
        beats=[BeatEvent(time_sec=i * 0.25, is_downbeat=(i % 4 == 0)) for i in range(32)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=8.0, bpm=240.0, numerator=4, denominator=4)],
        drum_hits=drums,
    )
    (song_dir / "analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")

    from taikolab import config as cfg_mod
    real_load = cfg_mod.load_config

    def fake_load(preset_name=None, root_dir=None):
        c = real_load(preset_name, root_dir)
        c.settings.workspace_dir = str(tmp_path)
        return c

    import taikolab.ui.server as srv_mod
    monkeypatch.setattr(srv_mod, "load_config", fake_load)

    from taikolab.schemas import DifficultyRuleOverride
    client = TestClient(create_app())
    ov = SongOverrides(
        song_id="slider_song",
        preset="punk_gallop",
        target_highway_speed=140.0,
        difficulty_overrides={
            "oni": DifficultyRuleOverride(follow_mode="drums", density_scale=0.5, phrase_variation=1.0),
        },
    )
    r_arr = client.post("/api/songs/slider_song/arrange", json=ov.model_dump())
    assert r_arr.status_code == 200
    saved = SongOverrides.model_validate_json((song_dir / "overrides.json").read_text(encoding="utf-8"))
    assert saved.target_highway_speed == 140.0
    assert saved.difficulty_overrides["oni"].density_scale == 0.5
    assert saved.difficulty_overrides["oni"].phrase_variation == 1.0
def test_course_copy_move_and_saved_project_roundtrip(tmp_path: Path, monkeypatch):
    song_dir = tmp_path / "proj_song"
    song_dir.mkdir()
    sr = 22050
    sf.write(str(song_dir / "audio.wav"), np.zeros(sr * 4, dtype=np.float32), sr)

    analysis = SongAnalysis(
        song_id="proj_song",
        title="Project Song",
        artist="Tester",
        audio_path="audio.wav",
        duration_sec=4.0,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(8)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=4.0, bpm=120.0, numerator=4, denominator=4)],
        drum_hits=[DrumHit(time_sec=i * 0.25, drum_class="kick" if i % 2 == 0 else "snare", velocity=0.9) for i in range(16)],
    )
    (song_dir / "analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")

    from taikolab import config as cfg_mod
    real_load = cfg_mod.load_config

    def fake_load(preset_name=None, root_dir=None):
        c = real_load(preset_name, root_dir)
        c.settings.workspace_dir = str(tmp_path)
        return c

    import taikolab.ui.server as srv_mod
    monkeypatch.setattr(srv_mod, "load_config", fake_load)

    from taikolab.schemas import DifficultyRuleOverride
    client = TestClient(create_app())
    ov = SongOverrides(
        song_id="proj_song",
        preset="punk_gallop",
        course_sources={"hard": "oni"},
        disabled_courses=["oni"],
        difficulty_overrides={"hard": DifficultyRuleOverride(star_rating=8)},
    )
    r_arr = client.post("/api/songs/proj_song/arrange", json=ov.model_dump())
    assert r_arr.status_code == 200
    diffs = [c["difficulty"] for c in r_arr.json()["chart"]["courses"]]
    assert "hard" in diffs and "oni" not in diffs
    hard_c = next(c for c in r_arr.json()["chart"]["courses"] if c["difficulty"] == "hard")
    assert hard_c["level_stars"] == 8

    r_save = client.post(
        "/api/projects/save",
        json={
            "project_name": "My WIP Chart",
            "mode": "song",
            "song_id": "proj_song",
            "overrides": ov.model_dump(),
            "active_difficulty": "hard",
            "playhead_sec": 1.5,
            "lane_zoom": 400.0,
        },
    )
    assert r_save.status_code == 200
    pid = r_save.json()["project_id"]
    assert (tmp_path / "saved_projects" / f"{pid}.taikolab.json").exists()
    assert (tmp_path / "saved_projects" / f"{pid}.draft.tja").exists()

    r_list = client.get("/api/projects")
    assert any(p["project_id"] == pid for p in r_list.json()["projects"])

    r_open = client.post(f"/api/projects/{pid}/open")
    assert r_open.status_code == 200
    assert r_open.json()["project"]["playhead_sec"] == 1.5
    assert r_open.json()["project"]["overrides"]["disabled_courses"] == ["oni"]