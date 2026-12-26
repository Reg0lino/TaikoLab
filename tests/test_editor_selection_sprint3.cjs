const assert=require("node:assert/strict");
const path=require("node:path");
const tools=require(path.join(__dirname,"../src/taikolab/ui/static/selection-tools.js"));
const {gridSpec}=require(path.join(__dirname,"../src/taikolab/ui/static/editor-correctness.js"));
const bar=(i,notes,n=4,d=4)=>({measure_idx:i,start_sec:i*2,end_sec:(i+1)*2,numerator:n,denominator:d,notes});
const course=(difficulty,...measures)=>({difficulty,measures});
const s=course("oni",bar(0,[1,0,2,0,0,3,0,0]),bar(1,[7,0,0,8,0,0,0,0]),bar(2,[4,0,0,0]));
const t=course("hard",bar(0,[2,2,2,2,2,2,2,2]),bar(1,[5,0,0,8,0,9,0,8]),bar(2,[2,0,0,0]));
const ledger={"hard:0:p1/8":2,"hard:2:p0/1":2};
let p=tools.planTransfer(s,t,{lo:0,hi:2,inclusive:false},null,ledger,[23],[31]);
assert(!p.error,p.error);
assert.deepEqual(p.arrays.get(0),s.measures[0].notes);
assert.deepEqual(p.arrays.get(1),s.measures[1].notes);
assert(!p.arrays.has(2));
assert.equal(p.patch["hard:0:p1/8"],0);
assert(!Object.hasOwn(p.patch,"hard:2:p0/1"));
assert.deepEqual(p.counts,[23]);
assert.deepEqual(t.measures[0].notes,[2,2,2,2,2,2,2,2]); // planning read-only
p=tools.planTransfer(s,t,{lo:0,hi:.625,inclusive:true},new Set(["oni:0:p0/1","oni:0:p5/8"]),ledger,[23],[31]);
assert(!p.error,p.error);
assert.deepEqual(p.arrays.get(0),[1,0,0,0,0,3,2,2]); // selected gap cleared, outside retained
assert.deepEqual(p.counts,[31]);
p=tools.planTransfer(s,t,{lo:1.125,hi:1.625,inclusive:true},new Set(),ledger,[23],[31]);
assert.match(p.error,/Destination roll crosses/);
p=tools.planTransfer(s,t,{lo:1,hi:1.25,inclusive:false},null,ledger,[23],[31]);
assert.match(p.error,/roll crosses/);
const mismatch=course("normal",bar(0,[1,0,0,0],3,4));
assert.match(tools.planTransfer(s,mismatch,{lo:0,hi:1,inclusive:false},null,{},[],[]).error,/meter differs/);
assert.match(tools.planTransfer(s,t,{lo:0,hi:1,inclusive:false},null,{"hard:0:2":2},[],[]).error,/Legacy/);
const a=course("oni",bar(0,[1,2,3,0,0,0,0,0,0,0,0,0]));
const b=course("hard",bar(0,[2,0,0,0,2,0,0,0]));
p=tools.planTransfer(a,b,{lo:0,hi:.2,inclusive:true},null,{},[],[]);
assert(!p.error,p.error);
assert.equal(p.arrays.get(0).length,24);
assert.equal(p.arrays.get(0)[2],2); // source 1/12
assert.equal(p.arrays.get(0)[4],3); // source 1/6
assert.equal(p.arrays.get(0)[12],2); // unchanged target 1/2
// A source section may deliberately be entirely silent.
p=tools.planTransfer(course("oni",bar(0,[0,0,0,0])),b,{lo:0,hi:1,inclusive:false},null,{},[],[]);
assert(!p.error,p.error);assert(p.arrays.get(0).every(n=>n===0));
// Color distribution, size and determinism.
const hits=[1,1,2,3,4].map((code,i)=>({key:String(i),code}));
let changes=tools.colorPlan(hits,40);assert.equal(changes.length,0);
changes=tools.colorPlan(hits,100);assert.equal(changes.length,3);
assert(changes.every(n=>n.newCode===(n.code>2?4:2)));
changes=tools.colorPlan(hits,60,true,42);
const result=hits.map(n=>changes.find(c=>c.key===n.key)?.newCode||n.code);
assert.equal(result.filter(n=>n===2||n===4).length,3);
assert.deepEqual(result.map(n=>n>2),hits.map(n=>n.code>2));
// Simplify a run without erasing beat anchors, endpoints or unrelated notes.
const c=course("hard",bar(0,[1,1,1,1,2,0,0,0,0,0,0,0,0,0,0,0]));
let chosen=new Set(tools.scan(c).events.map(n=>n.key));
p=tools.complexityPlan(c,chosen,0,m=>gridSpec(m,"16"),{});
assert(!p.error,p.error);assert.equal(p.changed,2);
assert.deepEqual(p.arrays.get(0).slice(0,5),[1,0,1,0,2]);
const e=course("oni",bar(0,[1,0,2,0,1,0,0,0,0,0,0,0,0,0,0,0]));
chosen=new Set(tools.scan(e).events.map(n=>n.key));
p=tools.complexityPlan(e,chosen,100,m=>gridSpec(m,"16"),{});
assert(!p.error,p.error);assert.equal(p.changed,2);
assert.deepEqual(p.arrays.get(0).slice(0,5),[1,1,2,2,1]);
assert.equal(tools.complexityPlan(e,chosen,50,m=>gridSpec(m,"16"),{}).changed,0);
assert.equal(tools.complexityPlan(e,new Set(["oni:0:p0/1"]),100,m=>gridSpec(m,"16"),{}).changed,0);
console.log("Selection Sprint 3: replacement/rests, mixed subdivisions, roll boundaries, balloon order, ledger guards, color ratio, local complexity passed.");
