"""Regression tests for native close guard and matrix-only dismissal."""
import ast
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src/taikolab/ui"
STATIC = UI / "static"

def _exercise_native_close(answer, matrix_open=False):
    tree = ast.parse((UI / "desktop.py").read_text(encoding="utf-8"))
    handler = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "on_closing")
    events = []
    root = SimpleNamespace(destroy=lambda: events.append("destroy root"))
    def ask(*args, **kwargs):
        assert kwargs["parent"] is root
        assert kwargs["default"] == "no"
        assert kwargs["icon"] == "warning"
        assert "Unsaved" in args[1]
        assert ("Section Matrix" in args[1]) == matrix_open
        events.append("prompt")
        return answer
    scope = {
        "matrix_open": matrix_open,
        "root": root,
        "messagebox": SimpleNamespace(askyesno=ask, NO="no", WARNING="warning"),
        "server": SimpleNamespace(stop=lambda: events.append("stop server")),
        "webview": SimpleNamespace(destroy_webview=lambda: events.append("destroy webview")),
    }
    exec(compile(ast.Module(body=[handler], type_ignores=[]), "<close handler>", "exec"), scope)
    scope["on_closing"]()
    return events

def test_native_close_cancel_keeps_window_and_server():
    assert _exercise_native_close(False) == ["prompt"]

def test_native_close_confirm_shuts_down():
    assert _exercise_native_close(True) == ["prompt", "destroy webview", "stop server", "destroy root"]

def test_matrix_close_is_local_and_guards_unapplied_rows():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    close = js.split("async function closeSectionMatrix() {", 1)[1].split('document.getElementById("btnCloseSectionMatrix").addEventListener', 1)[0]
    assert "hasPendingMatrixEdits()" in close
    assert 'answer !== "discard"' in close
    assert 'matrixModal.classList.add("hidden")' in close
    assert "window.close" not in close
    assert "chartBuilderDraft || hasPendingMatrixEdits()" in js
    assert 'el.addEventListener("input", markDirty)' in js

def test_matrix_close_and_highway_visuals():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert '✕ Close Matrix' in html
    assert '#btnCloseSectionMatrix' in css and '#e21c32' in css
    assert 'blackHighway = document.body.dataset.theme === "taiko-dark"' in js
    assert 'blackHighway ? "#111111"' in js
    assert 'blackHighway ? "#090909"' in js


def test_native_exit_mentions_matrix_only_when_open():
    assert _exercise_native_close(False, matrix_open=True) == ["prompt"]
    assert _exercise_native_close(False, matrix_open=False) == ["prompt"]
