/* Small pure editor helpers; usable in the browser and Node tests. */
(function(root) {
  "use strict";
  function gcd(a,b) { while(b) [a,b]=[b,a%b]; return Math.abs(a)||1; }
  function lcm(a,b) { return a/gcd(a,b)*b; }
  function gridSpec(m, choice) {
    if (choice === "chart") {
      const den=Number(m.notes?.length || m.grid || 16);
      return Number.isInteger(den) && den>0 ? {den,step:1}:null;
    }
    const n=Number(m.numerator), d=Number(m.denominator), sub=Number(choice);
    if (![n,d,sub].every(v=>Number.isInteger(v)&&v>0)) return null;
    const g=gcd(n*sub,d);
    return {den:n*sub/g,step:d/g};
  }
  function key(diff,m,n,d) {
    const g=gcd(n,d);
    return diff+":"+m+":p"+n/g+"/"+d/g;
  }
  function quantizePlan(measures, notes, rolls, selected, choice, diff) {
    const fail=error=>({error});
    const chosen=new Set(selected.map(n=>n.key));
    const occupied=new Set(notes.filter(n=>!chosen.has(n.key)).map(n=>key(diff,n.mIdx,n.sIdx,n.grid)));
    const targets=new Set(), moves=[], keys=[], resolution=new Map();
    for (const n of selected) {
      const m=measures[n.mIdx];
      if (!m || m.free_timing) return fail("Free-timing measures cannot be quantized to a musical grid.");
      const spec=gridSpec(m,choice);
      if (!spec || spec.den>4096) return fail("Grid is not representable in this measure.");
      const {den,step}=spec;
      // Stay within this measure; do not move notes across authored downbeats.
      const pos=Math.min(Math.floor((den-1)/step),Math.max(0,Math.round(n.sIdx/n.grid*den/step)))*step;
      const dest=key(diff,n.mIdx,pos,den);
      const source=key(diff,n.mIdx,n.sIdx,n.grid);
      if (n.key!==source) return fail("A selected note has a legacy or rounded edit identity; quantize after resolving it.");
      if (targets.has(dest)||occupied.has(dest)) return fail("Quantization would merge notes. Choose a finer subdivision or smaller selection.");
      targets.add(dest); keys.push(dest);
      if (dest===source) continue;
      const dur=m.end_sec-m.start_sec;
      const time=n.time+(pos/den-n.sIdx/n.grid)*dur;
      if (rolls.some(r=>time>=r.start-1e-7&&time<=r.end+1e-7)) return fail("Quantization would overlap a roll or balloon.");
      const reduced=den/gcd(pos,den);
      const length=lcm(resolution.get(n.mIdx)||m.notes.length,reduced);
      if (length>4096) return fail("Quantization exceeds the exact grid limit; choose a compatible subdivision.");
      resolution.set(n.mIdx,length);
      moves.push({source,dest,code:n.code});
    }
    const patch={};
    for(const m of moves) patch[m.source]=0;
    for(const m of moves) patch[m.dest]=m.code;
    return {patch,keys,moved:moves.length};
  }
  function measureSignature(m) {
    if(!m) return "";
    const events=[];
    for(let i=0;i<m.notes.length;i++) if(m.notes[i]) {
      const g=gcd(i,m.notes.length);
      events.push([i/g,m.notes.length/g,m.notes[i]]);
    }
    return JSON.stringify([m.start_sec,m.end_sec,m.bpm,m.numerator,m.denominator,m.gogo,m.barline_off,m.free_timing,m.scroll,events]);
  }
  function historyAffected(before,after,preferred) {
    const ranges=[];
    for(const c of after?.courses||[]) {
      const other=before?.courses?.find(x=>x.difficulty===c.difficulty);
      const old=new Map((other?.measures||[]).map(m=>[m.measure_idx,m]));
      const next=new Map((c.measures||[]).map(m=>[m.measure_idx,m]));
      const changed=[...new Set([...old.keys(),...next.keys()])].filter(i=>measureSignature(old.get(i))!==measureSignature(next.get(i)));
      if(!changed.length && JSON.stringify(other?.balloon_counts)!==JSON.stringify(c.balloon_counts)){
        const balloons=(c.measures||[]).filter(m=>m.notes.some(n=>n===7||n===9)).map(m=>m.measure_idx);
        changed.push(...balloons);
      }
      if(changed.length) ranges.push({difficulty:c.difficulty,first:Math.min(...changed),last:Math.max(...changed)});
    }
    return ranges.find(x=>x.difficulty===preferred)||ranges[0]||null;
  }
  const api={gridSpec,quantizePlan,historyAffected};
  if(typeof module!=="undefined"&&module.exports) module.exports=api;
  else root.TaikoEditorCorrectness=api;
})(typeof window!=="undefined"?window:globalThis);
