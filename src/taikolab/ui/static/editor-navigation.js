/* Pure navigation and selection helpers. No note or chart mutation. */
(function(root,factory){
  const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;else root.TaikoNavigation=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  function timeAtDistance(distance,map){
    const a=map?.segments;
    if(!a?.length||!Number.isFinite(distance))return null;
    let lo=0,hi=a.length;
    while(lo<hi){const mid=(lo+hi)>>1;if(a[mid].distanceStart<=distance)lo=mid+1;else hi=mid;}
    const s=a[Math.max(0,lo-1)];
    return s.speed>0?s.start+(distance-s.distanceStart)/s.speed:null;
  }
  function monotonic(map){
    return Boolean(map?.segments?.length&&map.segments.every((s,i,a)=>s.speed>0&&
      Number.isFinite(s.distanceStart)&&Number.isFinite(s.distanceEnd)&&s.distanceEnd>=s.distanceStart&&
      (!i||s.distanceStart>=a[i-1].distanceEnd-1e-7)));
  }
  function fitZoom(distance,width,hitX,reference,min,max,step){
    if(!(distance>0&&width>hitX+24&&step>0))return null;
    const raw=(width-hitX-24)*reference/distance;
    return Math.max(min,Math.min(max,Math.floor(raw/step)*step));
  }
  // Exact musical distance, independent of playback BPM or padded render grids.
  function burstGroups(notes,measures,rolls,denominator="auto",includeEighth=false){
    const starts=[];let total=0;
    for(const m of measures){starts[m.measure_idx]=total;total+=m.numerator/m.denominator;}
    const sorted=[...notes].sort((a,b)=>a.time-b.time);
    const allowed=denominator==="auto"?[...(includeEighth?[8]:[]),12,16,24,32,48,64,96,128,192]:[Number(denominator)];
    const pos=n=>{
      const m=measures[n.mIdx];
      return m&&!m.free_timing&&n.grid>0&&!n.identityAmbiguous?starts[n.mIdx]+n.sIdx/n.grid*m.numerator/m.denominator:NaN;
    };
    const edges=[];
    for(let i=1;i<sorted.length;i++){
      const a=sorted[i-1],b=sorted[i],diff=pos(b)-pos(a);
      const interveningFree=measures.slice(a.mIdx,b.mIdx+1).some(m=>m.free_timing);
      const blocked=interveningFree||rolls.some(r=>r.start<b.time-1e-8&&r.end>a.time+1e-8);
      edges.push(!blocked&&Number.isFinite(diff)?allowed.find(d=>Math.abs(diff-1/d)<1e-6)||0:0);
    }
    const candidates=[];
    for(let i=0;i<edges.length;){
      const d=edges[i];if(!d){i++;continue;}
      let j=i+1;while(j<edges.length&&edges[j]===d)j++;
      candidates.push({start:i,end:j,denominator:d});i=j;
    }
    // At a change of subdivision, two runs may share an endpoint. Assign
    // it once: favor the denser musical run, then the longer run.
    candidates.sort((a,b)=>b.denominator-a.denominator||(b.end-b.start)-(a.end-a.start)||a.start-b.start);
    const used=new Set(),groups=[];
    for(const r of candidates){
      let a=r.start;
      while(a<=r.end){
        while(a<=r.end&&used.has(a))a++;
        let z=a;while(z<=r.end&&!used.has(z))z++;
        if(z-a>=2){
          for(let i=a;i<z;i++)used.add(i);
          groups.push({notes:sorted.slice(a,z),denominator:r.denominator,start:a});
        }
        a=z+1;
      }
    }
    return groups.sort((a,b)=>a.start-b.start);
  }
  function burstLengths(notes,measures,rolls,denominator,includeEighth=false){
    const lengths=new Map(notes.map(n=>[n.key,1]));
    for(const g of burstGroups(notes,measures,rolls,denominator,includeEighth))
      for(const n of g.notes)lengths.set(n.key,g.notes.length);
    return lengths;
  }
  function referenceClassification(notes,measures,sourceSpans,hits,overrides={}){
    if(!Array.isArray(sourceSpans)||!sourceSpans.length||!hits?.length)
      return {error:"Original MIDI drum reference or source measure geometry is unavailable."};
    if(sourceSpans.some((s,i)=>!Number.isFinite(s.start_sec)||!Number.isFinite(s.end_sec)||s.end_sec<=s.start_sec||(i&&Math.abs(sourceSpans[i-1].end_sec-s.start_sec)>.025)))
      return {error:"Source measure geometry is discontinuous or invalid."};
    // Explicitly tapped/replaced source geometry cannot safely be indexed
    // against the old analysis. Don't pretend all its hits were generated.
    if((overrides.custom_downbeats?.length||0)>=2||overrides.tempo_anchors?.length)
      return {error:"Source matching unavailable with a custom tapped/tempo grid."};
    let spans=sourceSpans;
    const pairs=new Set(overrides.meter_pair_starts||[]),singles=new Set(overrides.meter_pair_singletons||[]);
    if(pairs.size||singles.size){
      if(overrides.meter_pair_source_count!==spans.length)return {error:"Source meter pairing cannot be verified."};
      const merged=[];
      for(let i=0;i<spans.length;i++){
        const a=spans[i];
        if(pairs.has(i)){
          const b=spans[i+1];
          if(!b||pairs.has(i+1)||singles.has(i)||singles.has(i+1)||a.numerator!==3||a.denominator!==4||b.numerator!==3||b.denominator!==4||Math.abs(a.end_sec-b.start_sec)>.025)
            return {error:"Source meter pairing cannot be verified."};
          merged.push({...a,end_sec:b.end_sec,numerator:6,denominator:8});i++;
        }else merged.push(singles.has(i)?{...a,numerator:3,denominator:8}:a);
      }
      spans=merged;
    }
    if(measures.length>spans.length||(measures.length!==spans.length&&overrides.trim_end_sec==null))
      return {error:"Current chart measure count differs from the source grid."};
    if(measures.some((m,i)=>m.measure_idx!==i||(!m.free_timing&&(m.numerator!==spans[i].numerator||m.denominator!==spans[i].denominator))))
      return {error:"Current meter differs from the source grid. Source matching paused."};
    const times=hits.map(h=>Number(h.time_sec)).filter(Number.isFinite).sort((a,b)=>a-b);
    // Collapse simultaneous kit attacks. A single source onset can match one
    // playable hit; color/size don't affect timing provenance.
    const unique=[];for(const t of times)if(!unique.length||t-unique.at(-1)>.008)unique.push(t);
    if(!unique.length)return {error:"No usable MIDI drum reference."};
    const possible=[],known=new Set(),matched=new Set(),used=new Set();
    for(const n of notes){
      const m=measures[n.mIdx],s=spans[n.mIdx];
      if(!n.key||n.identityAmbiguous||!m||m.free_timing||!s||!(n.grid>0)||!(s.end_sec>s.start_sec))continue;
      if(overrides.trim_end_sec!=null&&n.mIdx===measures.length-1&&m.end_sec>=overrides.trim_end_sec-.001)continue;
      known.add(n.key);
      const duration=s.end_sec-s.start_sec,t=s.start_sec+duration*n.sIdx/n.grid;
      const tol=Math.min(.055,Math.max(.030,duration/(2*n.grid)+.006));
      let lo=0,hi=unique.length;
      while(lo<hi){const mid=(lo+hi)>>1;if(unique[mid]<t-tol)lo=mid+1;else hi=mid;}
      for(let j=lo;j<unique.length&&unique[j]<=t+tol;j++)possible.push({key:n.key,j,error:Math.abs(t-unique[j])});
    }
    possible.sort((a,b)=>a.error-b.error||a.j-b.j||a.key.localeCompare(b.key));
    for(const p of possible)if(!matched.has(p.key)&&!used.has(p.j)){matched.add(p.key);used.add(p.j);}
    return {source:matched,added:new Set([...known].filter(k=>!matched.has(k))),unknown:notes.length-known.size};
  }
  function matchingNotes(notes,scope,measures,rolls,kind,denominator,nth,includeEighth=false,reference=null){
    const sorted=[...notes].sort((a,b)=>a.time-b.time);
    const eligible=sorted.filter(n=>n.key&&!n.identityAmbiguous&&scope(n));
    const colors={don:[1,3],ka:[2,4],small:[1,2],big:[3,4],smallDon:[1],smallKa:[2],bigDon:[3],bigKa:[4]};
    if(colors[kind])return eligible.filter(n=>colors[kind].includes(n.code));
    if(kind==="nth")return eligible.filter((_,i)=>(i+1)%Math.max(1,nth)===0);
    if(kind==="all")return eligible;
    if(kind==="addedHits"||kind==="sourceHits")return eligible.filter(n=>reference?.[kind==="addedHits"?"added":"source"]?.has(n.key));
    const groups=burstGroups(sorted,measures,rolls,denominator,includeEighth);
    const size={double:2,triple:3,quad:4,stream:5}[kind];
    const keys=new Set();
    for(const g of groups){
      if(kind==="allBursts"||(kind==="addedBursts"&&g.notes.some(n=>reference?.added?.has(n.key)))||
         (size&&(kind==="stream"?g.notes.length>=size:g.notes.length===size)))
        for(const n of g.notes)keys.add(n.key);
    }
    return eligible.filter(n=>keys.has(n.key));
  }
  return {timeAtDistance,monotonic,fitZoom,burstGroups,burstLengths,matchingNotes,referenceClassification};
});
