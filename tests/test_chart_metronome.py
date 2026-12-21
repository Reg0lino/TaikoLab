"""Frontend wiring and optional executable transport-clock tests."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "taikolab" / "ui" / "static"


def test_metronome_is_independent_and_uses_visible_measure_grid():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="metronomeMode"' in html
    assert 'id="metronomeVol"' in html
    assert html.index("chart-metronome.js") < html.index("app.js?v=")
    assert "TaikoChartMetronome.buildTicks(course.measures, mode, startAt, endAt)" in js
    assert "updateChartMetronome(course, mStartAt, mEndAt, offsetDelta)" in js
    assert "osc.connect(gain).connect(metronomeMasterGain)" in js
    assert 'wavesurfer.on("pause", resetChartMetronome)' in js
    assert "Chart Rebuilder" in html


def test_pattern_preview_has_contained_responsive_strip():
    css = (STATIC / "pattern-visuals.css").read_text(encoding="utf-8")
    assert ".cb-pattern .dna-pattern-strip" in css
    assert "grid-auto-columns:minmax(0,1fr)" in css
    assert "overflow:hidden" in css


def test_js_metronome_clock():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js unavailable; frontend clock tests run separately.")
    subprocess.run([node, str(ROOT / "tests" / "test_chart_metronome.js")], check=True)
