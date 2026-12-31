from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/taikolab/ui/static"

class StudioParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.tabs = []
        self.patterns = []
        self.course_sources = []
        self.ranges = []
        self.resets = []
        self.matrix = 0

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        if "data-tab" in values:
            self.tabs.append(values["data-tab"])
        if "data-pattern-spec" in values:
            self.patterns.append(values["data-pattern-spec"])
        if "data-rhythm-mode" in values:
            self.course_sources.append(values["data-rhythm-mode"])
        if tag == "input" and values.get("type") == "range":
            self.ranges.append(values["id"])
        if tag == "button" and "data-reset" in values:
            self.resets.append(values["data-reset"])
        if tag == "table" and "course-matrix" in values.get("class","").split():
            self.matrix += 1

def test_wizard_controls_and_matrix_remain_available():
    page = StudioParser()
    page.feed((STATIC / "wizard.html").read_text(encoding="utf-8"))
    assert not [key for key, count in Counter(page.ids).items() if count > 1]
    assert page.matrix == 1 and not page.tabs
    # Routes have their own reset-weights controls, and burst ceiling uses its
    # profile/global default. Every other static slider has a dedicated reset.
    shared = {"midiRoutingDevelopment", "midiRoutingPhrasing", "midiRoutingSupport",
              "midiRoutingSustain", "burstCeilingInput"}
    assert set(page.ranges) - shared == {key + "Input" for key in page.resets}
    assert not [key for key, count in Counter(page.resets).items() if count > 1]
    for course in ("Easy", "Normal", "Hard", "Oni", "Ura"):
        for prefix in ("density", "rolls", "triples", "doubles", "quads"):
            assert f"{prefix}{course}Input" in page.ids
        assert f"follow{course}Select" in page.ids
        assert f"policy{course}Select" in page.ids
        assert f"follow{course}Select" in page.course_sources
    assert {"activeWorkspaceLabel", "btnNewWorkspace", "btnOpenConsole", "titleInput", "artistInput",
            "monitorDrawer", "exportSettingsDrawer"}.issubset(page.ids)

def test_preview_patterns_come_from_generation_rules():
    page = StudioParser()
    page.feed((STATIC / "wizard.html").read_text(encoding="utf-8"))
    generator = (ROOT / "src/taikolab/arranger/groove_triples.py").read_text(encoding="utf-8")
    assert len(page.patterns) == 8
    for pattern in page.patterns:
        assert len(pattern) == 8
        assert set(pattern) <= {"a", "b", "_"}
        assert f'"{pattern}"' in generator
    assert {"a_a_aabb", "a_a_abab", "a_aabbaa", "a_abbaab"}.issubset(page.patterns)
