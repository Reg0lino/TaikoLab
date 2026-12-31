const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const src = fs.readFileSync("src/taikolab/ui/static/app.js", "utf8");
const transaction = src.slice(src.indexOf("// CHART BUILDER TRANSACTION"),src.indexOf('bindSliderPair("ctrlHighwaySpeed"'));
const elements = new Map();
function el(id) {
  if (!elements.has(id)) elements.set(id,{id,value:id==="diffSelect"?"oni":id==="chartBuilderLiveScope"?"current":"",
    checked:false,disabled:false,textContent:"",classList:{remove(){},toggle(){}},addEventListener(){},closest(){return null;}});
  return elements.get(id);
}
const ctx={
  DEFAULT_HIGHWAY_SPEED:101, TaikoHoriUI:{disable(){}}, renderRegions(){}, setChartBuilderVisible(){}, editorDiagnostic(){}, console, setTimeout,clearTimeout,JSON,Number,Boolean,Error,Array,
  document:{getElementById:el,addEventListener(){}},window:{addEventListener(){}},
  state:{data:{overrides:{song_id:"song",target_highway_speed:100},chart:{courses:[{difficulty:"oni",measures:[1]}]},diagnostics:[{difficulty:"oni",total_notes:1}]},
    songId:"song",editSeq:1,previewHighwaySpeed:null},
  chartBuilderDraft:null, editorBusy:false, editorSelection:"song",
  editStamp(){return JSON.stringify([ctx.state.data.overrides,ctx.state.data.chart]);},
  cloneEditState(){return {overrides:JSON.parse(JSON.stringify(ctx.state.data.overrides)),chartSnapshot:JSON.parse(JSON.stringify(ctx.state.data.chart))};},
  applyChartControlsToOverrides(values){values.groove_triple_density_by_course={oni:0.8};},
  renderDiagnostics(){},populateChartControls(){},populateInspector(){},clearSelection(){},showToast(){},
  pushUndoSnapshot(snapshot){ctx.undo=snapshot;},
  labDialog:async()=>({difficulties:["oni"],keep:true}),
  fetch:async()=>({ok:true,json:async()=>({chart:{courses:[{difficulty:"oni",measures:[2]}]},overrides:{song_id:"song",target_highway_speed:100,groove_triple_density_by_course:{oni:0.8}},diagnostics:[{difficulty:"oni",total_notes:2}]})}),
};
vm.createContext(ctx);
vm.runInContext(src.slice(src.indexOf("function courseHighwayTarget("),src.indexOf("function effectiveHighwaySpeedForMeasure("))+transaction,ctx);
(async()=>{
  const before=ctx.editStamp();
  ctx.stageChartControl("ctrlCourseTriples");
  assert.equal(ctx.editStamp(),before);
  await ctx.previewChartBuilder();
  assert.equal(ctx.chartBuilderDraft.preview.chart.courses[0].measures[0],2);
  assert.equal(ctx.editStamp(),before);
  ctx.discardChartBuilderDraft();
  assert.equal(ctx.chartBuilderDraft,null);
  assert.equal(ctx.editStamp(),before);
  ctx.stageChartControl("ctrlCourseTriples");
  let resolve;
  ctx.fetch=()=>new Promise(r=>resolve=r);
  const pending=ctx.previewChartBuilder();
  ctx.discardChartBuilderDraft();
  resolve({ok:true,json:async()=>({chart:{},overrides:{},diagnostics:[]})});
  await pending;
  assert.equal(ctx.editStamp(),before);
  assert.equal(ctx.chartBuilderDraft,null);
  ctx.fetch=async()=>({ok:true,json:async()=>({chart:{courses:[{difficulty:"oni",measures:[2]}]},overrides:{song_id:"song",target_highway_speed:100},diagnostics:[]})});
  ctx.stageChartControl("ctrlCourseTriples");
  await ctx.applyChartBuilder();
  assert.equal(ctx.state.data.chart.courses[0].measures[0],2);
  assert.equal(ctx.undo.chartSnapshot.courses[0].measures[0],1);
  assert.equal(ctx.chartBuilderDraft,null);
  el("ctrlHighwaySpeed").value="140";
  ctx.stageChartControl("ctrlHighwaySpeed");
  ctx.fetch=()=>{throw Error("Speed-only must not request regeneration")};
  await ctx.applyChartBuilder();
  assert.equal(ctx.state.data.overrides.target_highway_speed_by_course.oni,140);
  assert.equal(ctx.state.data.overrides.target_highway_speed,100);
  assert.equal(ctx.state.data.chart.courses[0].measures[0],2);

  // Exercise the real full-chart snapshot and restore functions, rather than
  // requiring the old courses-only storage property by source-text inspection.
  const snapshotSource=src.slice(src.indexOf("function cloneEditState("),src.indexOf("function trimUndoHistory("));
  const restoreSource=src.slice(src.indexOf("function restoreEditState("),src.indexOf("function undoEdit("));
  const undoContext={
    document:{getElementById(id){return {value:"oni",options:[{value:"oni"}]};}},
    state:{data:{chart:{title:"Before",offset_sec:-0.125,courses:[{difficulty:"oni",measures:[1]}]},
      overrides:{global_offset_ms:-125},diagnostics:[{difficulty:"oni",total_notes:1}]},
      selectedKeys:new Set(),selectedRollKeys:new Set(),selectedSectionIdx:0},
    getCurrentTimeSec:()=>1, getOverwriteRange:()=>null, getActiveCourse:()=>undoContext.state.data.chart.courses[0], rememberOverwriteRange(){},
    sanitizeOverridesForClone:v=>JSON.parse(JSON.stringify(v)),
  };
  for(const name of ["setScenePresetControl","refreshSongInfo","syncCourseDropdown",
    "updateTapStatusBadge","renderSectionList","renderRegions","renderDiagnostics",
    "populateChartControls","populateInspector","updateSelectionUI","refreshEditorAudio",
    "updateUndoButtons","finishLocalNoteEdit"]) undoContext[name]=()=>{};
  vm.createContext(undoContext);
  vm.runInContext(snapshotSource+restoreSource,undoContext);
  const snapshot=undoContext.cloneEditState();
  undoContext.state.data.chart.title="After";
  undoContext.state.data.chart.offset_sec=0;
  undoContext.state.data.chart.courses[0].measures[0]=2;
  undoContext.restoreEditState(snapshot);
  assert.equal(undoContext.state.data.chart.title,"Before");
  assert.equal(undoContext.state.data.chart.offset_sec,-0.125);
  assert.equal(undoContext.state.data.chart.courses[0].measures[0],1);

  // Execute the actual vendored scheduler with a region removed before timeout.
  const Regions=require("../src/taikolab/ui/static/vendor/regions.min.js");
  const plugin=Object.create(Regions.prototype);
  plugin.subscriptions=[];
  plugin.wavesurfer={getWidth:()=>200,getScroll:()=>0,getDuration:()=>10,on:()=>()=>{}};
  let appended=0;
  const container={isConnected:true,clientWidth:200,appendChild(){appended++;}};
  const element={parentElement:null};
  const region={start:1,end:2,element,once:()=>()=>{}};
  plugin.virtualAppend(region,container,element);
  region.element=null; // actual Region.remove() nulls element
  await new Promise(r=>setTimeout(r,15));
  assert.equal(appended,0,"Removed region must not reappear after Undo");
  const active={start:1,end:2,element,once:()=>()=>{}};
  plugin.virtualAppend(active,container,element);
  await new Promise(r=>setTimeout(r,15));
  assert.equal(appended,1,"A current region must still render");
  console.log("Preview isolation, stale-response cancellation, apply, speed-only and delayed region regression OK");
})().catch(e=>{console.error(e);process.exitCode=1;});
