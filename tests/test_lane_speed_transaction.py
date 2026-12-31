"""UI regression: direct lane speed and accessible pending Chart Builder."""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/taikolab/ui/static"

def _js():
    return (STATIC / "app.js").read_text(encoding="utf-8")

def test_lane_speed_no_staging_or_rebuild():
    js = _js()
    block = js.split("function laneSpeedEditable() {",1)[1].split('TaikoControlUI.bindBig("ctrlEnableBigNotes"',1)[0]
    assert "stageChartControl(" not in block
    assert "beginChartBuilderDraft(" not in block
    assert "rebuildChart(" not in block
    assert 'saveUndoPoint("Highway speed")' in block
    assert 'setCourseHighwayTarget(state.data.overrides,document.getElementById("diffSelect").value,speed)' in block
    assert "state.previewHighwaySpeed = speed" in block
    assert "state.previewHighwaySpeed\n      ??" in js
    assert "stageChartControl(inputId)" in js  # actual builder still stages

def test_pending_builder_can_be_reopened_and_discarded():
    js = _js()
    toggle = js.split("async function toggleChartBuilder() {",1)[1].split('document.getElementById("btnExpandChartGroups")',1)[0]
    assert 'result === "discard"' in toggle
    assert "discardChartBuilderDraft();" in toggle
    assert "if (chartBuilderDraft.applying)" in toggle
    assert 'if (draft && (!draft.studioHandoff || draft.studioHandoff.showControls)) setChartBuilderVisible(true)' in js
    assert "#btnToggleChartControls,#menuToggleSliders" in js
    assert 'if (target.closest("#laneHighwaySpeed")) return false' in js
    assert "Discard the stale settings" in js

def test_lane_speed_and_builder_close_behavior():
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("Node is optional; source checks still run")
    js = _js()
    lane = js[js.index("function laneSpeedEditable() {"):js.index('TaikoControlUI.bindBig("ctrlEnableBigNotes"')]
    speed = js[js.index("function courseHighwayTarget("):js.index("function effectiveHighwaySpeedForMeasure(")]
    toggle = js[js.index("function setChartBuilderVisible("):js.index('document.getElementById("btnExpandChartGroups")')]
    harness = r'''
const assert = require("assert");
const fields = new Map();
const document = {getElementById(id) {
  if(!fields.has(id)){
    const classes=new Set(id==="chartControlsCard"?["hidden"]:[]);
    fields.set(id,{value:id==="diffSelect"?"oni":"101",min:"70",max:"280",textContent:"",events:{},
      classList:{contains:k=>classes.has(k),toggle:(k,v)=>{if(v)classes.add(k);else classes.delete(k);}},
      setAttribute(){}, addEventListener(k,f){this.events[k]=f;}});
  }
  return fields.get(id);
}};
const DEFAULT_HIGHWAY_SPEED=101.343;
const state={data:{overrides:{target_highway_speed:101.343,target_highway_speed_by_course:{hard:150}},chart:{notes:[1,2,3]}},previewHighwaySpeed:null,editSeq:0};
let chartBuilderDraft=null, editorBusy=false, undo=[], discarded=0, answer="cancel", warnings=[];
function saveUndoPoint(label){undo.push([label,courseHighwayTarget(state.data.overrides)]);}
function getVisibleChartBuilderPreview(){return null;}
function showToast(msg){warnings.push(msg);}
async function labDialog(){return answer;}
function discardChartBuilderDraft(){discarded++;chartBuilderDraft=null;}
'''
    scenarios = r'''
(async()=>{
  const input=document.getElementById("laneHighwaySpeed");
  const chart=state.data.chart, initial=state.data.overrides.target_highway_speed;
  input.value="173"; input.events.input({target:input});
  assert.equal(currentGlobalHighwaySpeed(),173);
  assert.equal(courseHighwayTarget(state.data.overrides),initial);
  assert.equal(undo.length,0); assert.equal(chartBuilderDraft,null);
  assert(document.getElementById("chartControlsCard").classList.contains("hidden"));
  input.events.change({target:input});
  assert.equal(courseHighwayTarget(state.data.overrides),173);
  assert.equal(state.data.overrides.target_highway_speed,initial);
  assert.equal(courseHighwayTarget(state.data.overrides,"hard"),150);
  assert.equal(state.editSeq,1); assert.equal(undo.length,1); assert.equal(undo[0][1],initial);
  assert.equal(state.data.chart,chart); assert.deepEqual(chart.notes,[1,2,3]);
  assert.equal(state.previewHighwaySpeed,null);
  input.events.change({target:input}); assert.equal(undo.length,1);
  input.value="220"; input.events.input({target:input}); input.events.pointercancel();
  assert.equal(currentGlobalHighwaySpeed(),173); assert.equal(input.value,"173"); assert.equal(undo.length,1);
  chartBuilderDraft={applying:false,overrides:{target_highway_speed:180}};
  input.value="200"; input.events.input({target:input}); input.events.change({target:input});
  assert.equal(courseHighwayTarget(state.data.overrides),173);
  assert.equal(state.data.overrides.target_highway_speed,initial);
  assert.equal(courseHighwayTarget(state.data.overrides,"hard"),150); assert.equal(undo.length,1);
  await toggleChartBuilder(); // hidden draft can reopen
  assert(!document.getElementById("chartControlsCard").classList.contains("hidden"));
  await toggleChartBuilder(); // cancel retains draft and visible controls
  assert(chartBuilderDraft); assert.equal(discarded,0);
  assert(!document.getElementById("chartControlsCard").classList.contains("hidden"));
  chartBuilderDraft.applying=true; answer="discard";
  await toggleChartBuilder(); assert(chartBuilderDraft); assert.equal(discarded,0);
  chartBuilderDraft.applying=false;
  await toggleChartBuilder(); assert.equal(discarded,1); assert.equal(chartBuilderDraft,null);
  assert(document.getElementById("chartControlsCard").classList.contains("hidden"));
  assert.equal(courseHighwayTarget(state.data.overrides),173);
  assert.equal(state.data.overrides.target_highway_speed,initial);
  assert.equal(courseHighwayTarget(state.data.overrides,"hard"),150);
  await toggleChartBuilder(); await toggleChartBuilder(); assert.equal(discarded,1);
  console.log("Behavior OK");
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
    result=subprocess.run([node,"-"],input=harness+speed+toggle+lane+scenarios,text=True,capture_output=True,timeout=15)
    assert result.returncode == 0, result.stderr
