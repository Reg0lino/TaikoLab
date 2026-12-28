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
  function dna(notes,rolls,keys,rollKeys,measures,denominator,nav,range,includeEighth=false){
    const selected=notes.filter(n=>keys.has(n.key)),spans=rolls.filter(r=>rollKeys.has(r.startKey));
    const groups={2:0,3:0,4:0,5:0};let partial=0;
    for(const g of nav.burstGroups(notes,measures,rolls,denominator,includeEighth)){
      const count=g.notes.length,n=g.notes.filter(x=>keys.has(x.key)).length;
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
  function motifBounds(hitBars,range,length){
    if(!hitBars.length)return fail("Select ordinary notes first.");
    const low=Math.min(...hitBars),high=Math.max(...hitBars)+1;
    if(!Number.isInteger(low)||!Number.isInteger(high)||low<0||high>length)return fail("Selection contains invalid source bars.");
    // Treat the right range edge as half-open, except when an actual selected
    // hit belongs to the following bar. Keep deliberate silent bars.
    if(!range||!Number.isFinite(range.lo)||!Number.isFinite(range.hi)||range.lo<0||range.hi<range.lo||range.hi>length+1e-6)return {first:low,last:high,width:high-low};
    const first=Math.min(low,Math.floor(range.lo+1e-7));
    const last=Math.min(length,Math.max(high,Math.ceil(range.hi-1e-7)));
    return {first,last,width:last-first};
  }
  function motifDestination(bounds,target,count,length){
    if(bounds.error)return bounds;
    const {first,last,width}=bounds;
    if(!Number.isInteger(count)||count<1||count>8)return fail("Copies must be a whole number from 1 to 8.");
    if(!Number.isInteger(target)||target<0||target>=length)return fail("Choose a valid highway target bar (#0–#"+(length-1)+").");
    const stop=target+width*count;
    if(stop>length)return fail("Destination needs "+(width*count)+" bars; only "+(length-target)+" remain.");
    if(target<last&&stop>first)return fail("Destination #"+target+"–#"+(stop-1)+" overlaps source #"+first+"–#"+(last-1)+".");
    return {first,last,width,target,stop};
  }
  function motifPlan(api,course,selected,range,target,count,variation,overwrite,ledger){
    const src=api.scan(course);if(src.error)return src;
    const hits=src.events.filter(p=>p.code<=4&&selected.has(p.key));
    if(!hits.length||hits.length!==selected.size)return fail("Select ordinary hits with valid positions.");
    const bounds=motifBounds(hits.map(p=>p.m),range,course.measures.length);
    const targetPlan=motifDestination(bounds,target,count,course.measures.length);if(targetPlan.error)return targetPlan;
    const {first,last,width,stop}=targetPlan;
    for(let i=0;i<width*count;i++){
      const a=course.measures[first+i%width],b=course.measures[target+i];
      if(a.free_timing||b.free_timing||a.numerator!==b.numerator||a.denominator!==b.denominator)return fail("Source and destination must share metered bar geometry.");
    }
    if(src.rolls.some(r=>r.start.u<last&&r.end.u>=first))return fail("A roll or balloon touches the source bars. Choose another range.");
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
  return {ghostEvents,dna,motifBounds,motifDestination,motifPlan};
});
