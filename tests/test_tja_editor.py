from pathlib import Path

from fastapi.testclient import TestClient

from taikolab.config import load_config
from taikolab.schemas import SongOverrides, TaikoNote
from taikolab.ui.server import create_app
from taikolab.ui.tja_editor import apply_tja_edits, load_tja, render_tja_edits, save_tja_edits

_TJA_TEXT = """TITLE:Imported Test
SUBTITLE:--TaikoLab
BPM:120
WAVE:missing.wav
OFFSET:0
DEMOSTART:0
GENRE:Punk

COURSE:Hard
LEVEL:5
BALLOON:

#START
#SCROLL 0.500
#MEASURE 4/4
#BPMCHANGE 120
1000000000000000,
0000000000000000,
#END
"""


def _write_tja(path: Path) -> bytes:
    original = _TJA_TEXT.encode("utf-8")
    path.write_bytes(original)
    return original


def test_tja_import_edit_save_preserves_source_and_backs_it_up(tmp_path: Path):
    path = tmp_path / "imported.tja"
    original = _write_tja(path)
    document = load_tja(path)
    assert render_tja_edits(document, document.chart) == original
    overrides = SongOverrides(
        song_id="imported",
        note_edits={
            "hard:0:p1/64": TaikoNote.KAT.value,
            "hard:1:p1/16": TaikoNote.BALLOON.value,
            "hard:1:p3/16": TaikoNote.END.value,
        },
        balloon_counts_by_course={"hard": [7]},
    )

    chart = apply_tja_edits(document, overrides)
    saved = render_tja_edits(document, chart).decode("utf-8")
    assert "BALLOON:7" in saved
    assert "1200000000000000000000000000000000000000000000000000000000000000," in saved
    assert f"0708{'0' * 12}," in saved

    save_tja_edits(document, chart)
    assert path.with_suffix(".tja.bak").read_bytes() == original
    reopened = load_tja(path)
    hard = reopened.chart.courses[0]
    assert hard.measures[0].notes[1] == TaikoNote.KAT.value
    assert hard.measures[1].notes[1] == TaikoNote.BALLOON.value
    assert hard.balloon_counts == [7]


def test_imported_tja_api_edits_and_saves_without_analysis_json(tmp_path: Path, monkeypatch):
    cfg = load_config("punk_gallop")
    cfg.root_dir = tmp_path / "project"
    cfg.settings.opentaiko_songs_dir = ""
    monkeypatch.setattr(
        "taikolab.ui.server.load_config",
        lambda preset=None: cfg.model_copy(deep=True),
    )

    path = tmp_path / "existing-chart.tja"
    _write_tja(path)
    client = TestClient(create_app())

    imported = client.post("/api/import-tja", json={"path": str(path)})
    assert imported.status_code == 200
    import_id = imported.json()["import_id"]
    payload = client.get(f"/api/imported/{import_id}")
    assert payload.status_code == 200
    assert payload.json()["analysis_summary"]["title"] == "Imported Test"
    assert payload.json()["analysis_summary"]["stems_available"] == []

    overrides = SongOverrides(
        song_id=import_id,
        note_edits={"hard:0:p1/16": TaikoNote.BIG_DON.value},
    ).model_dump()
    arranged = client.post(f"/api/imported/{import_id}/arrange", json=overrides)
    assert arranged.status_code == 200
    assert arranged.json()["chart"]["courses"][0]["measures"][0]["notes"][1] == TaikoNote.BIG_DON.value

    saved = client.post(f"/api/imported/{import_id}/export", json=overrides)
    assert saved.status_code == 200
    assert saved.json()["exported_path"] == str(path.resolve())
    assert saved.json()["overrides"]["note_edits"] == {}
    assert "1300000000000000," in path.read_text(encoding="utf-8")
    assert path.with_suffix(".tja.bak").exists()
    reopened = client.get(f"/api/imported/{import_id}")
    assert reopened.json()["chart"]["courses"][0]["measures"][0]["notes"][1] == TaikoNote.BIG_DON.value


def test_uploaded_tja_exports_to_songs_folder_with_original_backup(tmp_path: Path, monkeypatch):
    cfg = load_config("punk_gallop")
    cfg.root_dir = tmp_path / "project"
    cfg.settings.opentaiko_songs_dir = str(tmp_path / "game" / "Songs")
    monkeypatch.setattr(
        "taikolab.ui.server.load_config",
        lambda preset=None: cfg.model_copy(deep=True),
    )

    original = _TJA_TEXT.encode("utf-8")
    client = TestClient(create_app())
    uploaded = client.post(
        "/api/upload-tja?filename=Imported%20Chart.tja",
        content=original,
    )
    assert uploaded.status_code == 200
    import_id = uploaded.json()["import_id"]
    source_path = Path(client.get(f"/api/imported/{import_id}").json()["analysis_summary"]["source_tja_path"])
    attached = client.post(
        f"/api/imported/{import_id}/upload-audio?filename=attached.wav",
        content=b"audio bytes",
    )
    assert attached.status_code == 200

    overrides = SongOverrides(
        song_id=import_id,
        note_edits={"hard:0:p1/16": TaikoNote.BIG_DON.value},
    ).model_dump()
    saved = client.post(f"/api/imported/{import_id}/export", json=overrides)

    assert saved.status_code == 200
    exported_path = Path(saved.json()["exported_path"])
    expected_dir = (
        Path(cfg.settings.opentaiko_songs_dir)
        / "00 _TaikoLab AutoCharts"
        / "imported-chart"
    )
    assert exported_path == expected_dir / "Imported Chart.tja"
    assert exported_path.with_suffix(".tja.bak").read_bytes() == original
    assert "1300000000000000," in exported_path.read_text(encoding="utf-8")
    assert "WAVE:attached.wav" in exported_path.read_text(encoding="utf-8")
    assert (exported_path.parent / "attached.wav").read_bytes() == b"audio bytes"
    assert source_path.read_bytes() == original


def test_uploaded_tja_requires_songs_folder_instead_of_saving_to_temp(tmp_path: Path, monkeypatch):
    cfg = load_config("punk_gallop")
    cfg.root_dir = tmp_path / "project"
    cfg.settings.opentaiko_songs_dir = ""
    monkeypatch.setattr(
        "taikolab.ui.server.load_config",
        lambda preset=None: cfg.model_copy(deep=True),
    )
    client = TestClient(create_app())
    uploaded = client.post("/api/upload-tja?filename=No%20Folder.tja", content=_TJA_TEXT.encode("utf-8"))
    assert uploaded.status_code == 200
    import_id = uploaded.json()["import_id"]
    source_path = Path(client.get(f"/api/imported/{import_id}").json()["analysis_summary"]["source_tja_path"])
    overrides = SongOverrides(song_id=import_id).model_dump()

    saved = client.post(f"/api/imported/{import_id}/export", json=overrides)

    assert saved.status_code == 422
    assert "Songs folder" in saved.json()["detail"]
    assert source_path.read_bytes() == _TJA_TEXT.encode("utf-8")
    assert not source_path.with_suffix(".tja.bak").exists()


def test_tja_import_rejects_branching_charts(tmp_path: Path):
    path = tmp_path / "branching.tja"
    path.write_text(_TJA_TEXT.replace("#START", "#START\n#BRANCHSTART p,50,80"), encoding="utf-8")

    response = TestClient(create_app()).post("/api/import-tja", json={"path": str(path)})

    assert response.status_code == 400
    assert "Branching TJA charts" in response.json()["detail"]
def test_tja_editor_updates_bpmchange_and_offset_when_barlines_warped(tmp_path: Path):
    path = tmp_path / "timing-edit.tja"
    _write_tja(path)
    document = load_tja(path)

    overrides = SongOverrides(
        song_id="imported",
        barline_times=[0.0, 2.4, 4.0],
        global_offset_ms=50.0,
    )
    chart = apply_tja_edits(document, overrides)
    save_tja_edits(document, chart)

    text = path.read_text(encoding="utf-8")
    assert "OFFSET:-0.050" in text
    assert "#BPMCHANGE 100.000" in text
    assert "#BPMCHANGE 150.000" in text

    reloaded = load_tja(path)
    hard = reloaded.chart.courses[0]
    assert hard.measures[0].start_sec == 0.05
    assert round(hard.measures[0].bpm, 1) == 100.0
    assert round(hard.measures[1].bpm, 1) == 150.0
    assert hard.measures[0].notes[0] == TaikoNote.DON.value
def test_tja_editor_clones_moves_and_edits_star_rating(tmp_path: Path):
    path = tmp_path / "single-oni.tja"
    _write_tja(path)
    path.write_text(path.read_text(encoding="utf-8").replace("COURSE:Hard", "COURSE:Oni"), encoding="utf-8")
    doc = load_tja(path)

    from taikolab.schemas import DifficultyRuleOverride
    ov = SongOverrides(
        song_id="imported",
        course_sources={"hard": "oni"},
        disabled_courses=["oni"],
        difficulty_overrides={"hard": DifficultyRuleOverride(star_rating=7)},
    )
    chart = apply_tja_edits(doc, ov)
    save_tja_edits(doc, chart, overrides=ov)

    saved_text = path.read_text(encoding="utf-8")
    assert "COURSE:Hard" in saved_text
    assert "COURSE:Oni" not in saved_text
    assert "LEVEL:7" in saved_text

    reopened = load_tja(path)
    assert [c.difficulty for c in reopened.chart.courses] == ["hard"]
    assert reopened.chart.courses[0].level_stars == 7