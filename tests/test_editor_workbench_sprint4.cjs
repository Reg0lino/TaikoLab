const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const root=path.join(__dirname,"../src/taikolab/ui/static");
const tools=require(path.join(root,"selection-tools.js"));
const {gridSpec}=require(path.join(root,"editor-correctness.js"));
const bar=(notes,seconds=2,n=4,d=4)=>({measure_idx:0,start_sec:0,end_sec:seconds,numerator:n,denominator:d,notes});
const run=(m,choice,finer,selected=null,amount=100)=>{
  const c={difficulty:"oni",measures:[m]};
  const keys=selected||new Set(tools.scan(c).events.filter(n=>n.code<=4).map(n=>n.key));
  return tools.complexityPlan(c,keys,amount,m=>gridSpec(m,choice),{},{enrichmentGrids:m=>[gridSpec(m,choice),...(finer?[gridSpec(m,String(Number(choice)*2))]:[])]});
};
let p=run(bar([1,2,1,2,0,0,0,0]),"8",false);
assert.equal(p.changed,0);
p=run(bar([1,2,1,2,0,0,0,0]),"8",true);
assert.equal(p.changed,3);
assert.deepEqual(p.arrays.get(0).slice(0,7),[1,1,2,2,1,1,2]);
p=run(bar([1,0,0,0,2,0,0,0,1,0,0,0,0,0,0,0]),"16",false);
assert.equal(p.changed,2); // wider openings now qualify
assert.equal(run(bar([1,0,0,0,0,0,0,0,2,0,0,0,0,0,0,0]),"16",true).changed,0); // long rest
assert.equal(run(bar([1,2,1,0,0,0,0,0,0,0,0,0,0,0,0,0],1),"16",true).changed,0); // too fast
assert.equal(run(bar([1,0,5,0,8,0,2,0]),"8",true).changed,0); // roll
assert.equal(run(bar([1,2,1,2,0,0,0,0]),"8",true,new Set(["oni:0:p0/1","oni:0:p1/4"])).changed,0); // unselected in gap
assert.equal(run(bar([1,2,1,2,0,0,0,0]),"8",true,null,55).changed,1); // low positive strength
p=run(bar([1,2,1,2,0,0],1.5,6,8),"8",true);
assert.equal(p.changed,3);
const js=fs.readFileSync(path.join(root,"app.js"),"utf8");
const src=js.slice(js.indexOf("function handleCanvasContextMenu("),js.indexOf("const laneContextMenu ="));
let undo=0,finish=0,hide=0;
const measure={notes:[1,2,3]}, selected=new Set(["a","b"]);
const ctx={selectionOperationReady:()=>true,findNoteAt:()=>({key:"b",mIdx:0,sIdx:1}),findRollAt:()=>null,
  hideLaneContextMenu:()=>hide++,getActiveCourse:()=>({measures:[measure]}),
  saveUndoPoint:()=>undo++,finishLocalNoteEdit:()=>finish++,state:{selectedKeys:selected,data:{overrides:{}}},
  showToast:()=>{}};
vm.createContext(ctx);vm.runInContext(src,ctx);
ctx.handleCanvasContextMenu({preventDefault(){},currentTarget:{getBoundingClientRect:()=>({left:0,top:0})},clientX:0,clientY:0,ctrlKey:true});
assert.deepEqual(measure.notes,[1,0,3]);assert.deepEqual([...selected],["a"]);
assert.equal(ctx.state.data.overrides.note_edits.b,0);assert.equal(undo,1);assert.equal(finish,1);assert.equal(hide,1);
ctx.findNoteAt=()=>null;ctx.handleCanvasContextMenu({preventDefault(){},currentTarget:{getBoundingClientRect:()=>({left:0,top:0})},clientX:0,clientY:0,ctrlKey:true});
assert.equal(undo,1);
const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
for(const id of ["timingWorkbench","btnMovePinToPlayhead","barMeterSelect","sectionInspectorTabs","selectionFinerGrid","btnQuantizeSection","btnSendSection","btnApplySection"]){
  assert.equal([...html.matchAll(new RegExp('id="'+id+'"','g'))].length,1,id);
}
console.log("Sprint 4: enrichment, rest/roll protection, compound meter, Ctrl+right-click and layout checks passed.");
