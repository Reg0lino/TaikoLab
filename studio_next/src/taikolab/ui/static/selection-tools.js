/* Exact, non-mutating selection plans for TaikoLab. */
(function(root,factory){
  const api=factory(); if(typeof module==="object"&&module.exports)module.exports=api; else root.TaikoSelectionTools=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const EPS=1e-8, MAX=4096;
  const gcd=(a,b)=>b?gcd(b,a%b):Math.abs(a);
  const frac=(n,d)=>{const g=gcd(n,d);return [n/g,d/g];};
  const key=(diff,m,n,d)=>{const [p,q]=frac(n,d);return `${diff}:${m}:p${p}/${q}`;};
  const unit=(p)=>p.m+p.n/p.d;
  const inside=(u,r)=>u>=r.lo-EPS && (r.inclusive?u<=r.hi+EPS:u<r.hi-EPS);
  const fail=error=>({error});
  function scan(course){
    const events=[],rolls=[];let pending=null,balloon=0;
    for(const [i,m] of course.measures.entries()){
      if(m.measure_idx!==i||!Array.isArray(m.notes)||!m.notes.length||m.notes.length>MAX)return fail("Unsupported measure grid.");
      for(const [n,code] of m.notes.entries()){
        if(!code)continue;
        const p={m:i,n,d:m.notes.length,code};
        p.u=unit(p);p.key=key(course.difficulty,i,n,p.d);
        if(code>=1&&code<=4){if(pending)return fail("Ordinary hit inside a roll.");}
        else if([5,6,7,9].includes(code)){
          if(pending)return fail("Overlapping roll starts.");
          pending=p;if(code===7||code===9)p.balloon=balloon++;
        }else if(code===8){
          if(!pending)return fail("Unmatched roll ending.");
          rolls.push({start:pending,end:p});pending=null;
        }else return fail("Unsupported note marker.");
        events.push(p);
      }
    }
    if(pending)return fail("Unclosed roll.");
    return {events,rolls,balloonCount:balloon};
  }
  function timeUnit(times,t){
    if(t<=times[0])return 0;
    for(let i=0;i<times.length-1;i++){
      if(t<times[i+1])return i+(t-times[i])/(times[i+1]-times[i]);
    }return times.length-1;
  }
  function touchesRoll(r,range){
    return r.end.u>=range.lo-EPS && (range.inclusive?r.start.u<=range.hi+EPS:r.start.u<range.hi-EPS);
  }
  function validateLedger(course, measures, ledger){
    const prefix=course.difficulty+":", seen=new Set();
    for(const [k,v] of Object.entries(ledger||{})){
      if(!k.startsWith(prefix))continue;
      const parts=k.split(":"),i=Number(parts[1]);if(!measures.has(i))continue;
      const match=parts[2]?.match(/^p(\d+)\/(\d+)$/);
      if(!match)return "Legacy slot edits in the affected bars; rebuild or resolve them before this operation.";
      const n=Number(match[1]),d=Number(match[2]),grid=course.measures[i].notes.length;
      if(!Number.isSafeInteger(n)||!Number.isSafeInteger(d)||d<1||d>MAX||n<0||n>=d||n*grid%d!==0||key(course.difficulty,i,n,d)!==k)
        return "Rounded or noncanonical manual positions in affected bars; no edits applied.";
      if(seen.has(k))return "Duplicate ledger position.";seen.add(k);
      if(v && course.measures[i].notes[n*grid/d]!==v)return "Unresolved manual placement in affected bars; no edits applied.";
    }return null;
  }
  // Overlay exact fractions on current arrays. No position rounding, no intermediate mutations.
  function planWrites(course,writes,ledger,checkMeasures=null){
    const affected=checkMeasures||new Set(writes.map(p=>p.m)), error=validateLedger(course,affected,ledger);
    if(error)return fail(error);
    const grouped=new Map(),patch={},arrays=new Map();
    for(const p of writes){
      if(!course.measures[p.m]||p.d<1||p.n<0||p.n>=p.d||p.d>MAX)return fail("Unsupported note position.");
      const k=key(course.difficulty,p.m,p.n,p.d);
      patch[k]=p.code;
      if(!grouped.has(p.m))grouped.set(p.m,new Map());
      grouped.get(p.m).set(k,p);
    }
    for(const [i,group] of grouped){
      const old=course.measures[i].notes;
      let len=old.length;
      for(const p of group.values()){
        const [n,d]=frac(p.n,p.d);
        len=len/gcd(len,d)*d;
        if(len>MAX)return fail("Exact subdivision would exceed the 4096-slot grid limit.");
      }
      const next=Array(len).fill(0);
      old.forEach((v,n)=>{next[n*len/old.length]=v;});
      for(const p of group.values())next[p.n*len/p.d]=p.code;
      arrays.set(i,next);
    }
    return {patch,arrays};
  }
  function planTransfer(source,target,range,selected,ledger,sourceCounts,targetCounts){
    if(source.difficulty===target.difficulty||!Number.isFinite(range.lo)||!Number.isFinite(range.hi)||range.hi<range.lo)return fail("Invalid destination or range.");
    const src=scan(source),dst=scan(target);if(src.error||dst.error)return fail(src.error||dst.error);
    const affected=new Set();
    for(let i=Math.max(0,Math.floor(range.lo));i<source.measures.length&& (range.inclusive?i<=range.hi+EPS:i<range.hi-EPS);i++){
      const a=source.measures[i],b=target.measures[i];
      if(!b||a.numerator!==b.numerator||a.denominator!==b.denominator||
        Math.abs(a.start_sec-b.start_sec)>.001||Math.abs(a.end_sec-b.end_sec)>.001)
        return fail("Destination bar timing or meter differs; no notes changed.");
      affected.add(i);
    }
    if(!affected.size||range.hi>target.measures.length+EPS)return fail("Range is outside the destination course.");
    for(const r of dst.rolls)if(touchesRoll(r,range)&&(!inside(r.start.u,range)||!inside(r.end.u,range)))return fail("Destination roll crosses the replacement boundary. Expand the selection.");
    for(const r of src.rolls)if(!selected&&touchesRoll(r,range)&&(!inside(r.start.u,range)||!inside(r.end.u,range)))return fail("Source roll crosses the section boundary. Select the whole roll instead.");
    const wanted=src.events.filter(p=>inside(p.u,range)&&(!selected||selected.has(p.key)));
    const wantedKeys=new Set(wanted.map(p=>p.key));
    for(const r of src.rolls)if(wantedKeys.has(r.start.key)!==wantedKeys.has(r.end.key))return fail("Selection contains only part of a roll.");
    const existing=dst.events.filter(p=>inside(p.u,range));
    const writes=existing.map(p=>({...p,code:0})).concat(wanted);
    const plan=planWrites(target,writes,ledger,affected);if(plan.error)return plan;
    const counts=[];
    for(const p of dst.events)if(p.balloon!==undefined&&!inside(p.u,range))counts.push({u:p.u,count:targetCounts[p.balloon]??10});
    for(const p of wanted)if(p.balloon!==undefined)counts.push({u:p.u,count:sourceCounts[p.balloon]??10});
    counts.sort((a,b)=>a.u-b.u);
    return {...plan,counts:counts.map(p=>p.count),removed:existing.filter(p=>p.code<=4).length,
      copied:wanted.filter(p=>p.code<=4).length, markers:wanted.length};
  }
  function hash(s,seed=0){let h=(2166136261^seed)>>>0;for(const c of s){h=Math.imul(h^c.charCodeAt(0),16777619)>>>0;}return h;}
  function colorPlan(notes,percent,shuffle=false,seed=0){
    const goal=Math.round(notes.length*Math.max(0,Math.min(100,percent))/100);
    const ranked=[...notes].sort((a,b)=>hash(a.key,seed)-hash(b.key,seed)||a.key.localeCompare(b.key));
    const ka=new Set();
    if(shuffle)ranked.slice(0,goal).forEach(n=>ka.add(n.key));
    else {
      const current=ranked.filter(n=>n.code===2||n.code===4),don=ranked.filter(n=>n.code===1||n.code===3);
      current.slice(0,goal).forEach(n=>ka.add(n.key));
      don.slice(0,Math.max(0,goal-current.length)).forEach(n=>ka.add(n.key));
    }
    return notes.map(n=>({...n,newCode:(n.code>2?2:0)+(ka.has(n.key)?2:1)})).filter(n=>n.code!==n.newCode);
  }
  // Find a real musical grid point between two consecutive selected ordinary hits.
  // Prefer the requested grid; optional alternatives are tried only when it cannot
  // provide a playable opening. Long deliberate rests remain untouched.
  function enrichmentPocket(a,b,m,specs,maxResolution=m.notes.length){
    const dur=m.end_sec-m.start_sec;
    if(!Number.isFinite(dur)||dur<=0)return null;
    const left=a.n/a.d,right=b.n/b.d, gap=right-left;
    const minSec=.055, minFrac=minSec/dur;
    // Up to one quarter-note pulse (or compound dotted beat); never bridge a long rest.
    const pulse=m.denominator===8&&m.numerator>=6&&m.numerator%3===0?3/m.numerator:m.denominator/(4*m.numerator);
    if(gap*dur<2*minSec-EPS||gap>pulse+EPS||gap*dur>.75+EPS)return null;
    for(const spec of specs){
      if(!spec||!Number.isInteger(spec.den)||!Number.isInteger(spec.step)||spec.den<1||spec.den>MAX||spec.step<1)continue;
      const step=spec.step/spec.den;
      const first=Math.ceil((left+minFrac-EPS)/step),last=Math.floor((right-minFrac+EPS)/step);
      if(first>last)continue;
      // Center short gaps; for a wider opening add a pickup by the first hit instead
      // of filling every rest. Test alternate representable points if needed.
      const preferred=gap<=3*step+EPS?Math.round((left+right)/(2*step)):first;
      const indices=Array.from({length:last-first+1},(_,i)=>i+first).sort((x,y)=>Math.abs(x-preferred)-Math.abs(y-preferred)||x-y);
      for(const k of indices){
        const n=k*spec.step,d=spec.den;if(n<=0||n>=d)continue;
        const [p,q]=frac(n,d);
        if(maxResolution/gcd(maxResolution,q)*q>MAX)continue;
        return {m:b.m,n:p,d:q,code:a.code>2?a.code-2:a.code};
      }
    }
    return null;
  }
  function complexityPlan(course,selected,amount,gridSpec,ledger,options={}){
    const scanResult=scan(course);if(scanResult.error)return scanResult;
    const candidates=[], resolutions=new Map();
    const events=scanResult.events;
    const isSelected=p=>p.code>=1&&p.code<=4&&selected.has(p.key);
    for(let i=1;i<events.length;i++){
      const b=events[i],a=events[i-1],c=events[i+1];
      if(a.m!==b.m||!isSelected(a)||!isSelected(b))continue;
      const m=course.measures[b.m],spec=gridSpec(m);
      if(!spec||m.free_timing)continue;
      const step=spec.step/spec.den,spacing=b.u-a.u;
      if(amount<50){
        // Thin only interior consecutive hits, preserving both ends and meter beats.
        if(c&&c.m===b.m&&isSelected(c)&&Math.abs(spacing-step)<EPS&&Math.abs(c.u-b.u-step)<EPS&&
           Math.abs(b.n*m.numerator/b.d-Math.round(b.n*m.numerator/b.d))>EPS)candidates.push({...b,code:0});
      }else if(amount>50){
        const specs=options.enrichmentGrids?options.enrichmentGrids(m):[spec];
        const resolution=resolutions.get(b.m)||m.notes.length;
        const pocket=enrichmentPocket(a,b,m,specs,resolution);
        if(pocket){
          candidates.push(pocket);
          resolutions.set(b.m,resolution/gcd(resolution,pocket.d)*pocket.d);
        }
      }
    }
    // Disallow adjacent removals; the resulting group still has playable anchors.
    const safe=[];
    for(const p of candidates){
      if(amount<50&&safe.length&&safe.at(-1).m===p.m&&
         unit(p)-unit(safe.at(-1))<=gridSpec(course.measures[p.m]).step/gridSpec(course.measures[p.m]).den+EPS)continue;
      safe.push(p);
    }
    const strength=Math.abs(amount-50)/50;
    const count=strength>0&&safe.length?Math.max(1,Math.round(safe.length*strength)):0;
    const ranked=[...safe].sort((a,b)=>hash(key(course.difficulty,a.m,a.n,a.d))-hash(key(course.difficulty,b.m,b.n,b.d)));
    const writes=ranked.slice(0,count);
    const p=planWrites(course,writes,ledger);return p.error?p:{...p,changed:writes.length,writes};
  }
  return {key,unit,scan,timeUnit,inside,planTransfer,planWrites,colorPlan,complexityPlan,enrichmentPocket};
});
