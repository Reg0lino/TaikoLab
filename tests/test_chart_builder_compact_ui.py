from pathlib import Path
import re
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/taikolab/ui/static"

class ChartBuilder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.controls = []
        self.labels = set()
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        ident = attrs.get("id")
        if ident:
            assert ident not in self.ids, f"duplicate id {ident}"
            self.ids[ident] = attrs
        if tag in ("button", "select", "input"):
            self.controls.append((tag, attrs))
        if tag == "label" and "for" in attrs:
            self.labels.add(attrs["for"])

def _read():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    card = re.search(r'<section id="chartControlsCard"[^>]*>.*?</section>',index,re.S).group()
    parser = ChartBuilder()
    parser.feed(card)
    return card, parser

def test_compact_builder_all_controls_have_tooltips():
    _, parser = _read()
    assert len(parser.controls) >= 50
    assert all(attrs.get("title") for _, attrs in parser.controls)
    sliders = [attrs["id"] for tag, attrs in parser.controls if attrs.get("type") == "range"]
    assert len(sliders) >= 28
    assert set(sliders) <= parser.labels

def test_compact_builder_preserves_actions_and_defaults():
    card, parser = _read()
    for key in ("btnPreviewChartBuilder","btnDiscardChartBuilder","btnRebuildWholeChart",
                "btnExpandChartGroups","btnCollapseChartGroups","sliderProfileSelect",
                "btnSaveSliderProfile","btnDeleteSliderProfile","ctrlCoursePolicy","ctrlHonorSectionSources"):
        assert key in parser.ids
    assert "checked" not in parser.ids["chkChartBuilderLive"]
    assert "disabled" in parser.ids["btnPreviewChartBuilder"]
    assert "disabled" in parser.ids["btnDiscardChartBuilder"]
    assert card.index('id="btnRebuildWholeChart"') < card.index('class="chart-builder-groups cb-workbench"')
    for group in ("course","blend","profiles","patterns","drums","instrument","expression"):
        assert f'class="chart-builder-group cb-{group}' in card

def test_compact_builder_patterns_and_responsiveness():
    card, _ = _read()
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    assert card.count('class="cb-pattern"') >= 10
    assert 'data-source-pattern="DDKKDDKK"' in card
    assert 'data-source-pattern="DDKDDK"' in card
    assert 'class="cb-note-legend"' in card
    assert 'TaikoLab compact Chart Builder v1' in css
    assert '#chartControlsCard .cb-workbench' in css
    assert '@media (max-width:1120px)' in css
