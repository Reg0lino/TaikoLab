"""Focused regression tests for the first editor correctness sprint."""
from pathlib import Path
import shutil
import subprocess
import pytest

from taikolab.arranger.chart_rebuild import _section_mask, _replace_section_measures
from taikolab.schemas import ChartDifficulty, ChartMeasure

ROOT = Path(__file__).resolve().parents[1]

def course(rows, counts=()):
    return ChartDifficulty(difficulty="oni", measures=[
        ChartMeasure(measure_idx=i, start_sec=i*2., end_sec=(i+1)*2., bpm=120,
                     notes=notes)
        for i, notes in enumerate(rows)], balloon_counts=list(counts))

def test_replace_scope_includes_rests_and_preserves_other_bars():
    old = course([[1,0,2,0], [1,2,1,2], [2,0,0,0]])
    fresh = course([[2,2,2,2], [0,1,0,0], [1,1,1,1]])
    mask = _section_mask(old.measures, [(2.,4.)])
    assert mask == {1}
    result = _replace_section_measures(old,fresh,mask)
    assert [m.notes for m in result.measures] == [[1,0,2,0],[0,1,0,0],[2,0,0,0]]
    assert [(m.start_sec,m.end_sec) for m in result.measures] == [(0,2),(2,4),(4,6)]

def test_reject_roll_crossing_replacement_boundary():
    old = course([[0,0,0,5],[0,8,0,0],[1,0,0,0]])
    fresh = course([[0,0,0,0],[1,0,0,0],[1,0,0,0]])
    with pytest.raises(ValueError,match="roll crosses"):
        _replace_section_measures(old,fresh,{1})

def test_balloon_counts_follow_retained_and_new_positions():
    old=course([[7,0,8,0],[7,0,8,0],[7,0,8,0]], [11,22,33])
    fresh=course([[7,0,8,0],[0,7,8,0],[7,0,8,0]], [44,55,66])
    result=_replace_section_measures(old,fresh,{1})
    assert result.balloon_counts == [11,55,33]

@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_js_editor_helpers():
    subprocess.run(["node",str(ROOT/"tests"/"editor_correctness_sprint.cjs")],check=True)
