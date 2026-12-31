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
    SongAnalysis,
    SongOverrides,
    TaikoChart,
    TaikoNote,
)
from taikolab.ui.audio_edit import render_tail_audio
from taikolab.ui.server import _build_chart_payload, _effective_offset_delta_ms, create_app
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


def test_tail_trim_snaps_back_to_one_shared_barline_for_every_course():
    chart = _chart()
    chart.courses[1].measures[1].end_sec = 3.9

    effective_cutoff = trim_chart_tail(chart, 4.0)

    assert effective_cutoff == pytest.approx(2.0)
    assert [len(course.measures) for course in chart.courses] == [1, 1]
    assert [course.measures[-1].end_sec for course in chart.courses] == pytest.approx([2.0, 2.0])


def test_tail_trim_rejects_when_no_shared_barline_precedes_cutoff_without_mutating():
    chart = _chart()
    chart.courses[1].measures[0].end_sec = 2.1
    chart.courses[1].measures[1].end_sec = 3.9

    with pytest.raises(ValueError, match="No internal barline shared by every difficulty"):
        trim_chart_tail(chart, 1.9)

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


@pytest.mark.parametrize("with_audio", [False, True])
def test_imported_tja_api_trims_every_active_course_on_export(tmp_path: Path, monkeypatch, with_audio):
    cfg = load_config("punk_gallop")
    cfg.root_dir = tmp_path / "project"
    cfg.settings.opentaiko_songs_dir = ""
    monkeypatch.setattr(
        "taikolab.ui.server.load_config",
        lambda preset=None: cfg.model_copy(deep=True),
    )
    source = tmp_path / "api-trim.tja"
    if with_audio:
        sf.write(tmp_path / "missing.wav", np.ones(8000, dtype=np.float32) * 0.25, 1000)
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
    if with_audio:
        assert "WAVE:missing.wav" in source.read_text(encoding="utf-8").splitlines()
        assert sf.info(tmp_path / "missing.wav").duration == 8.0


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


def test_imported_tja_trim_persists_the_snapped_audio_cutoff(tmp_path: Path) -> None:
    source = tmp_path / "imported-snap.tja"
    rows = "1000000000000000,\n0000000000000000,\n0000000000000000,\n"
    source.write_text(
        "TITLE:Snap Test\nBPM:120\nWAVE:original.ogg\n\n"
        "COURSE:Hard\nLEVEL:5\n#START\n" + rows + "#END\n"
        "COURSE:Oni\nLEVEL:8\n#START\n" + rows + "#END\n",
        encoding="utf-8",
    )
    document = load_tja(source)
    document.chart.courses[1].measures[1].end_sec = 3.9
    overrides = SongOverrides(song_id="snap-import", trim_end_sec=4.0)

    chart = apply_tja_edits(document, overrides)

    assert [len(course.measures) for course in chart.courses] == [1, 1]
    assert overrides.trim_end_sec == pytest.approx(2.0)


@pytest.mark.parametrize("fade, expected_duration", [(None, 8.0), (0.5, 2.5)])
def test_generated_rebuild_snaps_trim_and_audio_to_the_same_shared_barline(tmp_path: Path, monkeypatch, fade, expected_duration):
    cfg = load_config("punk_gallop")
    cfg.root_dir = tmp_path / "project"
    cfg.settings.opentaiko_songs_dir = ""
    song_id = "trim-regeneration"
    song_dir = cfg.song_dir(song_id)
    song_dir.mkdir(parents=True)

    source_audio = song_dir / "audio.wav"
    sf.write(source_audio, np.ones(8000, dtype=np.float32) * 0.25, 1000)
    analysis = SongAnalysis(
        song_id=song_id,
        title="Trim Regeneration",
        audio_path="audio.wav",
        duration_sec=8.0,
        energy_curve=[{"time_sec": 0.0}],
    )
    (song_dir / "analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")

    regenerated_chart = _chart()
    regenerated_chart.courses[1].measures[1].end_sec = 3.9
    monkeypatch.setattr(
        "taikolab.ui.server.load_config",
        lambda preset=None: cfg.model_copy(deep=True),
    )
    monkeypatch.setattr(
        "taikolab.ui.server.arrange_song",
        lambda analysis, cfg, overrides=None: regenerated_chart.model_copy(deep=True),
    )

    overrides = SongOverrides(song_id=song_id, trim_end_sec=4.0, audio_fade_duration_sec=fade)
    payload = _build_chart_payload(
        song_id,
        overrides=overrides,
        export_sim=False,
        chart_snapshot=None,
    )

    assert overrides.trim_end_sec == pytest.approx(2.0)
    assert [len(course["measures"]) for course in payload.chart["courses"]] == [1, 1]
    assert payload.overrides.trim_end_sec == pytest.approx(2.0)
    trimmed_audio = song_dir / payload.chart["wave_filename"]
    assert trimmed_audio.is_file()
    assert sf.info(trimmed_audio).duration == pytest.approx(expected_duration, abs=0.002)
    assert (trimmed_audio == source_audio) == (fade is None)
    if fade is not None:
        samples, rate = sf.read(trimmed_audio)
        assert np.allclose(samples[:2 * rate], 0.25, atol=0.002)
        assert abs(samples[-1]) < 0.002
    assert sf.info(source_audio).duration == 8.0
    if fade is not None:
        snapshot = TaikoChart.model_validate(payload.chart)
        overrides.audio_fade_duration_sec = None
        restored = _build_chart_payload(song_id, overrides=overrides, chart_snapshot=snapshot)
        assert restored.chart["wave_filename"] == source_audio.name
        assert [len(c["measures"]) for c in restored.chart["courses"]] == [1, 1]

        # Overwrite a real simulator export, including its normalized WAVE filename.
        cfg.settings.opentaiko_songs_dir = str(tmp_path / "Songs")
        overrides.audio_fade_duration_sec = 0.5
        faded = _build_chart_payload(song_id, overrides=overrides, export_sim=True, chart_snapshot=snapshot)
        path = Path(faded.exported_path)
        def exported_wave():
            header = next(row for row in path.read_text(encoding="utf-8").splitlines() if row.startswith("WAVE:"))
            return path.parent / header.partition(":")[2].strip()

        assert sf.info(exported_wave()).duration == pytest.approx(2.5, abs=0.002)
        overrides.audio_fade_duration_sec = None
        overrides.outro_bars = 4
        full = _build_chart_payload(song_id, overrides=overrides, export_sim=True, chart_snapshot=snapshot)
        assert Path(full.exported_path) == path
        assert exported_wave().read_bytes() == source_audio.read_bytes()
        assert path.read_text(encoding="utf-8").count("#BARLINEOFF\n" + "0,\n" * 4 + "#END") == 2
        assert [len(c["measures"]) for c in full.chart["courses"]] == [1, 1]
        overrides.outro_bars = 0
        _build_chart_payload(song_id, overrides=overrides, export_sim=True, chart_snapshot=snapshot)
        assert "#BARLINEOFF\n0,\n0,\n0,\n0,\n#END" not in path.read_text(encoding="utf-8")
