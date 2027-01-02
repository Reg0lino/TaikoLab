"""Focused editor input tests (no audio files or native GUI required)."""
from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess
import unittest

STATIC=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static"

class MenubarParser(HTMLParser):
    void={"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
    def __init__(self):
        super().__init__();self.stack=[];self.parents={};self.groups=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);id=a.get("id")
        if id:self.parents[id]=[x[1].get("id") for x in self.stack]
        if "menu-group" in a.get("class","").split():
            self.groups.append(self.stack[-1][0])
        if tag not in self.void:self.stack.append((tag,a))
    def handle_startendtag(self,tag,attrs):
        if tag not in self.void:
            self.handle_starttag(tag,attrs);self.handle_endtag(tag)
        else:self.handle_starttag(tag,attrs)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:del self.stack[i:];return

class Feedback10(unittest.TestCase):
    def test_view_menu_structure(self):
        html=(STATIC/"index.html").read_text(encoding="utf-8")
        menu=html[html.index('<nav class="menubar"'):html.index("</nav>")+6]
        parser=MenubarParser();parser.feed(menu)
        self.assertEqual(parser.groups,["nav"]*4)
        for id in ("menuToggleSliders","menuSectionMatrix","menuZoomIn","menuZoomOut","menuWaveFit","menuShortcuts","menuFpsHud"):
            self.assertIn("menuView",parser.parents[id],id)

    def test_actual_middle_mouse_release_and_single_delete(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        app=(STATIC/"app.js").read_text(encoding="utf-8")
        def between(start,end):return app[app.index(start):app.index(end,app.index(start))]
        js=between("function finishEditorPan(","function adjustLaneZoom(")+between("function eraseSingleHighwayHit(","let laneBarContext=")+r'''
const assert=require("node:assert/strict");
let undo=0,edits=0,seeks=[],error="";
const course={measures:[{notes:[1,2]}]},other={measures:[{notes:[1]}]};
let current=course;
const state={data:{overrides:{}},selectedKeys:new Set(["hit","other"]),drag:null};
const hit={key:"hit",mIdx:0,sIdx:0,grid:2};
const getActiveCourse=()=>current, selectionOperationReady=()=>true;
const resolveRenderedEditIdentity=()=>({key:"hit",ambiguous:false});
const saveUndoPoint=()=>undo++,finishLocalNoteEdit=()=>edits++,showToast=s=>error=s;
const cancelAnimationFrame=()=>{},seekToSec=t=>seeks.push(t);
const makeDrag=(extra={})=>({kind:"pan",pointerId:1,data:state.data,course,startClientX:100,startClientY:100,moved:false,hit,target:2,...extra});
const release=(x=100,commit=true)=>finishEditorPan({pointerId:1,clientX:x,clientY:100,currentTarget:{style:{}},preventDefault(){}},commit);
state.drag=makeDrag();release(100,false);assert.equal(undo,0); // cancelled
state.drag=makeDrag({moved:true,target:4});release(130);assert.deepEqual(seeks,[4]);assert.equal(undo,0);
state.drag=makeDrag();release(130);assert.equal(undo,0); // release after motion never deletes
current=other;state.drag=makeDrag();release();assert.equal(undo,0);current=course;
state.drag=makeDrag({hit:{...hit,identityAmbiguous:true}});release();assert.equal(undo,0);assert.ok(error);
state.drag=makeDrag();release();assert.equal(undo,1);assert.equal(edits,1);
assert.deepEqual(course.measures[0].notes,[0,2]);assert.equal(state.data.overrides.note_edits.hit,0);assert.ok(state.selectedKeys.has("other"));
'''
        subprocess.run([node,"-e",js],check=True)

    def test_pin_and_shortcut_contract(self):
        app=(STATIC/"app.js").read_text(encoding="utf-8")
        self.assertIn("state.gridAnchorIdx = drag.barIdx;",app)
        self.assertNotIn("state.gridAnchorIdx === drag.barIdx ? null",app)
        self.assertIn('state.activeTool === "grid" || (y >= 0 && y <= 36)',app)
        self.assertIn('e.code==="Tab"&&!commandKey&&!e.altKey&&e.target?.id==="taikoCanvas"',app)
        self.assertIn("clock.enabled = true;",app)
        self.assertNotIn("clock.enabled = !clock.enabled",app)
