from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from taikolab.schemas import TaikoChart,ChartMeasure,ChartDifficulty
from taikolab.exporters.chart_snapshot import (
    SNAPSHOT,write_workspace_snapshot,read_workspace_snapshot,restore_legacy_chart,
)

def fixture():
    return TaikoChart(title="Test",subtitle="Artist",wave_filename="audio.wav",base_bpm=120,
        offset_sec=.12,courses=[ChartDifficulty(difficulty="oni",measures=[
            ChartMeasure(measure_idx=0,start_sec=.1,end_sec=2.1,bpm=120,notes=[1,0,2,0],scroll=1.2),
            ChartMeasure(measure_idx=1,start_sec=2.1,end_sec=4.1,bpm=120,notes=[1,2,0,2],scroll=1.2),
        ])])

def test_snapshot_exact_roundtrip_and_external_edit():
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)/"demo";folder.mkdir()
        (folder/"analysis.json").write_text("{}")
        tja=folder/"demo.tja";tja.write_text("original")
        chart=fixture()
        write_workspace_snapshot(chart,tja)
        assert read_workspace_snapshot(tja)==chart
        tja.write_text("externally edited")
        assert read_workspace_snapshot(tja) is None
        assert tja.read_text()=="externally edited"
        (folder/SNAPSHOT).write_text("broken")
        assert read_workspace_snapshot(tja) is None

def test_draft_tja_does_not_replace_snapshot():
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)/"demo";folder.mkdir()
        (folder/"analysis.json").write_text("{}")
        tja=folder/"project.draft.tja";tja.write_text("draft")
        write_workspace_snapshot(fixture(),tja)
        assert not (folder/SNAPSHOT).exists()

def test_legacy_geometry_restore_keeps_published_notes():
    chart=fixture()
    for m in chart.courses[0].measures:
        m.start_sec+=.02;m.end_sec+=.02;m.scroll=.6
    slots=[NS(start_sec=.1,end_sec=2.1,numerator=4,denominator=4,bpm=120),
           NS(start_sec=2.1,end_sec=4.1,numerator=4,denominator=4,bpm=120)]
    ov=NS(trim_end_sec=None,outro_bars=0,audio_fade_duration_sec=None)
    cfg=NS(normalize_scroll_on_bpm_change=False,target_highway_speed=101.343)
    out,matched=restore_legacy_chart(chart,slots,ov,cfg)
    assert matched
    assert out==fixture()
    slots[1].numerator=5
    out,matched=restore_legacy_chart(chart,slots,ov,cfg)
    assert not matched
    assert out.courses[0].measures[0].start_sec==chart.courses[0].measures[0].start_sec
    assert out.courses[0].measures[0].notes==chart.courses[0].measures[0].notes

def test_published_writer_creates_exact_sidecar():
    from taikolab.exporters.tja_writer import write_tja_file
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)/"demo";folder.mkdir()
        (folder/"analysis.json").write_text("{}")
        tja=folder/"demo.tja"
        chart=fixture()
        write_tja_file(chart,tja)
        assert read_workspace_snapshot(tja)==chart
        before=tja.read_bytes()
        chart.title="Do not overwrite"
        write_tja_file(chart,tja,create_only=True)
        assert tja.read_bytes()==before
        assert read_workspace_snapshot(tja).title=="Test"
