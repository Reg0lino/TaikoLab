import json
from io import StringIO
from pathlib import Path
from time import sleep
from types import SimpleNamespace

from fastapi.testclient import TestClient

from taikolab.ui import server
from taikolab.ui.server import create_app


def _client_with_preferences(tmp_path, monkeypatch):
    songs_dir = tmp_path / "Songs"
    songs_dir.mkdir()
    workspace = tmp_path / "workspace"
    preferences = {}
    cfg = SimpleNamespace(
        root_dir=tmp_path,
        settings=SimpleNamespace(
            opentaiko_songs_dir=str(songs_dir),
            workspace_dir=str(workspace),
        ),
    )
    cfg.song_dir = lambda song_id: workspace / song_id

    def save_preferences(_root_dir, opentaiko_songs_dir=None, **values):
        if opentaiko_songs_dir is not None:
            preferences["opentaiko_songs_dir"] = opentaiko_songs_dir
            cfg.settings.opentaiko_songs_dir = opentaiko_songs_dir
        preferences.update({key: value for key, value in values.items() if value is not None})
        return tmp_path / "configs" / "wizard_settings.json"

    monkeypatch.setattr(server, "load_config", lambda *args, **kwargs: cfg)
    monkeypatch.setattr(server, "load_wizard_preferences", lambda _root: dict(preferences))
    monkeypatch.setattr(server, "save_wizard_preferences", save_preferences)
    return TestClient(create_app()), cfg, preferences


def test_web_wizard_saves_and_loads_named_slider_profiles(tmp_path, monkeypatch):
    client, _cfg, preferences = _client_with_preferences(tmp_path, monkeypatch)
    controls = {
        "target_highway_speed": 125,
        "groove_triple_density_by_course": {"easy": 0.1, "normal": 0.2, "hard": 0.4, "oni": 0.7},
    }

    saved = client.post("/api/slider-profiles/Math Rock", json=controls)
    assert saved.status_code == 200
    assert saved.json()["name"] == "Math Rock"

    state = client.get("/api/wizard/state")
    assert state.status_code == 200
    assert state.json()["slider_profiles"]["Math Rock"]["target_highway_speed"] == 125

    deleted = client.delete("/api/slider-profiles/Math%20Rock")
    assert deleted.status_code == 200
    assert deleted.json()["profiles"] == {}
    assert preferences["slider_profiles"] == {}


def test_web_wizard_rejects_invalid_profile_controls(tmp_path, monkeypatch):
    client, _cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)

    response = client.post(
        "/api/slider-profiles/Invalid",
        json={"target_highway_speed": 999},
    )

    assert response.status_code == 422


def test_web_wizard_build_stages_inputs_and_applies_chart_controls(tmp_path, monkeypatch):
    client, cfg, preferences = _client_with_preferences(tmp_path, monkeypatch)
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"fake audio")
    subprocess_calls = []

    def fake_run(command, **kwargs):
        subprocess_calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="chart built", stderr="")

    monkeypatch.setattr(server.subprocess, "run", fake_run)

    response = client.post(
        "/api/wizard/build",
        json={
            "audio_path": str(audio),
            "title": "Test Track",
            "artist": "Test Artist",
            "songs_dir": str(cfg.settings.opentaiko_songs_dir),
            "append_version": True,
            "version_tag": "v2",
            "ingest_mode": "cpu_hpss",
            "demucs_model": "htdemucs",
            "chart_controls": {
                "target_highway_speed": 125,
                "auto_section_on_build": False,
                "default_blend_style": "alt_2bar",
            },
        },
    )

    assert response.status_code == 200, response.text
    song_id = response.json()["song_id"]
    song_dir = cfg.song_dir(song_id)
    assert (song_dir / "audio.wav").is_file()
    saved_overrides = json.loads((song_dir / "overrides.json").read_text(encoding="utf-8"))
    assert saved_overrides["title"] == "Test Track v2"
    assert saved_overrides["target_highway_speed"] == 125
    assert saved_overrides["default_blend_style"] == "alt_2bar"
    assert saved_overrides["auto_section_on_build"] is False
    assert json.loads((song_dir / "build_manifest.json").read_text(encoding="utf-8"))["status"] == "complete"
    assert preferences["chart_controls"]["target_highway_speed"] == 125
    assert preferences["opentaiko_songs_dir"] == str(cfg.settings.opentaiko_songs_dir)
    assert subprocess_calls[0][0][0] == server.sys.executable
    assert "--force" in subprocess_calls[0][0]
    assert "--title" in subprocess_calls[0][0]
    assert subprocess_calls[0][0][subprocess_calls[0][0].index("--title") + 1] == "Test Track v2"


def test_web_wizard_build_passes_optional_midi_and_guitar_pro_inputs(tmp_path, monkeypatch):
    client, cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)
    audio = tmp_path / "song.wav"
    midi = tmp_path / "song.mid"
    guitar_pro = tmp_path / "song.gp5"
    for path in (audio, midi, guitar_pro):
        path.write_bytes(b"test input")
    subprocess_calls = []
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda command, **kwargs: (
            subprocess_calls.append(command) or SimpleNamespace(returncode=0, stdout="", stderr="")
        ),
    )

    response = client.post(
        "/api/wizard/build",
        json={
            "audio_path": str(audio),
            "midi_path": str(midi),
            "gp_path": str(guitar_pro),
            "title": "Tab Track",
            "artist": "Test Artist",
            "songs_dir": str(cfg.settings.opentaiko_songs_dir),
            "ingest_mode": "gpu_full",
            "demucs_model": "htdemucs",
        },
    )

    assert response.status_code == 200, response.text
    song_id = response.json()["song_id"]
    command = subprocess_calls[0]
    assert "import-tab" in command
    assert str(cfg.song_dir(song_id) / "input.mid") in command
    assert str(cfg.song_dir(song_id) / "input.gp5") in command
    # Stem separation is available only in the optional ML edition.
    from taikolab.edition import get_install_edition
    if get_install_edition() == "ML":
        assert "--use-stems" in command
    else:
        assert "--use-stems" not in command


def test_web_wizard_background_build_exposes_live_pipeline_output(tmp_path, monkeypatch):
    client, cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"fake audio")
    song_id = "test-artist-test-track-auto"
    workspace_song = cfg.song_dir(song_id)
    workspace_song.mkdir(parents=True)
    (workspace_song / "keep.txt").write_text("original workspace", encoding="utf-8")
    songs_dir = Path(cfg.settings.opentaiko_songs_dir)
    simulator_root = server.resolve_opentaiko_box_dir(str(songs_dir))
    assert simulator_root is not None
    simulator_song = simulator_root / song_id
    simulator_song.mkdir(parents=True)
    (simulator_song / f"{song_id}.tja").write_text("original chart", encoding="utf-8")
    popen_options = {}

    def fake_popen(_command, **kwargs):
        popen_options.update(kwargs)
        return SimpleNamespace(
            stdout=StringIO("[Pipeline] Analyzing audio\r[Pipeline] Writing chart\n"),
            wait=lambda: 0,
        )

    monkeypatch.setattr(server.subprocess, "Popen", fake_popen)
    response = client.post(
        "/api/wizard/build",
        json={
            "audio_path": str(audio),
            "title": "Test Track",
            "artist": "Test Artist",
            "songs_dir": str(songs_dir),
            "background": True,
            "existing_action": "replace",
        },
    )

    assert response.status_code == 202
    job_id = response.json()["job_id"]
    for _ in range(100):
        status = client.get(f"/api/wizard/build-status/{job_id}")
        if status.json()["status"] != "running":
            break
        sleep(0.01)

    build = status.json()
    assert build["status"] == "complete"
    assert "[Pipeline] Analyzing audio" in build["logs"]
    assert "[Pipeline] Writing chart" in build["logs"]
    assert build["result"]["song_id"] == song_id
    archived_workspace = Path(build["result"]["archived_workspace"])
    assert archived_workspace.parent == workspace_song.parent / "_backups"
    assert any(
        f"Archived workspace to {archived_workspace}." in line
        for line in build["logs"]
    )
    assert popen_options["env"]["PYTHONUNBUFFERED"] == "1"
    assert popen_options["stderr"] == server.subprocess.STDOUT


def test_web_wizard_build_offers_new_version_or_archive_replace(tmp_path, monkeypatch):
    client, cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"fake audio")
    song_id = "test-artist-test-track-auto"
    workspace_song = cfg.song_dir(song_id)
    workspace_song.mkdir(parents=True)
    (workspace_song / "keep.txt").write_text("original workspace", encoding="utf-8")
    songs_dir = Path(cfg.settings.opentaiko_songs_dir)
    simulator_root = server.resolve_opentaiko_box_dir(str(songs_dir))
    assert simulator_root is not None
    simulator_song = simulator_root / song_id
    simulator_song.mkdir(parents=True)
    (simulator_song / f"{song_id}.tja").write_text("original simulator chart", encoding="utf-8")

    def fake_run(command, **kwargs):
        built_id = command[command.index("--song") + 1]
        output_dir = simulator_root / built_id
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / f"{built_id}.tja").write_text("new simulator chart", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="chart built", stderr="")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    build_payload = {
        "audio_path": str(audio),
        "title": "Test Track",
        "artist": "Test Artist",
        "songs_dir": str(songs_dir),
        "append_version": True,
        "version_tag": "v2",
    }

    conflict = client.post("/api/wizard/build", json=build_payload)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["type"] == "existing_chart"
    assert conflict.json()["detail"]["next_version_id"] == f"{song_id}-v2"

    versioned = client.post(
        "/api/wizard/build",
        json={**build_payload, "existing_action": "new_version"},
    )
    assert versioned.status_code == 200, versioned.text
    versioned_id = f"{song_id}-v2"
    assert versioned.json()["song_id"] == versioned_id
    assert (workspace_song / "keep.txt").read_text(encoding="utf-8") == "original workspace"
    assert cfg.song_dir(versioned_id).is_dir()

    replaced = client.post(
        "/api/wizard/build",
        json={**build_payload, "append_version": False, "existing_action": "replace"},
    )
    assert replaced.status_code == 200, replaced.text
    archived_workspace = Path(replaced.json()["archived_workspace"])
    assert (archived_workspace / "keep.txt").read_text(encoding="utf-8") == "original workspace"
    archived_simulator_outputs = [Path(path) for path in replaced.json()["archived_simulator_outputs"]]
    assert any((path / f"{song_id}.tja").read_text(encoding="utf-8") == "original simulator chart" for path in archived_simulator_outputs)
    assert (workspace_song / "overrides.json").is_file()
    assert (simulator_song / f"{song_id}.tja").read_text(encoding="utf-8") == "new simulator chart"


def test_web_wizard_failed_replacement_restores_archived_outputs(tmp_path, monkeypatch):
    client, cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"fake audio")
    song_id = "test-artist-test-track-auto"
    workspace_song = cfg.song_dir(song_id)
    workspace_song.mkdir(parents=True)
    (workspace_song / "keep.txt").write_text("original workspace", encoding="utf-8")
    songs_dir = Path(cfg.settings.opentaiko_songs_dir)
    simulator_root = server.resolve_opentaiko_box_dir(str(songs_dir))
    assert simulator_root is not None
    simulator_song = simulator_root / song_id
    simulator_song.mkdir(parents=True)
    (simulator_song / f"{song_id}.tja").write_text("original simulator chart", encoding="utf-8")
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr="build failed"),
    )

    response = client.post(
        "/api/wizard/build",
        json={
            "audio_path": str(audio),
            "title": "Test Track",
            "artist": "Test Artist",
            "songs_dir": cfg.settings.opentaiko_songs_dir,
            "existing_action": "replace",
        },
    )

    assert response.status_code == 500
    assert (workspace_song / "keep.txt").read_text(encoding="utf-8") == "original workspace"
    assert (simulator_song / f"{song_id}.tja").read_text(encoding="utf-8") == "original simulator chart"
    assert list((workspace_song.parent / "_failed_builds").glob(f"{song_id}_*"))


def test_web_wizard_preparation_failure_restores_archived_outputs(tmp_path, monkeypatch):
    client, cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"fake audio")
    song_id = "test-artist-test-track-auto"
    workspace_song = cfg.song_dir(song_id)
    workspace_song.mkdir(parents=True)
    (workspace_song / "keep.txt").write_text("original workspace", encoding="utf-8")
    songs_dir = Path(cfg.settings.opentaiko_songs_dir)
    simulator_root = server.resolve_opentaiko_box_dir(str(songs_dir))
    assert simulator_root is not None
    simulator_song = simulator_root / song_id
    simulator_song.mkdir(parents=True)
    (simulator_song / f"{song_id}.tja").write_text("original simulator chart", encoding="utf-8")

    def fail_manifest(*_args, **_kwargs):
        raise OSError("manifest write failed")

    monkeypatch.setattr("taikolab.song_setup.write_build_manifest", fail_manifest)

    response = client.post(
        "/api/wizard/build",
        json={
            "audio_path": str(audio),
            "title": "Test Track",
            "artist": "Test Artist",
            "songs_dir": cfg.settings.opentaiko_songs_dir,
            "existing_action": "replace",
        },
    )

    assert response.status_code == 500
    assert (workspace_song / "keep.txt").read_text(encoding="utf-8") == "original workspace"
    assert (simulator_song / f"{song_id}.tja").read_text(encoding="utf-8") == "original simulator chart"


def test_web_wizard_and_editor_routes_select_the_correct_page(tmp_path, monkeypatch):
    client, _cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)

    assert "wizard.js" in client.get("/").text
    assert "app.js" in client.get("/?song=artist-track-auto").text
    assert "app.js" in client.get("/console?song=artist-track-auto").text
    wizard_html = Path("src/taikolab/ui/static/wizard.html").read_text(encoding="utf-8")
    wizard_js = Path("src/taikolab/ui/static/wizard.js").read_text(encoding="utf-8")
    editor_js = Path("src/taikolab/ui/static/app.js").read_text(encoding="utf-8")
    assert 'id="existingChartModal"' in wizard_html
    assert "chooseExistingChartAction" in wizard_js
    assert "monitorBackgroundBuild" in wizard_js
    assert "restoreWizardSession();" in wizard_js
    assert "WIZARD_SESSION_KEY" in wizard_js
    assert 'document.getElementById("secVocalSens")?.addEventListener' in editor_js
    assert "function restoreEditorSliderSession()" in editor_js
    assert "await restoreEditorSliderSession();" in editor_js
    assert 'window.addEventListener("pagehide"' in editor_js
    assert "if (requested)" in editor_js
    assert "await loadSong(requested);" in editor_js


def test_workspace_song_list_includes_legacy_tja_charts(tmp_path, monkeypatch):
    client, cfg, _preferences = _client_with_preferences(tmp_path, monkeypatch)
    legacy_dir = Path(cfg.settings.workspace_dir) / "legacy-chart"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "legacy-chart.tja").write_text(
        "TITLE:Legacy Chart\nBPM:120\nCOURSE:Oni\nLEVEL:5\n#START\n1000,\n#END\n",
        encoding="utf-8",
    )

    listing = client.get("/api/songs")
    assert listing.status_code == 200
    assert listing.json()["tja_charts"] == [
        {"song_id": "legacy-chart", "filename": "legacy-chart.tja"}
    ]

    imported = client.post(
        "/api/workspace-tja/legacy-chart",
        params={"filename": "legacy-chart.tja"},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["title"] == "Legacy Chart"
    loaded = client.get(f"/api/imported/{imported.json()['import_id']}")
    assert loaded.status_code == 200
    assert loaded.json()["analysis_summary"]["title"] == "Legacy Chart"


def test_web_wizard_select_restore_preserves_valid_defaults():
    javascript = Path("src/taikolab/ui/static/wizard.js").read_text(encoding="utf-8")

    assert "control instanceof HTMLSelectElement" in javascript
    assert "if (![...control.options].some((option) => option.value === selected)) return;" in javascript
    assert 'selectValue("quietBehaviorSelect", "downbeat")' in javascript
    assert 'selectValue("rideModeSelect", "accents_and_solo")' in javascript


def test_web_wizard_profile_controls_are_connected_in_the_frontend():
    static_dir = Path("src/taikolab/ui/static")
    html = (static_dir / "wizard.html").read_text(encoding="utf-8")
    javascript = (static_dir / "wizard.js").read_text(encoding="utf-8")

    assert 'id="sliderProfileNameInput"' in html
    assert 'id="btnSaveProfile"' in html
    assert 'id="btnLoadProfile"' in html
    assert 'id="btnDeleteProfile"' in html
    assert "collectChartControls()" in javascript
    assert 'fetch(`/api/slider-profiles/${encodeURIComponent(name)}`' in javascript
