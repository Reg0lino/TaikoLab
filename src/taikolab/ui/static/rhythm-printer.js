/* Manual-only procedural rhythm printer. Never reads MIDI, audio or global source policies.
   Exact fractional note editing, bounded physical pace, and no timing changes. */
(function(root,factory){
  const api=factory();
  if(typeof module==="object"&&module.exports)module.exports=api;
  else root.TaikoRhythmPrinter=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const EPS=1e-8;
  const fail=error=>({error});
  const patterns={
    doubles:"Doubles",triples:"Triples",quads:"Quads",streams:"Short streams",
    punk:"Punk calls",gallop:"Gallops",mixed:"Mixed pockets"
  };
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  function random(seed){
    let s=(Number(seed)>>>0)||1;
    return ()=>{s^=s<<13;s^=s>>>17;s^=s<<5;return (s>>>0)/4294967296;};
  }
  function normalize(raw){
    return {
      pattern:Object.hasOwn(patterns,raw.pattern)?raw.pattern:"punk",
      pulse:[.5,1,2].includes(Number(raw.pulse))?Number(raw.pulse):1,
      pace:["regular","mixed","double"].includes(raw.pace)?raw.pace:"mixed",
      family:["native","six","triplet"].includes(raw.family)?raw.family:"native",
      cap:clamp(Number(raw.cap)||220,120,300),
      density:clamp(Number(raw.density)||65,10,100),
      variation:clamp(Number(raw.variation)||0,0,100),
      colors:["don","ka","calls","alternating","mixed"].includes(raw.colors)?raw.colors:"calls",
      rest:raw.rest!==false, seed:Number(raw.seed)>>>0
    };
  }
  function baseGrid(m,o){
    const n=Number(m.numerator),d=Number(m.denominator);
    const b=o.family==="six"?n*6/d:o.family==="triplet"?n*24/d:n*16/d;
    // six means six uniformly spaced cells in a 4/4 bar.
    // Scale by actual meter duration; no meter or BPM conversion.
    return b*o.pulse;
  }
  function time(course,p){
    const m=course.measures[p.m];
    return m.start_sec+(m.end_sec-m.start_sec)*p.n/p.d;
  }
  function groupSize(pattern,phase,rand){
    if(pattern==="doubles")return 2;
    if(pattern==="triples")return 3;
    if(pattern==="quads")return 4;
    if(pattern==="streams")return 5+Math.floor(rand()*3);
    if(pattern==="gallop")return phase%2===0?2:3;
    if(pattern==="punk"){
      const phrases=[[3,1,3,3],[1,3,1,3],[3,3,2,2],[3,1,3,2],[3,3,3,1]];
      return phrases[Math.floor(phase/4)%phrases.length][phase%4];
    }
    return [2,3,3,4,1,5][Math.floor(rand()*6)];
  }
  function colorGroup(o,bar,group,k,rand){
    if(o.colors==="don")return 1;
    if(o.colors==="ka")return 2;
    if(o.colors==="alternating")return 1+(k+group)%2;
    let c=o.colors==="calls"?1+bar%2:1+group%2;
    if(o.colors==="mixed"&&rand()<o.variation/200)c=3-c;
    // Same-family calls are mostly stable; selected endings may vary.
    if(o.colors==="calls"&&group%3===2&&k>=2&&rand()<o.variation/180)c=3-c;
    return c;
  }
  const lowerBound=(xs,t)=>{
    let lo=0,hi=xs.length;while(lo<hi){const mid=(lo+hi)>>1;if(xs[mid]<t)lo=mid+1;else hi=mid;}return lo;
  };
  function clearAt(xs,t,gap){
    const i=lowerBound(xs,t);
    return (i===0||t-xs[i-1]>=gap-EPS)&&(i===xs.length||xs[i]-t>=gap-EPS);
  }
  function plan(api,course,range,ledger,raw){
    if(!api?.scan||!api?.planWrites||!course?.measures?.length)return fail("Exact note editor unavailable.");
    if(!range||!Number.isFinite(range.lo)||!Number.isFinite(range.hi)||range.lo<0||range.hi>course.measures.length+EPS||range.hi<range.lo)
      return fail("Select a valid passage.");
    const o=normalize(raw),scan=api.scan(course);
    if(scan.error)return scan;
    if(scan.rolls.some(r=>r.end.u>=range.lo-EPS&&(range.inclusive?r.start.u<=range.hi+EPS:r.start.u<range.hi-EPS)))
      return fail("A roll or balloon touches this range. Select only ordinary notes, or exclude the complete roll.");
    const first=Math.max(0,Math.floor(range.lo)),end=Math.min(course.measures.length,Math.floor(range.hi)+1);
    if(end-first>64)return fail("Print at most 64 bars at a time.");
    const oldIn=scan.events.filter(e=>api.inside(e.u,range));
    const outside=scan.events.filter(e=>!api.inside(e.u,range)&&e.code>=1).map(e=>time(course,e)).sort((a,b)=>a-b);
    const gap=15/o.cap,rand=random(o.seed);
    const generated=[],skipped=[],affected=new Set(),preview=[];
    let phase=0,maxRate=0;
    for(let i=first;i<end;i++){
      const m=course.measures[i],dur=m.end_sec-m.start_sec;
      if(range.hi<=i+EPS&&!range.inclusive)break;
      if(m.free_timing||!Number.isFinite(dur)||dur<=0)return fail("Free-timing or invalid measure at #"+i+".");
      const base=baseGrid(m,o);
      if(!Number.isInteger(base)||base<3||base>128){
        skipped.push({bar:i,reason:"Incompatible pulse/meter grid"});continue;
      }
      const regularOK=dur/base>=gap-EPS,fastOK=dur/(2*base)>=gap-EPS;
      if((o.pace==="double"&&!fastOK)||(o.pace!=="double"&&!regularOK)){
        skipped.push({bar:i,reason:"Speed ceiling"});continue;
      }
      const nLocal=Number(m.numerator),dLocal=Number(m.denominator);
      // Compound meters use dotted pulse groups unless the user deliberately
      // chose the evenly spaced or triplet overlay grid.
      const compound=o.family==="native"&&dLocal===8&&nLocal%3===0;
      let window=compound?6:o.family==="six"?3:4;
      if(o.family==="triplet")window=6;
      const stepGrid=base*2;
      const bar=[];
      const barOutside=outside.slice();
      // Previous printed notes and unchanged earlier skipped bars are neighbors.
      for(const p of generated)barOutside.push(time(course,p));
      for(const e of oldIn)if(e.m<i&&!affected.has(e.m)&&e.code>=1)barOutside.push(time(course,e));
      barOutside.sort((a,b)=>a-b);
      let g=0;
      for(let j=0;j<base;j+=window){
        const left=j*2,right=Math.min(base,j+window)*2;
        // Deterministic cadence plus seeded variation, not random per-note spray.
        const chance=o.density/100;
        if(g>0&&rand()>chance){g++;phase++;continue;}
        const speed=o.pace==="double"?2:o.pace==="mixed"&&fastOK&&((phase+Math.floor(rand()*2))%3===2)?2:1;
        const stride=2/speed;
        let size=groupSize(o.pattern,phase,rand);
        if(o.pattern==="punk"&&phase%4===3&&o.rest&&i===end-1)size=Math.min(size,2);
        // A long stream may occupy two adjacent pulse windows; reserve the
        // second window and never concatenate into an unbounded chain.
        const span=(size>4&&speed===1)?Math.min(stepGrid,right+window*2):right;
        let placed=null;const choices=[];
        // Try first grid-aligned start that fits entirely inside selection.
        for(let start=left;start<span;start+=stride){
          const group=Array.from({length:size},(_,k)=>({m:i,n:start+k*stride,d:stepGrid}));
          if(group.at(-1).n>=span||!group.every(p=>api.inside(api.unit(p),range)))continue;
          if(o.rest&& group.at(-1).n>=stepGrid-stride && i===end-1)continue;
          const ts=group.map(p=>time(course,p));
          if(ts.some(t=>!clearAt(barOutside,t,gap)))continue;
          // Leave at least one unprinted subdivision between ordinary pockets.
          if(bar.length&&ts[0]-time(course,bar.at(-1))<dur/stepGrid*stride*1.9-EPS)continue;
          choices.push(group);
        }
        if(choices.length)placed=choices.length>1&&rand()<o.variation/100?
          choices[Math.floor(rand()*choices.length)]:choices[0];
        if(placed){
          for(const [k,p] of placed.entries()){
            p.code=colorGroup(o,i-first,g,k,rand);
            bar.push(p);const t=time(course,p);barOutside.splice(lowerBound(barOutside,t),0,t);
          }
          if(placed.length>1)maxRate=Math.max(maxRate,15/(dur/stepGrid*stride));
          if(placed.at(-1).n>=right)j+=window;
        }
        g++;phase++;
      }
      // Do not delete a selected measure when the chosen pattern cannot fit.
      if(!bar.length){skipped.push({bar:i,reason:"No complete pocket fits inside selection"});continue;}
      affected.add(i);generated.push(...bar);
      const chars=Array(stepGrid).fill("·");
      for(const p of bar)chars[p.n]=p.code===1?"D":"K";
      preview.push({bar:i,grid:stepGrid,pattern:chars.join(""),notes:bar.length});
    }
    if(!generated.length)return fail("No playable pattern fits this selection and ceiling. Try regular pace, fewer notes per pocket, a wider range or a different pulse.");
    // Safety check against preserved notes in a later skipped bar.
    const preserved=scan.events.filter(e=>e.code>=1&&(!api.inside(e.u,range)||!affected.has(e.m))).map(e=>({t:time(course,e),made:false}));
    const events=preserved.concat(generated.map(p=>({t:time(course,p),made:true}))).sort((a,b)=>a.t-b.t);
    for(let i=1;i<events.length;i++){
      const a=events[i-1],b=events[i];
      if(a.made||b.made){
        if(b.t-a.t<gap-EPS)
          return fail("Printed notes would be too close to a preserved neighboring note. Widen the selection or lower the pace.");
        maxRate=Math.max(maxRate,15/(b.t-a.t));
      }
    }
    const replaced=oldIn.filter(e=>affected.has(e.m)&&e.code<=4);
    const writes=replaced.map(e=>({...e,code:0})).concat(generated);
    const exact=api.planWrites(course,writes,ledger,affected);
    if(exact.error)return exact;
    return {...exact,generated,removed:replaced.length,added:generated.length,skipped,preview,
      maxRate:Math.round(maxRate*10)/10,options:o,affected:[...affected]};
  }
  return {patterns,normalize,plan};
});
