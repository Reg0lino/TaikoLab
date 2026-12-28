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
  function burstLengths(notes,measures,rolls,denominator){
    const starts=[];let total=0;
    for(const m of measures){
      starts[m.measure_idx]=total;
      total+=m.numerator/m.denominator;
    }
    const sorted=[...notes].sort((a,b)=>a.time-b.time);
    const lengths=new Map();let group=[];
    function flush(){for(const n of group)lengths.set(n.key,group.length);group=[];}
    function position(n){
      const m=measures[n.mIdx];
      return m&&!m.free_timing&&n.grid>0?starts[n.mIdx]+n.sIdx/n.grid*m.numerator/m.denominator:NaN;
    }
    for(const n of sorted){
      const prev=group.at(-1);
      if(prev){
        const diff=position(n)-position(prev);
        const occupied=rolls.some(r=>r.start<n.time-1e-8&&r.end>prev.time+1e-8);
        if(!Number.isFinite(diff)||Math.abs(diff-1/denominator)>1e-6||occupied)flush();
      }
      group.push(n);
    }
    flush();return lengths;
  }
  function matchingNotes(notes,scope,measures,rolls,kind,denominator,nth){
    const sorted=[...notes].sort((a,b)=>a.time-b.time);
    const eligible=sorted.filter(n=>n.key&&!n.identityAmbiguous&&scope(n));
    const colors={don:[1,3],ka:[2,4],small:[1,2],big:[3,4],smallDon:[1],smallKa:[2],bigDon:[3],bigKa:[4]};
    if(colors[kind])return eligible.filter(n=>colors[kind].includes(n.code));
    if(kind==="nth")return eligible.filter((_,i)=>(i+1)%Math.max(1,nth)===0);
    if(kind==="all")return eligible;
    const lengths=burstLengths(sorted,measures,rolls,denominator);
    const size={double:2,triple:3,quad:4,stream:5}[kind];
    return size?eligible.filter(n=>kind==="stream"?lengths.get(n.key)>=size:lengths.get(n.key)===size):[];
  }
  return {timeAtDistance,monotonic,fitZoom,burstLengths,matchingNotes};
});
