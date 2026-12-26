const assert=require("node:assert/strict");
const {buildTicks,createScheduler}=require("../src/taikolab/ui/static/chart-metronome.js");
const m=(start,end,num=4,den=4,free=false)=>({start_sec:start,end_sec:end,numerator:num,denominator:den,free_timing:free});
const times=x=>x.map(t=>Number(t.time.toFixed(9)));
assert.deepEqual(times(buildTicks([m(0,2),m(2,3)],"half")),[0,1,2,2.5]);
assert.deepEqual(times(buildTicks([m(0,2),m(2,3)],"beat")),[0,.5,1,1.5,2,2.25,2.5,2.75]);
assert.deepEqual(buildTicks([m(0,2)],"half").map(t=>t.accent),[true,false]);
assert.deepEqual(times(buildTicks([m(0,1.5,6,8)],"half")),[0,.75]);
assert.deepEqual(times(buildTicks([m(0,2.5,5,4)],"half")),[0,.5,1,1.5,2]);
assert.deepEqual(times(buildTicks([m(0,1.75,7,8)],"beat")),[0,.25,.5,.75,1,1.25,1.5]);
assert.deepEqual(buildTicks([m(0,2,4,4,true)],"beat"),[]);
assert.deepEqual(buildTicks([m(0,2)],"off"),[]);
assert.deepEqual(times(buildTicks([m(0,2)],"half",()=>.2,()=>2.4)),[.2,1.3]);
assert.deepEqual(times(buildTicks([m(-1,1)],"half")),[0]);
const ticks=buildTicks([m(0,2),m(2,3)],"beat");
let played=[],cancelled=[];
const sched=createScheduler((tick,delay)=>{
  played.push([tick.time,delay]);
  return ()=>cancelled.push(tick.time);
});
const frame=(time,now,extra={})=>sched.update({ticks,time,now,playing:true,...extra});
frame(0,0);
frame(.01,10);
frame(.48,480); // recover after a frame stall, not a whole backlog
frame(.49,490);
assert.deepEqual(played.map(x=>x[0]),[0,.5]);
assert.ok(Math.abs(played[1][1]-.02)<1e-6);
frame(.49,491,{playing:false});
assert.ok(cancelled.includes(.5));
played=[];sched.reset();
frame(1,1000,{speed:.5});
frame(1.23,1460,{speed:.5});
frame(1.24,1480,{speed:.5});
assert.deepEqual(played.map(x=>x[0]),[1]); // next tick is 1.5
frame(1.49,1980,{speed:.5});
assert.equal(played[1][0],1.5);
assert.ok(Math.abs(played[1][1]-.02)<1e-6);
played=[];sched.reset();
frame(1.48,2000,{end:1.5});
assert.deepEqual(played,[]); // cannot leak a click beyond loop end
sched.reset();frame(0,2010,{end:1.5});
assert.deepEqual(played.map(x=>x[0]),[0]);
played=[];sched.reset();frame(1.99,3000);frame(.49,3010);
assert.deepEqual(played.map(x=>x[0]),[2,.5]); // backward seek resets cursor
console.log("Chart metronome timing and scheduling checks passed.");
