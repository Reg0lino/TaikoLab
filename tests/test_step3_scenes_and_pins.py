"""Step 3 tests: SCENEPRESET header/UI preservation and Auto-Sync Between Pins endpoint."""

import re
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from taikolab.arranger.engine import arrange_song
from taikolab.config import load_config
from taikolab.exporters.tja_writer import render_tja_text
from taikolab.schemas import BeatEvent, DrumHit, SongAnalysis, SongOverrides, TempoRegion
from taikolab.ui.server import create_app
from taikolab.ui.tja_editor import apply_tja_edits, load_tja, render_tja_edits
from taikolab.ui.wizard import _SCENE_PRESETS


def test_scenepreset_defaults_to_mario_and_roundtrips_in_tja_editor(tmp_path: Path):
    cfg = load_config("taiko_auto")
    analysis = SongAnalysis(
        song_id="sc-test",
        title="Scene Test",
        audio_path="audio.wav",
        duration_sec=4.0,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(8)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=4.0, bpm=120.0)],
        drum_hits=[DrumHit(time_sec=0.0, drum_class="kick", velocity=0.9)],
    )
    chart = arrange_song(analysis, cfg)
    assert chart.scene_preset == "MARIO"
    tja_text = render_tja_text(chart)
    assert "SCENEPRESET:MARIO" in tja_text

    tja_file = tmp_path / "scene.tja"
    tja_file.write_text(tja_text, encoding="utf-8")
    doc = load_tja(tja_file)
    assert doc.chart.scene_preset == "MARIO"

    edited = apply_tja_edits(doc, SongOverrides(song_id="imported", scene_preset="TOHO"))
    out_bytes = render_tja_edits(doc, edited, SongOverrides(song_id="imported", scene_preset="TOHO")).decode("utf-8")
    assert "SCENEPRESET:TOHO" in out_bytes
    assert "SCENEPRESET:MARIO" not in out_bytes


def test_sync_between_pins_endpoint_aligns_internal_bars(tmp_path: Path, monkeypatch):
    song_dir = tmp_path / "pins-song"
    song_dir.mkdir()
    sr = 22050
    dur = 8.0
    y = np.zeros(int(sr * dur), dtype=np.float32)

    true_edges = [0.0, 2.5, 5.0, 6.5, 8.0]
    drums = []
    for b in range(4):
        s, e = true_edges[b], true_edges[b + 1]
        for q in range(4):
            t_q = s + q * ((e - s) / 4.0)
            drums.append(DrumHit(time_sec=round(t_q, 4), drum_class="kick" if q in (0, 2) else "snare", velocity=0.9, source="tab"))
            idx = int(t_q * sr)
            tt = np.arange(int(0.03 * sr), dtype=np.float32) / sr
            freq = 75.0 if q in (0, 2) else 950.0
            y[idx : idx + len(tt)] += 0.85 * np.sin(2.0 * np.pi * freq * tt) * np.exp(-tt * 70.0)

    sf.write(str(song_dir / "audio.wav"), y, sr, subtype="PCM_16")
    analysis = SongAnalysis(
        song_id="pins-song",
        title="Pins Song",
        audio_path="audio.wav",
        duration_sec=dur,
        beats=[BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(16)],
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=dur, bpm=120.0)],
        drum_hits=drums,
    )
    (song_dir / "analysis.json").write_text(analysis.model_dump_json(indent=2), encoding="utf-8")

    cfg = load_config("taiko_auto")
    cfg.settings.workspace_dir = str(tmp_path)
    monkeypatch.setattr("taikolab.ui.server.load_config", lambda *_a, **_kw: cfg.model_copy(deep=True))

    client = TestClient(create_app())
    res = client.post(
        "/api/songs/pins-song/grid/sync-between-pins",
        json={"barline_times": [0.0, 2.0, 4.0, 6.0, 8.0], "start_bar": 0, "end_bar": 4},
    )
    assert res.status_code == 200
    updated = res.json()["barline_times"]
    assert updated[0] == 0.0 and updated[4] == 8.0
    assert abs(updated[2] - 5.0) <= 0.08


def test_ui_exposes_scene_preset_and_auto_sync_pins():
    static_dir = Path("src/taikolab/ui/static")
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    js = (static_dir / "app.js").read_text(encoding="utf-8")

    assert "scenePresetInput" in html
    scene_select = re.search(r'<select id="scenePresetInput"[^>]*>(.*?)</select>', html, re.DOTALL)
    assert scene_select
    scene_values = set(re.findall(r'<option value="([^"]*)"', scene_select.group(1)))
    assert {preset for preset in _SCENE_PRESETS if preset != "(Auto / None)"} <= scene_values
    assert {"", "__custom__"} <= scene_values
    assert "customScenePresetInput" in html
    assert 'id="btnSelectAll"' in html
    assert 'id="laneZoom" min="0.25" max="1240"' in html
    assert 'e.code === "KeyA" && !isTyping && state.data' in js
    assert "selectAllChartItems();" in js
    assert "btnAutoSyncPins" in html
    assert "sync-between-pins" in js
