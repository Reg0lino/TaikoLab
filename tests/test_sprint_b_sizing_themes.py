"""Sprint B tests: UI scale & theme preferences, Wizard screen clamping, and OpenTaiko/YataiDON verbiage."""

import tkinter as tk
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from taikolab.config import load_config
from taikolab.ui.server import create_app
from taikolab.ui.tja_editor import load_tja
from taikolab.ui.wizard import TaikoWizard


def test_ui_scale_and_theme_preferences_api(tmp_path, monkeypatch):
    cfg = load_config("punk_gallop")
    fake_root = tmp_path / "proj"
    (fake_root / "configs").mkdir(parents=True)
    cfg.root_dir = fake_root

    monkeypatch.setattr("taikolab.ui.server.load_config", lambda preset=None: cfg.model_copy(deep=True))

    app = create_app()
    client = TestClient(app)

    r0 = client.get("/api/ui-preferences")
    assert r0.status_code == 200
    assert r0.json()["ui_scale"] == "100"
    assert r0.json()["ui_webview_zoom"] == 1.0
    assert r0.json()["ui_theme"] == "taiko-dark"

    r1 = client.post("/api/ui-preferences", json={"ui_scale": "80", "ui_theme": "crimson"})
    assert r1.status_code == 200
    assert r1.json()["ui_scale"] == "80"
    assert r1.json()["ui_theme"] == "crimson"
    zoom_response = client.post("/api/ui-preferences", json={"ui_webview_zoom": 1.25})
    assert zoom_response.status_code == 200
    assert zoom_response.json()["ui_webview_zoom"] == 1.25
    for zoom in (0.25, 5.0):
        response = client.post("/api/ui-preferences", json={"ui_webview_zoom": zoom})
        assert response.status_code == 200
        assert response.json()["ui_webview_zoom"] == zoom
    for invalid_zoom in (0.24, 5.01, "invalid"):
        response = client.post("/api/ui-preferences", json={"ui_webview_zoom": invalid_zoom})
        assert response.status_code == 422
    for scale in ("60", "80", "100", "120", "140"):
        response = client.post("/api/ui-preferences", json={"ui_scale": scale})
        assert response.status_code == 200
        assert response.json()["ui_scale"] == scale
    light = client.post("/api/ui-preferences", json={"ui_theme": "taiko-light"})
    assert light.status_code == 200
    assert light.json()["ui_theme"] == "taiko-light"
    legacy_dark = client.post("/api/ui-preferences", json={"ui_theme": "midnight"})
    assert legacy_dark.status_code == 200
    assert legacy_dark.json()["ui_theme"] == "taiko-dark"

    r2 = client.post("/api/ui-preferences", json={"ui_scale": "invalid_scale"})
    assert r2.status_code == 422

    r3 = client.get("/api/ui-preferences")
    assert r3.json()["ui_scale"] == "140"
    assert r3.json()["ui_theme"] == "taiko-dark"


def test_web_ui_themes_scales_and_verbiage():
    static_dir = Path("src/taikolab/ui/static")
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    css = (static_dir / "styles.css").read_text(encoding="utf-8")
    js = (static_dir / "app.js").read_text(encoding="utf-8")
    wizard_html = (static_dir / "wizard.html").read_text(encoding="utf-8")
    wizard_js = (static_dir / "wizard.js").read_text(encoding="utf-8")
    scene_presets_js = (static_dir / "scene-presets.js").read_text(encoding="utf-8")

    assert 'data-theme="taiko-dark"' in html
    assert "Export to OpenTaiko / YataiDON" in html
    assert 'class="card tap-bar"' not in html

    assert 'color-scheme:dark' in css
    assert '--bg:#080808' in css
    assert 'data-theme="taiko-dark"' in wizard_html
    for scale in ("100", "80", "60", "120", "140"):
        assert f'body.wizard-page[data-scale="{scale}"]' in css

    assert "applyUiTheme" in js
    assert "applyEditorWebviewZoom" in js
    assert "if (start.key === end.key)" in js
    assert "Math.round(rawCount)" in js
    assert 'data-webview-zoom="in"' in html
    assert 'data-webview-zoom="out"' in html
    assert 'data-webview-zoom="reset"' in html
    assert "taikolabSetZoomFactor" in js
    assert "OpenTaiko / YataiDON" in js
    assert "/api/client-log" in js
    assert ".bottom-grid { display: grid; grid-template-columns: minmax(360px, 0.88fr) minmax(520px, 1.12fr);" in css
    assert ".inspector-group-grid label { white-space: nowrap; }" in css
    assert ".inspector-slider-field .slider-header-row > label { display: block;" in css
    assert 'for="secVocalMin"' in html
    assert 'for="secCymbalSens"' in html
    assert ".section-list-header strong {" in css
    assert "font-size: 14px;" in css
    assert 'document.body.dataset.theme = "taiko-dark"' in js
    assert 'class="wizard-page"' in wizard_html
    assert 'id="scaleSelect"' not in wizard_html
    assert 'id="scenePresetSelect" class="scene-preset-select"' in wizard_html
    for action in ("in", "out", "reset"):
        assert f'data-webview-zoom="{action}"' in wizard_html
    assert "ui_webview_zoom" in wizard_js
    assert "taikolab-webview-zoom" in wizard_js
    assert "/static/scene-presets.js" in wizard_html
    assert "/static/scene-presets.js" in html
    expected_scene_labels = {
        "": "Auto / Default",
        "(Auto / None)": "Auto / Default",
        "MARIO": "Super Mario",
        "TOHO": "Touhou Project",
        "MIKU": "Hatsune Miku",
        "IA": "Virtual Singer IA",
        "GUMI": "GUMI Vocaloid",
        "IMAS": "THE iDOLiM@STER",
        "IMAS_CG": "iDOLiM@STER Cinderella Girls",
        "IMAS_ML": "iDOLiM@STER Million Live",
        "IMAS_SIDEM": "iDOLiM@STER SideM",
        "LOVELIVE": "Love Live Franchise",
        "YOKAI": "Yo-kai Watch",
        "YOKAI_MATSURI": "Yo-kai Festival",
        "YOKAI_HATSUKOI": "Yo-kai Hatsukoi",
        "YOKAI_TOKOROTEN": "Yo-kai Tokoroten",
        "YOKAI_YOUGOTA": "Yo-kai Yougota",
        "MH3RD": "Monster Hunter Portable 3rd",
        "MH3G": "Monster Hunter 3G",
        "DQ10": "Dragon Quest X",
        "PZD": "Puzzle & Dragons",
        "BUTTOBURST": "Buttoburst Battle",
        "TONKATSUDJ": "Tonkatsu DJ Agetarou",
        "TOUKEN": "Touken Ranbu",
        "TT": "Taiko TT",
        "YMCK": "YMCK Chiptune",
        "I7ID7": "IDOLiSH7 Unit",
        "I7NATSU": "IDOLiSH7 Natsu",
        "I7REV": "Re:vale Unit",
        "I7TRI": "TRIGGER Unit",
        "OSHIRI": "Butt Detective",
        "GB": "Granblue / GB",
        "CLOUDS": "Sky & Clouds",
        "__custom__": "Custom",
    }
    for tag, label in expected_scene_labels.items():
        property_key = f'"{tag}"' if tag in ("", "(Auto / None)") else tag
        assert f'{property_key}: "{label}"' in scene_presets_js
    assert "uiScaleSelect" not in html
    assert "topScaleSelect" not in html


def test_wizard_themes_and_scale_clamping(monkeypatch):
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tk display not available in headless environment")

    monkeypatch.setattr("taikolab.ui.wizard.load_wizard_preferences", lambda *a, **kw: {"ui_scale": "80", "ui_theme": "emerald"})
    monkeypatch.setattr("taikolab.ui.wizard.save_wizard_preferences", lambda *a, **kw: None)

    try:
        wiz = TaikoWizard(root)
        assert wiz.ui_scale.get() == "80%"
        assert wiz.ui_theme.get() == "Emerald Studio"
        wiz.ui_scale.set("60%")
        wiz.ui_theme.set("Crimson Arcade")
        wiz._on_display_pref_changed()
        assert wiz._active_scale_spec()["font"] == 7
        assert wiz._active_theme_spec()["accent"] == "#ff5c6c"
        wiz.ui_scale.set("140%")
        assert wiz._active_scale_spec()["font"] == 14
    finally:
        root.destroy()


def test_deployment_auto_builder_shortcut_uses_current_ui():
    desktop_source = Path("src/taikolab/ui/desktop.py").read_text(encoding="utf-8")
    package_script = Path("scripts/create_deployment_zip.ps1").read_text(encoding="utf-8")
    shortcut_script = Path("scripts/create_taikolab_shortcut.ps1").read_text(encoding="utf-8")
    setup_script = Path("scripts/setup_deployment.ps1").read_text(encoding="utf-8")
    update_script = Path("scripts/update_deployment.ps1").read_text(encoding="utf-8")
    desktop_launcher = Path("scripts/run_desktop.ps1").read_text(encoding="utf-8")
    root_launcher = Path("launch.ps1").read_text(encoding="utf-8")
    app_launcher = Path("run_app.bat").read_text(encoding="utf-8")
    icon_path = Path("src/taikolab/ui/static/assets/icon.ico")

    assert icon_path.is_file()
    assert r"scripts\run_desktop.ps1" in app_launcher
    assert r'"scripts\run_desktop.ps1"' in package_script
    assert r'"src\taikolab\ui\static\assets\icon.ico"' in package_script
    assert r'"scripts\create_taikolab_shortcut.ps1"' in package_script
    assert "run_app.bat" in shortcut_script
    assert '$Shortcut.TargetPath = $Launcher' in shortcut_script
    assert 'Replace it? (Y/N)' in shortcut_script
    assert "Existing shortcut left unchanged." in shortcut_script
    assert "IconLocation" in shortcut_script
    assert "create_taikolab_shortcut.ps1" in setup_script
    assert "Create a TaikoLab desktop shortcut? (Y/N)" in setup_script
    assert "Skipping desktop shortcut creation." in setup_script
    assert "if ($CreateShortcut)" in setup_script
    assert "if (-not $Update)" in setup_script
    assert "Skipping desktop shortcut prompt during dependency update." in setup_script
    assert "releasedraft1.txt" in package_script
    assert "README2.md" in package_script
    assert '.env.example' in package_script
    assert "(?!example$)" in package_script
    assert 'Join-Path $Root "scripts\\run_desktop.ps1"' in setup_script
    assert '$Branch = "master"' in update_script
    assert '"scripts\\run_desktop.ps1"' in update_script
    assert "-m taikolab.ui.desktop" in desktop_launcher
    assert "scripts\\run_desktop.ps1" in root_launcher
    assert "Start-Process" not in root_launcher
    assert "TkWebview(root)" in desktop_source


def test_community_tja_multiline_numeric_course_and_code9(tmp_path):
    tja_path = tmp_path / "community.tja"
    tja_path.write_text(
        "TITLE:Community Song\n"
        "BPM:150\n"
        "WAVE:song.ogg\n"
        "OFFSET:-0.5\n"
        "COURSE:3\n"
        "LEVEL:8\n"
        "BALLOON:10\n"
        "#START\n"
        "#GOGOSTART\n"
        "1020\n"
        "1020, // multi-line measure\n"
        "90008000, // code 9 balloon\n"
        "#GOGOEND\n"
        "#END\n",
        encoding="utf-8",
    )
    doc = load_tja(tja_path)
    assert doc.chart.courses[0].difficulty == "oni"
    assert len(doc.chart.courses[0].measures) == 2
    assert doc.chart.courses[0].measures[0].notes == [1, 0, 2, 0, 1, 0, 2, 0]
    assert doc.chart.courses[0].measures[1].notes[0] == 9
