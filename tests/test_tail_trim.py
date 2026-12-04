from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from pydantic import ValidationError

from taikolab.config import load_config
from taikolab.schemas import (
    ChartDifficulty,
    ChartMeasure,
    SavedProject,
    SectionOverride,
    SongOverrides,
    TaikoChart,
    TaikoNote,
)
from taikolab.ui.audio_edit import render_tail_audio
from taikolab.ui.server import _effective_offset_delta_ms, create_app
from taikolab.ui.tja_editor import apply_tja_edits, load_tja, render_tja_edits, trim_chart_tail


def _measure(index: int, start: float, end: float, notes: list[int]) -> ChartMeasure:
    return ChartMeasure(
        measure_idx=index,
        start_sec=start,
        end_sec=end,
        bpm=120.0,
        notes=notes,
    )


def _chart() -> TaikoChart:
    return TaikoChart(
        title="Trim Test",
        wave_filename="trim-test.wav",
        base_bpm=120.0,
        courses=[
            ChartDifficulty(
                difficulty="easy",
                measures=[
                    _measure(0, 0.0, 2.0, [TaikoNote.DRUMROLL.value] + [0] * 15),
                    _measure(1, 2.0, 4.0, [0] * 15 + [TaikoNote.END.value]),
                    _measure(2, 4.0, 6.0, [0] * 16),
                ],
            ),
            ChartDifficulty(
                difficulty="hard",
                measures=[
                    _measure(0, 0.0, 2.0, [0] * 16),
                    _measure(1, 2.0, 4.0, [0] * 16),
                    _measure(2, 4.0, 6.0, [0] * 16),
                ],
            ),
        ],
    )


def test_tail_trim_applies_to_all_courses_and_closes_crossing_rolls():
    chart = _chart()

    trim_chart_tail(chart, 2.0)

    assert [len(course.measures) for course in chart.courses] == [1, 1]
    assert chart.courses[0].measures[0].notes[-1] == TaikoNote.END.value


def test_tail_trim_rejects_cutoff_not_shared_by_every_course_without_mutating():
    chart = _chart()
    chart.courses[1].measures[1].end_sec = 3.9

    with pytest.raises(ValueError, match="shared by every difficulty"):
        trim_chart_tail(chart, 4.0)

    assert [len(course.measures) for course in chart.courses] == [3, 3]


def test_imported_tja_trim_keeps_one_measure_and_updates_wave_reference(tmp_path: Path):
    source = tmp_path / "imported.tja"
    source.write_text(
        "TITLE:Trim Test\nBPM:120\nWAVE:original.ogg\n\n"
        "COURSE:Hard\nLEVEL:5\nBALLOON:\n#START\n"
        "1000000000000000,\n0000000000000000,\n#END\n",
        encoding="utf-8",
    )
    document = load_tja(source)
    overrides = SongOverrides(
        song_id="trim-test",
        global_offset_ms=50.0,
        trim_end_sec=2.0,
    )

    chart = apply_tja_edits(document, overrides)
    chart.wave_filename = "trimmed-audio.wav"
    rendered = render_tja_edits(document, chart).decode("utf-8")

    assert len(chart.courses[0].measures) == 1
    assert "WAVE:trimmed-audio.wav" in rendered
    assert rendered.count(",") == 1
    assert rendered.rstrip().endswith("#END")


def test_imported_tja_api_trims_every_active_course_on_export(tmp_path: Path, monkeypatch):
    cfg = load_config("punk_gallop")
    cfg.root_dir = tmp_path / "project"
    cfg.settings.opentaiko_songs_dir = ""
    monkeypatch.setattr(
        "taikolab.ui.server.load_config",
        lambda preset=None: cfg.model_copy(deep=True),
    )
    source = tmp_path / "api-trim.tja"
    source.write_text(
        "TITLE:API Trim\nBPM:120\nWAVE:missing.wav\n\n"
        "COURSE:Hard\nLEVEL:5\nBALLOON:\n#START\n"
        "1000000000000000,\n0000000000000000,\n#END\n"
        "COURSE:Oni\nLEVEL:8\nBALLOON:\n#START\n"
        "1000000000000000,\n0000000000000000,\n#END\n",
        encoding="utf-8",
    )
    client = TestClient(create_app())
    opened = client.post("/api/import-tja", json={"path": str(source)})
    import_id = opened.json()["import_id"]
    overrides = SongOverrides(
        song_id=import_id,
        trim_end_sec=2.0,
        sections=[SectionOverride(start_sec=0.0, end_sec=4.0, label="Whole chart")],
    ).model_dump()

    arranged = client.post(f"/api/imported/{import_id}/arrange", json=overrides)
    assert arranged.status_code == 200
    assert [len(course["measures"]) for course in arranged.json()["chart"]["courses"]] == [1, 1]

    saved = client.post(f"/api/imported/{import_id}/export", json=overrides)
    assert saved.status_code == 200
    assert source.read_text(encoding="utf-8").count(",") == 2
    assert saved.json()["overrides"]["sections"][0]["end_sec"] == 4.0


def test_audio_tail_trim_and_fade_are_non_destructive(tmp_path: Path):
    source = tmp_path / "source.wav"
    samples = np.ones(1000, dtype=np.float32) * 0.5
    sf.write(source, samples, 1000)

    rendered = render_tail_audio(source, 0.8, 0.2)
    output, sample_rate = sf.read(rendered, dtype="float32")
    original, _ = sf.read(source, dtype="float32")

    assert sample_rate == 1000
    assert len(output) == 800
    assert output[-1] == pytest.approx(0.0, abs=1e-5)
    assert original[-1] == pytest.approx(0.5, abs=1e-4)
    assert source.is_file()
    assert rendered != source


def test_trim_fields_and_saved_project_zoom_bounds():
    overrides = SongOverrides(song_id="trim-test", trim_end_sec=12.0, audio_fade_duration_sec=3.0)
    assert overrides.audio_fade_duration_sec == 3.0
    with pytest.raises(ValidationError, match="fade requires a chart tail trim"):
        SongOverrides(song_id="trim-test", audio_fade_duration_sec=3.0)

    project_data = {
        "project_name": "zoom",
        "mode": "song",
        "song_id": "trim-test",
        "overrides": {"song_id": "trim-test"},
        "lane_zoom": 90.0,
    }
    assert SavedProject(**project_data).lane_zoom == 90.0
    project_data["lane_zoom"] = 1240.0
    assert SavedProject(**project_data).lane_zoom == 1240.0


def test_imported_audio_trim_uses_effective_clamped_global_offset():
    assert _effective_offset_delta_ms(0.0, -50.0) == 0.0
    assert _effective_offset_delta_ms(0.1, -50.0) == pytest.approx(-50.0)
