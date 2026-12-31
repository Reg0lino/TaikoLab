const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const src = fs.readFileSync("src/taikolab/ui/static/app.js","utf8");
const transaction = src.slice(src.indexOf("// CHART BUILDER TRANSACTION"),src.indexOf('document.getElementById("btnSaveSliderProfile").addEventListener'));
const speed = src.slice(src.indexOf("function courseHighwayTarget("),src.indexOf("function effectiveHighwaySpeedForMeasure("));
const readControls = src.slice(src.indexOf("function applyChartControlsToOverrides("),src.indexOf("function setEditorTool("));
const elements=new Map();
function el(id) {
  if (!elements.has(id)) {
    const handlers={};
    elements.set(id,{id,value:id==="diffSelect"?"oni":id==="chartBuilderLiveScope"?"current":"50",
      checked:id==="chkChartBuilderLive",disabled:false,textContent:"",
      classList:{remove(){},toggle(){}},closest(){return null;},
      min:"70",max:"280",replaceChildren(){},append(){},querySelector(sel){return el(id+sel);},
      addEventListener(type,fn){(handlers[type] ||= []).push(fn);},
      dispatchEvent(e){e.target=this; for (const fn of handlers[e.type]||[]) fn(e);}});
  }
  return elements.get(id);
}
function fire(id,type,value) {
  const control=el(id);
  if (typeof value==="boolean") control.checked=value;
  else if (value!==undefined) control.value=String(value);
  control.dispatchEvent({type});
}
let requests=0;
const accepted={chart:{courses:[{difficulty:"oni",measures:[{notes:[1,0,2]}]}]},
  overrides:{song_id:"song",target_highway_speed:101,groove_triple_density_by_course:{oni:0.2}},
  diagnostics:[{difficulty:"oni",total_notes:2}]};
const candidate={chart:{courses:[{difficulty:"oni",measures:[{notes:[1,2,1]}]}]},
  overrides:{song_id:"song",target_highway_speed:140,groove_triple_density_by_course:{oni:0.9}},
  diagnostics:[{difficulty:"oni",total_notes:3}]};
const ctx={console,setTimeout,clearTimeout,JSON,Number,Boolean,Error,Array,DEFAULT_HIGHWAY_SPEED:101,
  document:{getElementById:el,addEventListener(){},createElement:tag=>el("created-"+tag)},window:{addEventListener(){}},
  state:{data:structuredClone(accepted),songId:"song",editSeq:1,previewHighwaySpeed:null},
  TaikoHoriUI:{disable(){}}, instrumentReferenceData:null, renderRegions(){}, setChartBuilderVisible(){}, editorDiagnostic(){},
  chartBuilderDraft:null,editorBusy:false,editorSelection:"song",
  editStamp(){return JSON.stringify([ctx.state.data.overrides,ctx.state.data.chart]);},
  cloneEditState(){return {overrides:structuredClone(ctx.state.data.overrides),chartSnapshot:structuredClone(ctx.state.data.chart)};},
  renderDiagnostics(){},populateChartControls(){},populateInspector(){},clearSelection(){},showToast(){},
  pushUndoSnapshot(snapshot){ctx.undo=snapshot;},
  labDialog:async()=>({difficulties:["oni"],keep:true}),
  fetch:async()=>{requests++;return {ok:true,json:async()=>structuredClone(candidate)};},
};
const sanitize = src.slice(src.indexOf("function sanitizeOverridesForClone("),src.indexOf("function cloneEditState("));
ctx.window=ctx;ctx.addEventListener=()=>{};
vm.createContext(ctx);
for(const script of ["control-mapping.js","tom-controls.js","chart-profiles.js"])
  vm.runInContext(fs.readFileSync("src/taikolab/ui/static/"+script,"utf8"),ctx);
vm.runInContext(speed+readControls+sanitize+transaction,ctx);
const nested = {sections:[{difficulty_rules:{oni:{difficulty_rules:{hard:{}}}}}]};
const cloned = ctx.sanitizeOverridesForClone(nested);
assert(nested.sections[0].difficulty_rules.oni.difficulty_rules, "Snapshot creation must not edit accepted overrides");
assert.equal(cloned.sections[0].difficulty_rules.oni.difficulty_rules,undefined);
const delay=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const before=ctx.editStamp();
  assert.equal(el("chkChartBuilderLive").checked,false,"Ignore a restored checked state");
  // Also simulate an unexpected later browser state restoration with no user event.
  el("chkChartBuilderLive").checked=true;
  fire("ctrlCourseTriples","input",90);
  fire("ctrlCourseTriples","change",90);
  fire("ctrlCourseDensity","input",60);
  fire("ctrlCourseDensity","change",60);
  fire("ctrlHighwaySpeed","input",140);
  fire("ctrlHighwaySpeed","change",140);
  fire("laneHighwaySpeed","input",160);
  fire("laneHighwaySpeed","change",160);
  await delay(250);
  assert.equal(requests,0,"Sliders must not request a preview without explicit opt-in");
  assert.equal(ctx.getVisibleChartBuilderPreview(),null);
  assert.equal(ctx.currentGlobalHighwaySpeed(),101);
  assert.equal(ctx.editStamp(),before);
  assert.equal(ctx.chartBuilderDraft.overrides.groove_triple_density_by_course.oni,0.9);
  assert.equal(ctx.chartBuilderDraft.overrides.difficulty_overrides.oni.density_scale,0.6);
  assert.equal(el("chartBuilderLaneState").textContent,"Accepted chart — changes pending");

  // Explicit preview works, but the next slider movement invalidates it immediately.
  await ctx.previewChartBuilder("manual");
  assert.equal(requests,1);
  assert.equal(ctx.getVisibleChartBuilderPreview().diagnostics[0].total_notes,3);
  assert.equal(ctx.currentGlobalHighwaySpeed(),140);
  assert.equal(ctx.editStamp(),before);
  fire("ctrlCourseTriples","input",85);
  assert.equal(ctx.getVisibleChartBuilderPreview(),null);
  assert.equal(ctx.currentGlobalHighwaySpeed(),101);
  await delay(250);
  assert.equal(requests,1);

  // Only the actual change handler opts in. Disabling rejects in-flight results.
  let resolve;
  ctx.fetch=()=>{requests++;return new Promise(r=>resolve=r);};
  fire("chkChartBuilderLive","change",true);
  assert.equal(requests,2);
  fire("chkChartBuilderLive","change",false);
  resolve({ok:true,json:async()=>structuredClone(candidate)});
  await delay(20);
  assert.equal(ctx.getVisibleChartBuilderPreview(),null);
  assert.equal(ctx.editStamp(),before);
  ctx.fetch=async()=>{requests++;return {ok:true,json:async()=>structuredClone(candidate)};};
  fire("chkChartBuilderLive","change",true);
  await delay(20);
  assert.equal(ctx.getVisibleChartBuilderPreview().diagnostics[0].total_notes,3);
  fire("ctrlCourseTriples","input",80);
  await delay(250);
  assert.equal(ctx.getVisibleChartBuilderPreview().diagnostics[0].total_notes,3);
  assert.equal(ctx.editStamp(),before);
  ctx.discardChartBuilderDraft();
  assert.equal(el("chkChartBuilderLive").checked,false);
  assert.equal(ctx.currentGlobalHighwaySpeed(),101);
  assert.equal(ctx.editStamp(),before);

  // Actual profile selector: stage even when a live preview is already running.
  vm.runInContext('cachedSliderProfiles = {Test: {target_highway_speed: 140, groove_triple_density_by_course: {oni: 0.9}, song_id: "wrong", barline_times: [999], sections: [], scene_preset: "wrong"}}',ctx);
  fire("ctrlCourseTriples","input",80);
  fire("chkChartBuilderLive","change",true);
  await delay(20);
  assert(ctx.getVisibleChartBuilderPreview());
  let profileRequests=requests;
  fire("sliderProfileSelect","change","Test");
  await delay(250);
  assert.equal(requests,profileRequests,"Profile choice must not generate a preview");
  assert.equal(el("chkChartBuilderLive").checked,false);
  assert.equal(ctx.getVisibleChartBuilderPreview(),null);
  assert.equal(ctx.currentGlobalHighwaySpeed(),101);
  assert.equal(ctx.editStamp(),before);
  assert.equal(ctx.chartBuilderDraft.overrides.target_highway_speed,140);
  assert.equal(ctx.chartBuilderDraft.overrides.song_id,"song");
  assert.equal(ctx.chartBuilderDraft.overrides.barline_times,undefined);
  assert.equal(ctx.chartBuilderDraft.overrides.sections,undefined);
  assert.equal(ctx.chartBuilderDraft.overrides.scene_preset,undefined);
  // A pending response from the previous live preview must not reappear.
  ctx.fetch=()=>{requests++;return new Promise(r=>resolve=r);};
  fire("chkChartBuilderLive","change",true);
  fire("sliderProfileSelect","change","Test");
  resolve({ok:true,json:async()=>structuredClone(candidate)});
  await delay(250);
  assert.equal(ctx.getVisibleChartBuilderPreview(),null);
  assert.equal(ctx.editStamp(),before);
  ctx.discardChartBuilderDraft();
  assert.equal(ctx.editStamp(),before);
  ctx.fetch=async()=>{requests++;return {ok:true,json:async()=>structuredClone(candidate)};};

  // Rebuilder speed-only changes cannot move the lane before Apply; opt-in preview may.
  fire("ctrlHighwaySpeed","input",175);
  assert.equal(ctx.currentGlobalHighwaySpeed(),101);
  await ctx.previewChartBuilder("manual");
  assert.equal(ctx.currentGlobalHighwaySpeed(),175);
  assert.equal(ctx.editStamp(),before);
  const reqBefore=requests;
  await ctx.applyChartBuilder();
  assert.equal(requests,reqBefore);
  assert.equal(ctx.currentGlobalHighwaySpeed(),175);
  assert.deepEqual(ctx.state.data.chart,accepted.chart);
  fire("sliderProfileSelect","change","Test");
  const beforeApply=requests;
  await ctx.applyChartBuilder();
  assert.equal(requests,beforeApply+1);
  assert.deepEqual(ctx.state.data.chart,candidate.chart);
  assert.equal(ctx.state.data.overrides.target_highway_speed,140);
  console.log("Actual profile and slider handlers: no requests, no lane movement, explicit previews, stale rejection, apply/discard OK");
})().catch(e=>{console.error(e);process.exitCode=1;});
