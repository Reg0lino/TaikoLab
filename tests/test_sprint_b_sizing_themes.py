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
    assert r0.json()["ui_theme"] == "taiko-dark"

    r1 = client.post("/api/ui-preferences", json={"ui_scale": "80", "ui_theme": "crimson"})
    assert r1.status_code == 200
    assert r1.json()["ui_scale"] == "80"
    assert r1.json()["ui_theme"] == "crimson"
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

    assert 'id="uiScaleSelect"' in html
    assert 'id="uiThemeSelect"' in html
    assert "Export to OpenTaiko / YataiDON" in html
    assert 'class="card tap-bar"' not in html

    for theme in ("obsidian", "crimson", "emerald"):
        assert f'body[data-theme="{theme}"]' in css
    for scale in ("100", "80", "60", "120", "140"):
        assert f'body[data-scale="{scale}"]' in css

    assert "applyUiScaleAndTheme" in js
    assert "OpenTaiko / YataiDON" in js
    assert "/api/client-log" in js
    assert ".bottom-grid { display: grid; grid-template-columns: minmax(360px, 0.88fr) minmax(520px, 1.12fr);" in css
    assert ".inspector-group-grid label { white-space: nowrap; }" in css
    assert ".inspector-slider-field .slider-header-row > label { display: block;" in css
    assert 'for="secVocalMin"' in html
    assert 'for="secCymbalSens"' in html
    assert ".section-list-header strong {" in css
    assert "font-size: 28px;" in css
    assert 'id="topScaleSelect"' in html
    assert 'id="topThemeSelect"' in html
    assert 'value="120">120%' in html
    assert 'value="140">140%' in html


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
