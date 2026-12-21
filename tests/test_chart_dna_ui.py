from pathlib import Path
import shutil
import subprocess
from unittest import SkipTest

STATIC = Path(__file__).resolve().parents[1] / "src/taikolab/ui/static"


def test_chart_dna_shared_assets_and_controls():
    for name in ("index.html", "wizard.html"):
        html = (STATIC / name).read_text(encoding="utf-8")
        assert "pattern-visuals.js" in html
        assert "pattern-visuals.css" in html
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for ident in ("btnSetDonSelection", "btnSetKaSelection", "btnSetBigDonSelection", "btnSetBigKaSelection", "btnChartDna", "chartDnaPanel"):
        assert html.count(f'id="{ident}"') == 1
    assert html.index('src="/static/app.js?') < html.index('src="/static/chart-dna-editor.js?')


def test_recolor_selection_js():
    node = shutil.which("node")
    if not node:
        raise SkipTest("Node is optional; install not required for TaikoLab.")
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    fn = source[source.index("function setSelectionColor("):source.index("function flipSelectionColors(")]
    script = """
const vm = require("node:vm"), assert = require("node:assert/strict");
let undo=0, finish=0, patch;
const notes=[1,2,3,4,5].map((code,i)=>({code,key:"k"+i}));
const c={state:{data:{overrides:{}},selectedKeys:new Set(notes.map(n=>n.key))},
 chartBuilderDraft:null,editorBusy:false,getActiveCourse:()=>({}),computeFlattenedEvents:()=>({notes}),
 saveUndoPoint:()=>undo++,applyOptimisticNotePatch:p=>patch=JSON.parse(JSON.stringify(p)),
 finishLocalNoteEdit:()=>finish++,showToast:()=>{}};
vm.createContext(c);
vm.runInContext(FUNCTION_SOURCE,c);
c.setSelectionColor("don");assert.deepEqual(patch,{k1:1,k2:1,k3:1});
assert.equal(undo,1);assert.equal(finish,1);
c.setSelectionColor("ka");assert.deepEqual(patch,{k0:2,k2:2,k3:2});assert.equal(undo,2);
c.setSelectionColor("don",true);assert.deepEqual(patch,{k0:3,k1:3,k3:3});assert.equal(undo,3);
c.setSelectionColor("ka",true);assert.deepEqual(patch,{k0:4,k1:4,k2:4});assert.equal(undo,4);
c.state.selectedKeys=new Set(["k1"]);c.setSelectionColor("ka");assert.equal(undo,4);
c.state.selectedKeys=new Set(["k0"]);notes[0].identityAmbiguous=true;
c.setSelectionColor("ka");assert.equal(undo,4);
notes[0].identityAmbiguous=false;c.chartBuilderDraft={};c.setSelectionColor("ka");assert.equal(undo,4);
"""
    import json
    subprocess.run([node, "-e", script.replace("FUNCTION_SOURCE", json.dumps(fn), 1)], check=True, timeout=10)
