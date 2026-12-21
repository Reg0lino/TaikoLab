"""Control direction, persistence and the two cymbal routing fixes."""
import shutil
import subprocess
from pathlib import Path
import pytest
from taikolab.arranger.mapper_drums import map_drum_hits
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.config import AppConfig, GlobalSettings, HoriProfile, GenrePreset
from taikolab.schemas import DrumHit, SongOverrides

STATIC=Path(__file__).resolve().parents[1]/"src"/"taikolab"/"ui"/"static"

def test_raw_threshold_roundtrip():
    node=shutil.which("node")
    if not node: pytest.skip("Node.js not installed; standalone JS check included.")
    script=r"""
const assert=require("node:assert/strict");
require(process.argv[1]);
const c=globalThis.TaikoControlUI;
for(const [ids,lo,hi,step] of [
 [["bigNoteInput","ctrlBigNote","secBigNoteThresh"],.60,.98,.02],
 [["vocalMinInput","ctrlVocalMin","secVocalMin"],.15,.84,.03],
 [["guitarMinInput","ctrlGuitarMin","secGuitarMin"],.20,.89,.03]
]) for(const id of ids){
 assert.equal(c.display(id,hi),lo);
 assert.equal(c.display(id,lo),hi);
 for(let k=0;k<=Math.round((hi-lo)/step);k++){
 const raw=Number((lo+k*step).toFixed(2));
 assert.equal(c.raw(id,c.display(id,raw)),raw);
 }
 assert.equal(c.format(id,lo),"0%");
 assert.equal(c.format(id,hi),"100%");
 if(id.startsWith("sec")){
 const auto=Number((lo-step).toFixed(2));
 assert.equal(c.raw(id,c.display(id,auto)),auto);
 assert.equal(c.display(id,null),auto);
 assert.equal(c.format(id,auto),"Auto");
 }
}
assert.equal(c.raw("highwaySpeedInput",209),209);
"""
    subprocess.run([node,"-e",script,str(STATIC/"control-mapping.js")],check=True)

def test_layout_and_themes():
    for file,ids in {
       "wizard.html":["wizardTomControls","hihatModeSelect","rideModeSelect","cymbalSensInput","bigNoteInput","chkBigNotes","chkFoldBlasts","vocalMinInput","guitarMinInput","quietThreshInput","chkSelectivePhrase"],
       "index.html":["ctrlTomControls","secTomControls","ctrlHihatMode","ctrlRideMode","secRideMode","ctrlCymbalSens","secCymbalSens","ctrlBigNote","secBigNoteThresh","ctrlEnableBigNotes","secBigNotes","secFoldRolls","ctrlFoldBlasts","secMaxNps"],
    }.items():
        text=(STATIC/file).read_text(encoding="utf-8")
        for id in ids:
            assert text.count(f'id="{id}"')==1
        for theme in ("red-dark","blue-dark","green-dark"):
            assert f'value="{theme}"' in text
        assert "Drum mapping" in text
        assert "control-mapping.js?v=1" in text
    js=(STATIC/"wizard.js").read_text(encoding="utf-8")
    assert "String(TaikoControlUI.raw(control.id, control.value))" in js
    assert "TaikoControlUI.display(id, numericValue)" in js

def setup_mapping(scale=1.0, ride="full_kat"):
    slots=[MeasureSlot(0,0,2,120,4,4,16)]
    plan=MeasurePlan(0,"drums",difficulty="oni",course_source_mode="drums",
                     cymbal_sensitivity=scale,ride_cymbal_mode=ride)
    cfg=AppConfig(root_dir=Path("."),settings=GlobalSettings(),hori=HoriProfile(),
                  preset=GenrePreset(name="test",enable_big_notes=False,
                      drum_mapping={"kick":"don","snare":"kat","tom":"don","crash":"kat","hihat":"kat","ride":"kat"}))
    ov=SongOverrides(song_id="test",enable_big_notes=False,hihat_mode="full")
    hits=[DrumHit(time_sec=t,drum_class=cls,velocity=.8,source="tab")
          for t,cls in [(0,"kick"),(.5,"snare"),(1,"tom"),(1.25,"crash"),(1.5,"ride"),(1.75,"hihat")]]
    return hits,slots,[plan],cfg,ov

def test_zero_cymbals_does_not_mute_other_drums():
    hits,slots,plans,cfg,ov=setup_mapping(0)
    got=map_drum_hits(hits,slots,plans,cfg,ov)
    assert {(m,s) for (m,s) in got} == {(0,0),(0,4),(0,8)}

def test_ignore_ride_is_not_rescued():
    hits,slots,plans,cfg,ov=setup_mapping(1,"ignore")
    got=map_drum_hits([hits[4]],slots,plans,cfg,ov)
    assert not got
