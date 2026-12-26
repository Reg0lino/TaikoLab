const assert=require("node:assert/strict");
const path=require("node:path"),fs=require("node:fs"),vm=require("node:vm");
const root=path.join(__dirname,"../src/taikolab/ui/static");
const read=f=>fs.readFileSync(path.join(root,f),"utf8");
const js=read("app.js"), h=read("index.html"),w=read("wizard.html"),wj=read("wizard.js"),css=read("styles.css");
for(const id of ["btnSetDonSelection","btnSetKaSelection","btnSetBigDonSelection","btnSetBigKaSelection","btnSmallSelection","btnFlipSelection","btnRemoveBigNotes","removeBigScope","btnResetEdits","selectionKa","selectionComplexity","btnApplySelectionComplexity","selectionFinerGrid","btnQuantizeSection","secShiftMs","secMeter","secTomControls","secInvertColors","secGogoTime","btnApplySection","btnSendSection","btnHelp","shortcutPanel","shortcutSearch","btnCloseShortcuts","courseEditPopup","noteColorPopup"]){
  assert.equal([...h.matchAll(new RegExp('id="'+id+'"','g'))].length,1,id);
}
assert.equal([...h.matchAll(/role="tab"/g)].length,3);
for(const id of ["sectionPanel-sources","sectionPanel-patterns","sectionPanel-mapping"])assert(h.includes('id="'+id+'"'));
assert(h.indexOf('id="taikoCanvas"')<h.indexOf('class="selection-adjustment-card"'));
assert(h.includes('<dialog id="shortcutPanel"'));
assert(h.includes('data-theme="taiko-dark"')&&w.includes('data-theme="taiko-dark"'));
assert(!/id="(?:uiThemeSelect|topThemeSelect|themeSelect)"/.test(h+w));
assert(!/normalizeTheme|prefs\.ui_theme/.test(wj));
assert(!/data-theme="(?:taiko-light|obsidian|crimson|emerald|green-dark|red-dark|blue-dark)"/.test(css));
assert.match(css,/\.lane-action-popup \{position:fixed/);
assert.match(css,/\.section-inspector-mapping \{display:grid;grid-template-columns:minmax\(0,1\.1fr\) minmax\(0,1fr\)/);
// Real auto-open implementation, with DOM stand-ins for unrelated preexisting controls.
const nodes=new Map();const node=()=>({disabled:false,style:{},dataset:{},open:false});
const byId=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
const panel=node();
const ctx={document:{getElementById:byId,querySelector:()=>panel},
  state:{selectedKeys:new Set(),selectedRollKeys:new Set(),data:{chart:{courses:[{},{}]}}},
  selectedSectionRange:()=>[0,1],getActiveCourse:()=>({}),updateBalloonControl(){},updateGridUI(){},
  renderSectionList(){},populateInspector(){},scheduleEditorSliderSessionSave(){}};
vm.createContext(ctx);
vm.runInContext(js.slice(js.indexOf("function openSelectionAdjustments()"),js.indexOf("const DEFAULT_ROLL_DENSITY")),ctx);
vm.runInContext(js.slice(js.indexOf("function selectSection(idx)"),js.indexOf("function snapTimeToBarline")),ctx);
ctx.updateSelectionUI();assert.equal(panel.open,false);
ctx.state.selectedKeys=new Set(["a","b"]);ctx.updateSelectionUI();assert(panel.open);
panel.open=false;ctx.updateSelectionUI();assert(!panel.open); // a manual collapse stays collapsed
ctx.state.selectedKeys=new Set(["c","d"]);ctx.updateSelectionUI();assert(panel.open); // same count, new notes
panel.open=false;ctx.selectSection(3);assert(panel.open);assert.equal(ctx.state.selectedSectionIdx,3);
console.log("Sprint 5: 3 tabs, fixed floating menus, shortcut dialog, black palette, auto-open selection and control IDs passed.");
const handlers={};
const mock=(props={})=>({
  hidden:true,style:{},attrs:{},events:{},
  addEventListener(type,fn){this.events[type]=fn;},
  getAttribute(k){return this.attrs[k];},setAttribute(k,v){this.attrs[k]=v;},
  contains(target){return target===this;},querySelector(){return null;},
  focus(){this.focused=true;},getBoundingClientRect(){return {left:870,top:650,bottom:680,width:240,height:150};},
  offsetWidth:240,offsetHeight:150,...props
});
const trigger=mock({attrs:{"aria-controls":"popup","aria-expanded":"false"}}),pop=mock();
const other=mock();
const doc={querySelectorAll:()=>[trigger],getElementById:id=>id==="popup"?pop:other,addEventListener:(type,fn)=>{handlers[type]=fn;}};
const win={innerWidth:1000,innerHeight:720,addEventListener:(type,fn)=>{handlers["window:"+type]=fn;}};
vm.runInNewContext(js.slice(js.indexOf("// Fixed-position action surfaces")), {document:doc,window:win,Node:class{}});
trigger.events.click({detail:1});
assert.equal(trigger.attrs["aria-expanded"],"true");assert(!pop.hidden);
assert.equal(pop.style.left,"756px");assert.equal(pop.style.top,"496px");
handlers["window:keydown"]({key:"Escape",preventDefault(){},stopImmediatePropagation(){}});
assert(pop.hidden);assert(trigger.focused);assert.equal(trigger.attrs["aria-expanded"],"false");
trigger.events.click({detail:1});handlers.pointerdown({target:other});assert(pop.hidden);
trigger.events.click({detail:1});pop.events.click({target:{closest:()=>null}});assert(!pop.hidden);
pop.events.click({target:{closest:()=>({})}});assert(pop.hidden);
console.log("Sprint 5: popup viewport clamping, Escape, outside dismissal, selection and action closure passed.");
const tools=["select","grid","1","2","3","4","5","6","7","9","erase"].map(tool=>({dataset:{tool}}));
const switches=[];
const hotkeyCtx={state:{activeTool:"select"},editorBusy:false,document:{querySelectorAll:()=>tools},
setEditorTool(tool,reveal){switches.push([tool,reveal]);hotkeyCtx.state.activeTool=tool;}};
vm.createContext(hotkeyCtx);
vm.runInContext(js.slice(js.indexOf("function cycleEditorTool("),js.indexOf("function setEditorTool(")),hotkeyCtx);
hotkeyCtx.cycleEditorTool(-1);assert.equal(switches.length,0);
hotkeyCtx.cycleEditorTool(1);assert.deepEqual(switches.at(-1),["grid",false]);
hotkeyCtx.state.activeTool="grid";hotkeyCtx.cycleEditorTool(1);assert.deepEqual(switches.at(-1),["1",false]);
hotkeyCtx.state.activeTool="erase";const n=switches.length;hotkeyCtx.cycleEditorTool(1);assert.equal(switches.length,n);
hotkeyCtx.cycleEditorTool(-1);assert.deepEqual(switches.at(-1),["9",false]);
hotkeyCtx.state.drag={};const last=switches.length;hotkeyCtx.cycleEditorTool(-1);assert.equal(switches.length,last);
assert.match(js,/cycleEditorTool\(e.code === "Digit1" \? -1 : 1\)/);
console.log("Sprint 5: 1/2 tool navigation, endpoint clamping and no grid auto-expansion passed.");
