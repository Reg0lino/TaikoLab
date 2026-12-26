const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const app = fs.readFileSync(path.join(__dirname,"../src/taikolab/ui/static/app.js"),"utf8");
// Execute the actual local planning functions without loading WebView or audio.
const extract = (start,end) => {
  const a=app.indexOf(start), b=app.indexOf(end,a+start.length);
  assert(a>=0 && b>a,start);
  return app.slice(a,b);
};
const noteEdits={"hard:0:p1/4":4};
const dom={diffSelect:{value:"oni"},laneZoom:{min:"12",max:"1240",value:"340"}};
const ctx=vm.createContext({
  state:{data:{overrides:{note_edits:noteEdits}},gridAnchorIdx:null},
  document:{getElementById:id=>dom[id]},
  gcd:(a,b)=>b?ctx.gcd(b,a%b):a,
  getCurrentTimeSec:()=>9.1, sectionDisplayOffset:()=>.1,
  getActiveCourse:()=>({}),getBaseBarlinesForCourse:()=>[0,5,10,15],
  scheduleEditorSliderSessionSave:()=>{},
  console
});
vm.runInContext(extract("function editKey(","function applyOptimisticNotePatch("),ctx);
vm.runInContext(extract("function planRemoveBigNotes(","async function removeBigNotes("),ctx);
vm.runInContext(extract("function suggestedTailCutoff(","function chooseHighwayTailCutoff("),ctx);
vm.runInContext(extract("function adjustLaneZoom(","wireMenuClick(\"menuZoomIn\""),ctx);
const m=(idx,notes)=>({measure_idx:idx,notes});
const oni={difficulty:"oni",measures:[m(0,[3,1,6,8]),m(1,[4,3,7,8])]};
const hard={difficulty:"hard",measures:[m(0,[1,4,2,3]),m(1,[3,4,9,8])]};
const bars=()=>[0,4,8];
const plan=ctx.planRemoveBigNotes([oni,hard],[4,8],bars,ctx.resolveRenderedEditIdentity);
assert.equal(plan.changes.length,4);
assert.deepEqual(JSON.parse(JSON.stringify(plan.patch)),{"oni:1:p0/1":2,"oni:1:p1/4":1,"hard:1:p0/1":1,"hard:1:p1/4":2});
assert.deepEqual(oni.measures[0].notes,[3,1,6,8]);
assert.deepEqual(oni.measures[1].notes,[4,3,7,8]); // planning is read-only
const all=ctx.planRemoveBigNotes([oni,hard],null,bars,ctx.resolveRenderedEditIdentity);
assert.equal(all.changes.length,7);
assert.equal(all.patch["hard:0:p1/4"],2);
assert(!Object.keys(all.patch).some(k=>k.endsWith("p1/2"))); // rolls/balloons untouched
noteEdits["hard:0:p2/8"]=4;
assert.match(ctx.planRemoveBigNotes([oni,hard],null,bars,ctx.resolveRenderedEditIdentity).error,/Ambiguous/);
delete noteEdits["hard:0:p2/8"];
assert.equal(ctx.suggestedTailCutoff([5,10,15]),"10.000");
ctx.state.gridAnchorIdx=1;
assert.equal(ctx.suggestedTailCutoff([5,10,15]),"5.000");
assert.equal(ctx.suggestedTailCutoff([10,15]),"10.000"); // unsafe pin not selected
assert.equal(ctx.suggestedTailCutoff([]),"");
for(let i=0;i<80;i++)ctx.adjustLaneZoom(-1);
assert.equal(dom.laneZoom.value,"12");
for(let i=0;i<80;i++)ctx.adjustLaneZoom(1);
assert.equal(dom.laneZoom.value,"1240");
// Ctrl+drag is handled before the grid or editing tools, including erase.
const canvas={getBoundingClientRect:()=>({left:0,top:0}),setPointerCapture:()=>{}};
dom.taikoCanvas=canvas;
ctx.wavesurfer=null;ctx.cancelLaneWheel=()=>{};
vm.runInContext(extract("function handleCanvasPointerDown(","function handleCanvasPointerMove("),ctx);
for(const tool of ["grid","1","5","erase","select"]){
  ctx.state.activeTool=tool;
  ctx.handleCanvasPointerDown({button:0,ctrlKey:true,shiftKey:true,clientX:20,clientY:50,pointerId:1,preventDefault(){}});
  assert.equal(ctx.state.drag.kind,"marquee");
  assert.equal(ctx.state.drag.additive,true);
  assert.equal(ctx.state.activeTool,tool);
}
console.log("Highway Sprint 2: scope-safe big-note conversion, ambiguity, tail selection, zoom bounds, Ctrl+drag passed.");
