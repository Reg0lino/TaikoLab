/* Non-mutating selection DNA and guarded motif planning. */
(function(root,factory){
  const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;else root.TaikoComparison=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const fail=error=>({error});
  function ghostEvents(course,offset){
    const hits=[],rolls=[];let pending=null;
    for(const m of course.measures){
      for(let i=0;i<m.notes.length;i++){
        const code=m.notes[i];if(!code)continue;
        const time=m.start_sec+offset+(m.end_sec-m.start_sec)*i/m.notes.length;
        if(code>=1&&code<=4)hits.push({time,code});
        else if([5,6,7,9].includes(code))pending={start:time,code};
        else if(code===8&&pending){rolls.push({...pending,end:time});pending=null;}
      }
    }
    return {hits,rolls};
  }
  function dna(notes,rolls,keys,rollKeys,measures,denominator,nav,range){
    const selected=notes.filter(n=>keys.has(n.key)),spans=rolls.filter(r=>rollKeys.has(r.startKey));
    const lengths=nav.burstLengths(notes,measures,rolls,denominator);
    const sorted=[...notes].sort((a,b)=>a.time-b.time);
    const groups={2:0,3:0,4:0,5:0};let partial=0;
    for(let i=0;i<sorted.length;){
      const count=lengths.get(sorted[i].key)||1;
      const group=sorted.slice(i,i+count);i+=count;
      if(count<=1)continue;
      const n=group.filter(x=>keys.has(x.key)).length;
      if(n===count)groups[Math.min(5,count)]++;
      else if(n)partial++;
    }
    const times=[...selected.map(n=>n.time),...spans.flatMap(r=>[r.start,r.end])];
    const duration=range?range[1]-range[0]:times.length?Math.max(...times)-Math.min(...times):0;
    const hitTimes=selected.map(n=>n.time).sort((a,b)=>a-b);let j=0,peak=0;
    for(let i=0;i<hitTimes.length;i++){while(hitTimes[i]-hitTimes[j]>=1)j++;peak=Math.max(peak,i-j+1);}
    return {hits:selected.length,rolls:spans.length,ka:selected.filter(n=>n.code===2||n.code===4).length,
      big:selected.filter(n=>n.code>=3).length,duration,avg:duration>0?selected.length/duration:null,peak,groups,partial};
  }
  function motifPlan(api,course,selected,range,target,count,variation,overwrite,ledger){
    const src=api.scan(course);if(src.error)return src;
    const hits=src.events.filter(p=>p.code<=4&&selected.has(p.key));
    if(!hits.length||hits.length!==selected.size)return fail("Select ordinary hits with valid positions.");
    const first=range?Math.floor(range.lo):Math.min(...hits.map(p=>p.m));
    const last=range?(range.inclusive?Math.floor(range.hi)+1:Math.ceil(range.hi-1e-8)):Math.max(...hits.map(p=>p.m))+1;
    const width=last-first;
    if(!Number.isInteger(target)||!Number.isInteger(count)||count<1||count>8||width<1||first<0||last>course.measures.length||target<last||target+width*count>course.measures.length)return fail("Destination must be after the source and fit fully in the chart.");
    if(hits.some(p=>p.m<first||p.m>=last))return fail("Source range no longer matches the selection.");
    const stop=target+width*count;
    for(let i=0;i<width*count;i++){
      const a=course.measures[first+i%width],b=course.measures[target+i];
      if(a.free_timing||b.free_timing||a.numerator!==b.numerator||a.denominator!==b.denominator)return fail("Source and destination must share metered bar geometry.");
    }
    if(src.rolls.some(r=>r.start.u<stop&&r.end.u>=target))return fail("A roll or balloon touches the destination. Choose another range.");
    const old=src.events.filter(p=>p.m>=target&&p.m<stop);
    if(old.length&&!overwrite)return fail("Destination contains notes. Enable Replace target bars or choose an empty area.");
    const affected=new Set(Array.from({length:width*count},(_,i)=>target+i));
    const writes=old.map(p=>({...p,code:0}));let flipped=0;
    variation=Math.max(0,Math.min(100,Number(variation)||0));
    for(let r=0;r<count;r++){
      const order=hits.map((p,i)=>({i,rank:Math.imul((i+1)^(Math.imul(r+1,0x9e3779b9)),0x85ebca6b)>>>0})).sort((a,b)=>a.rank-b.rank);
      const varied=new Set(order.slice(0,Math.round(hits.length*variation/100)).map(p=>p.i));
      for(const [i,p] of hits.entries()){
        const code=varied.has(i)?(p.code%2?p.code+1:p.code-1):p.code;
        if(code!==p.code)flipped++;
        writes.push({...p,m:target+r*width+p.m-first,code});
      }
    }
    const plan=api.planWrites(course,writes,ledger,affected);
    return plan.error?plan:{...plan,first,last,target,stop,removed:old.length,copied:hits.length*count,flipped};
  }
  return {ghostEvents,dna,motifPlan};
});
