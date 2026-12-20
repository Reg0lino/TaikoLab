from pathlib import Path
from html.parser import HTMLParser
from collections import Counter

from taikolab.config import load_wizard_preferences, save_wizard_preferences

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/taikolab/ui/static"

class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.titles = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
            if "title" in a:
                self.titles[a["id"]] = a["title"]

def parsed(name):
    result = Controls()
    result.feed((STATIC / name).read_text(encoding="utf-8"))
    return result

def test_matrix_and_tooltips():
    editor = parsed("index.html")
    builder = parsed("wizard.html")
    for page in (editor, builder):
        assert not [key for key, count in Counter(page.ids).items() if count > 1]
    assert {"btnMatrixMaximize", "matrixColumnView", "matrixBaselineLabel", "sectionInspectorScope",
            "sectionMatrixBody", "btnPreviewSectionMatrix", "btnSaveSectionMatrixPrompt"}.issubset(editor.ids)
    assert "Eligibility" in builder.titles["quadsOniInput"]
    assert "inherit" in editor.titles["secQuadDensity"]
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    assert ".matrix-maximized" in css and "position:sticky; left:0" in css

def test_zoom_preferences_are_independent(tmp_path):
    save_wizard_preferences(tmp_path, ui_webview_zoom=1.3, ui_theme="taiko-dark")
    save_wizard_preferences(tmp_path, ui_builder_webview_zoom=1.4)
    save_wizard_preferences(tmp_path, ui_editor_webview_zoom=1.1)
    pref = load_wizard_preferences(tmp_path)
    assert pref["ui_webview_zoom"] == 1.3
    assert pref["ui_builder_webview_zoom"] == 1.4
    assert pref["ui_editor_webview_zoom"] == 1.1
    assert pref["ui_theme"] == "taiko-dark"
