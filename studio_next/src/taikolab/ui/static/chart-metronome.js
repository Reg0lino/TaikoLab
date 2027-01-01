/* Chart-relative click track. No audio asset, note edits, or server work. */
(function(root) {
  "use strict";
  function buildTicks(measures, mode, startAt, endAt) {
    if (mode !== "half" && mode !== "beat") return [];
    const ticks = [];
    for (let i = 0; i < measures.length; i++) {
      const m = measures[i];
      const start = Number(startAt ? startAt(m,i) : m.start_sec);
      const end = Number(endAt ? endAt(m,i) : m.end_sec);
      const num = Number(m.numerator), den = Number(m.denominator);
      if (m.free_timing || !Number.isFinite(start) || !Number.isFinite(end) || end <= start ||
          !Number.isInteger(num) || num < 1 || num > 128 || !Number.isInteger(den) || den < 1) continue;
      // Compound meters have dotted beats, e.g. two pulses per 6/8.
      const compound = den === 8 && num >= 6 && num % 3 === 0;
      const beats = compound ? num / 3 : num;
      // Half-time: 1/3 in 4/4; don't collapse short two-beat meters to one pulse.
      const stride = mode === "half" && beats >= 4 && beats % 2 === 0 ? 2 : 1;
      for (let b = 0; b < beats; b += stride) {
        const time = start + (end-start)*b/beats;
        if (time >= 0) ticks.push({time, accent:b===0});
      }
    }
    ticks.sort((a,b)=>a.time-b.time);
    // Guard malformed overlapping bars against double clicks at the same time.
    const unique=[];
    for (const t of ticks) {
      const last=unique[unique.length-1];
      if (last && Math.abs(t.time-last.time)<1e-6) last.accent ||= t.accent;
      else unique.push(t);
    }
    return unique;
  }

  function lowerBound(ticks, time) {
    let lo=0, hi=ticks.length;
    while(lo<hi) {
      const mid=(lo+hi)>>>1;
      if(ticks[mid].time<time) lo=mid+1; else hi=mid;
    }
    return lo;
  }

  // Independent cursor and cancellable 35ms lookahead. Raw media time is
  // authoritative, not frame interpolation, note events or highway speed.
  function createScheduler(playTick) {
    let grid=null, rate=1, limit=Infinity, cursor=0, lastTime=null,lastNow=null;
    let pending=[];
    function reset() {
      for (const item of pending) {
        try { item.cancel?.(); } catch (_) {}
      }
      pending=[];
      grid=null; cursor=0; lastTime=null; lastNow=null;
    }
    function update({ticks, time, playing, speed=1, end=Infinity, now}) {
      if (!playing || !ticks?.length || !Number.isFinite(time) || !Number.isFinite(now) || !(speed>0)) {
        if(grid!==null || pending.length) reset();
        return;
      }
      pending=pending.filter(item=>item.doneAt>now);
      const elapsed=lastNow===null?0:(now-lastNow)/1000;
      const delta=lastTime===null?0:time-lastTime;
      const changed=grid!==ticks || rate!==speed || limit!==end;
      const jump=lastNow!==null && (elapsed<0 || elapsed>.15 || delta<-.01 || delta>elapsed*speed+.07);
      if(changed || jump) {
        reset();
        grid=ticks; rate=speed; limit=end;
        cursor=lowerBound(ticks,time-.008);
      }
      // Don't emit a backlog after a late frame.
      while(cursor<ticks.length && ticks[cursor].time<time-.04*speed) cursor++;
      const until=Math.min(end,time+.035*speed);
      while(cursor<ticks.length && ticks[cursor].time<until) {
        const tick=ticks[cursor++];
        if(tick.time>=end) break;
        const delay=Math.max(0,(tick.time-time)/speed);
        let cancel;
        try { cancel=playTick(tick,delay); } catch (error) {
          console.warn("Metronome click could not be scheduled:", error);
        }
        pending.push({cancel,doneAt:now+delay*1000+100});
      }
      lastTime=time; lastNow=now;
    }
    return {update,reset};
  }
  const api={buildTicks,lowerBound,createScheduler};
  if(typeof module!=="undefined" && module.exports) module.exports=api;
  else root.TaikoChartMetronome=api;
})(typeof window!=="undefined"?window:globalThis);
