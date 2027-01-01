const assert=require("node:assert/strict"),path=require("node:path");
const api=require("../src/taikolab/ui/static/studio-source.js");
const inventory={sha256:"a".repeat(64),midi_type:1,tracks:[
  {id:"t0:ch0",role:"bass"},{id:"t1:ch9",role:"drums"},{id:"t2:ch2",role:"guitar"}]};
const route={sha256:inventory.sha256,selected_ids:["t0:ch0","t1:ch9"],role_weights:{bass:100,drums:70,guitar:100},
  track_weights:{"t1:ch9":80},blend_mode:"adaptive_handoff",instrument_development:75,
  instrument_phrasing:35,sustain_rolls:20,handoff_support:25};
const opts={...api.defaults(),engine:"unified",lead:"bass",primary:"fallback"};
const before=JSON.stringify(route);
const payload=api.compile(route,inventory,opts);
assert.equal(JSON.stringify(route),before);
assert.deepEqual(payload.song.authorization.roles,["drums","bass"]);
assert.deepEqual(payload.song.authorization.midi.track_ids,route.selected_ids);
assert.deepEqual(payload.song.primary_roles,["bass"]);
assert.equal(payload.song.fallback,"when_primary_absent");
assert.equal(payload.song.development_strength,75);
assert.equal(payload.song.handoff_support,25);
assert.equal(api.compile(route,inventory,api.defaults()),null);
assert.equal(api.compile(route,inventory,{...opts,fidelity:"preserve"}).song.sustain_rolls,0);
assert.equal(api.compile(route,inventory,{...opts,fidelity:"revoice"}).song.development_strength,0);
assert.throws(()=>api.compile(route,{...inventory,sha256:"b".repeat(64)},opts),/Scan/);
assert.throws(()=>api.compile(route,inventory,{...opts,lead:"guitar"}),/no active/);
assert.throws(()=>api.compile(route,inventory,{...opts,lead:"auto"}),/specific lead/);
assert.throws(()=>api.compile({...route,role_weights:{bass:100,drums:0}},inventory,opts),/additional authorized/);
const restored=api.restore(payload,null);
assert.deepEqual(api.compile(restored.route,inventory,restored.options),payload);
assert.ok(api.restore({...payload,course_rules:{oni:{mode:"inherit"}}},route).options.unsupported);
assert.ok(api.restore({...payload,sections:[{}]},route).options.unsupported);
assert.throws(()=>api.compile(route,inventory,{...opts,savedRoles:["guitar"]}),/classification/);
if(process.argv.includes("--json"))process.stdout.write(JSON.stringify(payload));
else console.log("Source-guided Builder payload, guard and saved-state roundtrip passed.");
