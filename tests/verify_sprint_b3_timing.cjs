const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const src = fs.readFileSync("src/taikolab/ui/static/app.js","utf8");
const code = src.slice(src.indexOf("// TIMING-ONLY GRID:"),src.indexOf("function computeFlattenedEvents("));
const grid = (difficulty) => ({difficulty,level_stars:9,balloon_counts:[17],measures:[
  {measure_idx:0,start_sec:0,end_sec:2,bpm:120,numerator:4,denominator:4,scroll:1.25,gogo:true,notes:[1,7,0,8,2]},
  {measure_idx:1,start_sec:2,end_sec:4,bpm:120,numerator:4,denominator:4,scroll:1,notes:[3,0,4,0,0,0,0,0]},
]});
const elements={globalOffsetInput:{value:"0"},laneScroll:{}};
const state={songId:"song",importId:null,editSeq:0,selectedKeys:new Set(["oni:0:p0/1"]),
  data:{chart:{offset_sec:0,base_bpm:120,courses:[grid("oni"),grid("hard")]},overrides:{
    global_offset_ms:0,trim_end_sec:4,barline_times:[],note_edits:{"oni:0:p0/1":1},
    sections:[{start_sec:0,end_sec:4,label:"Verse"}],balloon_counts_by_course:{oni:[17]}
  }}};
const undo=[],toasts=[];
const ctx={state,chartBuilderDraft:null,editorBusy:false,structuredClone,
  document:{getElementById:id=>elements[id]},getActiveCourse:()=>state.data.chart.courses[0],
  showToast:m=>toasts.push(m),saveUndoPoint:()=>undo.push(structuredClone(state.data)),
  finishLocalNoteEdit:()=>state.editSeq++,getChartDuration:()=>4,
  getImportedOffsetDeltaSec:()=>{
    const ov=state.data.overrides, base=ov.barline_times?.length?ov.barline_times[0]:state.data.analysis_summary.source_offset_sec;
    return Math.max(0,base+ov.global_offset_ms/1000)-Math.max(0,base);
  },
  editStamp:()=>JSON.stringify([state.data.chart,state.data.overrides]),
  syncLastSectionEndWithChartEnd:(old,end)=>state.data.overrides.sections[0].end_sec=end,
};
for(const name of ["updateTapStatusBadge","updateGridUI","renderSectionList","renderRegions","refreshEditorAudio"]) ctx[name]=()=>{};
vm.createContext(ctx);vm.runInContext(src.slice(src.indexOf("function alignmentAnchors("),src.indexOf("function updateAlignmentAnchorUI("))+code,ctx);
const content=()=>JSON.stringify(state.data.chart.courses.map(c=>({
  stars:c.level_stars,counts:c.balloon_counts,measures:c.measures.map(m=>({notes:m.notes,gogo:m.gogo,scroll:m.scroll}))
})));
(async()=>{
  const notes=content(),metadata=JSON.stringify(state.data.overrides.sections);
  assert(ctx.applyTimingBarlines([0,1.9,4],"Drag Barline"));
  assert.equal(content(),notes);
  assert.equal(JSON.stringify(state.data.overrides.sections),metadata);
  assert.equal(state.data.chart.courses[0].measures[0].bpm,240/1.9);
  assert.equal(state.data.chart.courses[1].measures[1].start_sec,1.9);
  assert.equal(undo.length,1);
  assert.equal(state.selectedKeys.size,1);
  assert.deepEqual(state.data.overrides.note_edits,{"oni:0:p0/1":1});
  // Real alignment-lock helper: rejected edits are atomic, including offset/reset.
  state.data.overrides.alignment_anchors=[{source_bar_index:1,audio_time_sec:1.9}];
  const locked=ctx.editStamp(), lockedUndo=undo.length;
  assert(!ctx.applyTimingBarlines([0,2,4]));
  assert(!ctx.applyTimingOffset(100));
  assert.equal(await ctx.deriveTimingGrid({}, "Reset Grid"),false);
  assert.equal(ctx.editStamp(),locked);
  assert.equal(undo.length,lockedUndo);
  delete state.data.overrides.alignment_anchors;
  const valid=ctx.editStamp();
  assert(!ctx.applyTimingBarlines([0,0.03,4]));
  assert(!ctx.applyTimingBarlines([0,4]));
  assert.equal(ctx.editStamp(),valid);
  assert.equal(undo.length,1);
  assert(ctx.applyTimingOffset(-200));
  assert.equal(state.data.chart.offset_sec,-0.2);
  assert.equal(state.data.chart.courses[0].measures[0].end_sec,1.9);
  assert.equal(content(),notes);
  assert(ctx.applyTimingBarlines([0,2,4.3],"Drag Final",{},null,true));
  assert.equal(state.data.overrides.trim_end_sec,4.3);
  assert.equal(state.data.overrides.sections[0].end_sec,4.3);
  assert.equal(content(),notes);
  // A delayed async timing result cannot replace a newer edit.
  let resolve;
  ctx.fetch=()=>new Promise(r=>resolve=r);
  const pending=ctx.deriveTimingGrid({barline_times:[]},"Reset Grid");
  ctx.applyTimingOffset(-100);
  resolve({ok:true,json:async()=>({barline_times:[0,2,4],meters:[[4,4],[4,4]]})});
  assert.equal(await pending,false);
  assert.equal(state.data.overrides.global_offset_ms,-100);
  assert.equal(state.data.chart.courses[0].measures[1].end_sec,4.3);
  ctx.fetch=async()=>({ok:false,json:async()=>({detail:"Bar count differs"})});
  const before=ctx.editStamp();
  assert.equal(await ctx.deriveTimingGrid({barline_times:[]},"Reset Grid"),false);
  assert.equal(ctx.editStamp(),before);
  ctx.fetch=async()=>({ok:true,json:async()=>({barline_times:[0,2,4],meters:[[4,4],[4,4]]})});
  assert.equal(await ctx.deriveTimingGrid({barline_times:[]},"Reset Grid"),true);
  assert.equal(state.data.overrides.barline_times.length,0);
  assert.equal(content(),notes);
  // Non-shared course grids are refused atomically.
  state.data.chart.courses[1].measures[0].end_sec=1.6;
  const mismatch=ctx.editStamp();
  assert(!ctx.applyTimingBarlines([0,1.8,4]));
  assert.equal(ctx.editStamp(),mismatch);
  // Imported offsets move displayed measure times once, without touching notes.
  state.importId="import"; state.data.analysis_summary={source_offset_sec:0};
  state.data.chart={offset_sec:0,base_bpm:120,courses:[grid("oni"),grid("hard")]};
  state.data.overrides={global_offset_ms:0,barline_times:[],sections:[]};
  assert(ctx.applyTimingOffset(250));
  assert.equal(state.data.chart.offset_sec,0.25);
  assert.equal(state.data.chart.courses[0].measures[0].start_sec,0.25);
  assert(ctx.applyTimingBarlines([0,1.8,4]));
  assert.equal(state.data.chart.courses[0].measures[0].end_sec,2.05);
  assert.equal(content(),notes);
  console.log("Timing-only drag, offset, trim, stale-result, reset, imported grid and note integrity OK");
})().catch(e=>{console.error(e);process.exitCode=1;});
