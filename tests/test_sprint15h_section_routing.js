const assert=require("node:assert/strict");
const fs=require("node:fs");
const h=require("../src/taikolab/ui/static/section-midi-routing.js");
const base={sha256:"a".repeat(64),selected_ids:["t0:ch0","t1:ch1"],role_weights:{guitar:80,bass:60},track_weights:{},blend_mode:"adaptive_handoff",handoff_support:25};
const patch=h.adjustment(base);
h.set(patch,"role_weights",0,"bass");
h.set(patch,"handoff_support",0);
assert.equal(h.resolvePatch(base,patch).role_weights.bass,0);
assert.equal(h.resolvePatch({...base,role_weights:{guitar:45,bass:80}},patch).role_weights.guitar,45);
assert.equal(h.resolvePatch(base,patch).handoff_support,0);
assert.equal(base.role_weights.bass,60);
h.clear(patch,"role_weights","bass");
assert.equal(h.resolvePatch(base,patch).role_weights.bass,60);
h.set(patch,"selected_ids",["t1:ch1"]);
assert.deepEqual(h.resolvePatch(base,patch).selected_ids,["t1:ch1"]);
assert.throws(()=>h.resolvePatch(null,patch));
assert.throws(()=>h.resolvePatch({...base,sha256:"b"},patch));
assert.equal(h.resolve({midi_routing_mode:"legacy"},base),null);
assert.deepEqual(h.resolve({midi_routing_mode:"inherit"},base),base);
const section={difficulty_rules:{oni:{midi_routing_mode:"tracks",midi_routing:base}}};
assert.equal(h.courseRule(section,"ura",{include_ura:true}),section.difficulty_rules.oni);
assert.equal(h.courseRule(section,"hard",{course_sources:{hard:"oni"}}),section.difficulty_rules.oni);
const html=fs.readFileSync(require("node:path").join(__dirname,"../src/taikolab/ui/static/index.html"),"utf8");
assert.ok(html.indexOf("section-midi-routing.js")<html.indexOf("/static/app.js"));
assert.ok(html.includes('value="adjust">Adjust inherited routing'));
console.log("Sprint 15H section routing browser-independent bindings passed");
// Exercise actual editor listener/state functions without needing a WebView.
const vm=require("node:vm"),path=require("node:path");
const app=fs.readFileSync(path.join(__dirname,"../src/taikolab/ui/static/app.js"),"utf8");
const start=app.indexOf("let sectionMidiDraft=null, sectionMidiAdjustment=null");
const end=app.indexOf("let instrumentReferenceToken=",start);
assert.ok(start>=0&&end>start);
const els={};
const el=id=>els[id]??=( {value:"",disabled:false,textContent:"",addEventListener(event,fn){this[event]=fn;}});
el("diffSelect").value="oni";
const context=vm.createContext({
  TaikoSectionMidi:h,structuredClone,document:{getElementById:el},
  state:{songId:"test",selectedSectionIdx:0,data:{overrides:{midi_routing:base,sections:[{difficulty_rules:{}}]}}},
  instrumentReferenceData:{sha256:base.sha256,tracks:[{id:"t0:ch0",role:"guitar"},{id:"t1:ch1",role:"bass"}]},
  midiFamilyLabels:{guitar:"Guitar",bass:"Bass"},showToast(){},
  bindMidiDevelopment(prefix,callback){els.dev=callback;},
});
vm.runInContext(app.slice(start,end)+"\npaintSectionMidiRouting=()=>{}; populateSectionMidiRouting();",context);
assert.equal(el("secMidiMode").value,"inherit");
el("secMidiMode").value="adjust";el("secMidiMode").change();
vm.runInContext('setSectionMidiValue("role_weights",0,"bass")',context);
els.dev("handoff_support",0);
const payload=vm.runInContext("readSectionMidiRouting()",context);
assert.equal(payload.midi_routing_mode,"adjust");
assert.equal(payload.midi_routing,null);
assert.equal(payload.midi_routing_adjustment.role_weights.bass,0);
assert.equal(payload.midi_routing_adjustment.handoff_support,0);
assert.equal(base.role_weights.bass,60);
el("secMidiResetAdjust").click();
assert.equal(vm.runInContext("readSectionMidiRouting().midi_routing_adjustment.role_weights.bass",context),undefined);
el("secMidiMode").value="inherit";el("secMidiMode").change();
assert.equal(vm.runInContext("readSectionMidiRouting().midi_routing_adjustment",context),null);
console.log("Actual Section Builder mode/change/reset bindings passed");
