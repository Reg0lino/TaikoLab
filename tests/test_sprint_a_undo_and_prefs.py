"""Sprint A tests: Multi-step Undo/Redo contracts, Top Menu Bar, History Limit persistence, and check_env sync."""

from pathlib import Path
from fastapi.testclient import TestClient

from taikolab.config import load_config
from taikolab.ui.server import create_app


def test_ui_preferences_partial_updates_and_clamping(tmp_path, monkeypatch):
    cfg = load_config("punk_gallop")
    fake_root = tmp_path / "proj"
    (fake_root / "configs").mkdir(parents=True)
    cfg.root_dir = fake_root

    monkeypatch.setattr("taikolab.ui.server.load_config", lambda preset=None: cfg.model_copy(deep=True))

    app = create_app()
    client = TestClient(app)

    # Defaults
    r0 = client.get("/api/ui-preferences")
    assert r0.status_code == 200
    assert r0.json()["hit_click_offset_ms"] == 0.0
    assert r0.json()["undo_history_limit"] == 50

    # Set click offset first
    r1 = client.post("/api/ui-preferences", json={"hit_click_offset_ms": -14})
    assert r1.status_code == 200
    assert r1.json()["hit_click_offset_ms"] == -14.0
    assert r1.json()["undo_history_limit"] == 50

    # Partial update: set undo_history_limit without clobbering hit_click_offset_ms
    r2 = client.post("/api/ui-preferences", json={"undo_history_limit": 85})
    assert r2.status_code == 200
    assert r2.json()["hit_click_offset_ms"] == -14.0
    assert r2.json()["undo_history_limit"] == 85

    # Clamping bounds (5..100)
    r3 = client.post("/api/ui-preferences", json={"undo_history_limit": 250})
    assert r3.status_code == 200
    assert r3.json()["undo_history_limit"] == 100

    r4 = client.post("/api/ui-preferences", json={"undo_history_limit": 1})
    assert r4.status_code == 200
    assert r4.json()["undo_history_limit"] == 5


def test_menubar_and_robust_undo_contracts():
    static_dir = Path("src/taikolab/ui/static")
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    css = (static_dir / "styles.css").read_text(encoding="utf-8")
    js = (static_dir / "app.js").read_text(encoding="utf-8")

    for dom_id in ("menuFile", "menuEdit", "menuView", "menuSettings", "menuUndo", "menuRedo", "undoHistoryLimitInput"):
        assert dom_id in html
    assert ".menubar" in css

    assert "activeDifficulty: diff" in js
    # Transactional editing snapshots the entire chart, not just its courses.
    assert "chartSnapshot:" in js
    assert "snapshot.chartSnapshot" in js
    assert "state.data.chart = JSON.parse(JSON.stringify(snapshot.chartSnapshot))" in js
    assert "snapshot.coursesSnapshot" in js  # legacy in-memory snapshots remain readable
    assert "snapshot.activeDifficulty" in js
    assert "maxEditHistory:" in js
    assert "_pendingSliderSnapshot:" in js
    assert "persistUndoHistoryLimit" in js


def test_check_env_uses_stdin_pipe():
    ce = Path("deployment/check_env.ps1").read_text(encoding="utf-8")
    assert "$DiagnosticCode | & $Python -" in ce
    assert "& $Python -c $DiagnosticCode" not in ce
