"""TaikoLab Chart Rebuilder: grid metronome and contained pattern previews."""
import argparse
import ast
import datetime
import json
import shutil
from pathlib import Path

CHANGES = {'src/taikolab/ui/static/app.js': [('let referenceMasterGain = null;',
                                    'let referenceMasterGain = null;\nlet metronomeMasterGain = null;'),
                                   ('    referenceMasterGain.connect(comp).connect(audioCtx.destination);',
                                    '    referenceMasterGain.connect(comp).connect(audioCtx.destination);\n'
                                    '    metronomeMasterGain = audioCtx.createGain();\n'
                                    '    metronomeMasterGain.gain.value = '
                                    'Number(document.getElementById("metronomeVol").value || "0.45");\n'
                                    '    metronomeMasterGain.connect(audioCtx.destination);'),
                                   ('function playReferenceSound(drumClass) {',
                                    'function playGridMetronomeTick(tick, delaySec) {\n'
                                    '  ensureAudioCtx();\n'
                                    '  const now = audioCtx.currentTime + Math.max(0, delaySec);\n'
                                    '  const osc = audioCtx.createOscillator();\n'
                                    '  const gain = audioCtx.createGain();\n'
                                    '  osc.type = "triangle";\n'
                                    '  osc.frequency.setValueAtTime(tick.accent ? 1180 : 820, now);\n'
                                    '  gain.gain.setValueAtTime(0.001, now);\n'
                                    '  gain.gain.linearRampToValueAtTime(tick.accent ? 0.50 : 0.34, now + '
                                    '0.002);\n'
                                    '  gain.gain.exponentialRampToValueAtTime(0.001, now + 0.035);\n'
                                    '  osc.connect(gain).connect(metronomeMasterGain);\n'
                                    '  osc.onended = () => { osc.disconnect(); gain.disconnect(); };\n'
                                    '  osc.start(now);\n'
                                    '  osc.stop(now + 0.04);\n'
                                    '  return () => { try { osc.stop(audioCtx.currentTime); } catch (_) {} '
                                    '};\n'
                                    '}\n'
                                    'const chartMetronome = '
                                    'TaikoChartMetronome.createScheduler(playGridMetronomeTick);\n'
                                    'let metronomeGridCache = null;\n'
                                    'function resetChartMetronome() {\n'
                                    '  chartMetronome.reset();\n'
                                    '}\n'
                                    'function updateChartMetronome(course, startAt, endAt, offsetDelta) {\n'
                                    '  const mode = document.getElementById("metronomeMode").value;\n'
                                    '  if (!course || mode === "off" || !wavesurfer?.isPlaying()) {\n'
                                    '    resetChartMetronome();\n'
                                    '    return;\n'
                                    '  }\n'
                                    '  const old = metronomeGridCache;\n'
                                    '  if (!old || old.course !== course || old.measures !== course.measures '
                                    '||\n'
                                    '      old.data !== state.data || old.editSeq !== state.editSeq || '
                                    'old.mode !== mode ||\n'
                                    '      old.offsetDelta !== offsetDelta || old.previewTimes !== '
                                    'state.gridPreviewTimes) {\n'
                                    '    metronomeGridCache = {\n'
                                    '      course, measures:course.measures, data:state.data, '
                                    'editSeq:state.editSeq,\n'
                                    '      mode, offsetDelta, previewTimes:state.gridPreviewTimes,\n'
                                    '      ticks: TaikoChartMetronome.buildTicks(course.measures, mode, '
                                    'startAt, endAt),\n'
                                    '    };\n'
                                    '  }\n'
                                    '  const sec = state.loopSection ? '
                                    'state.data?.overrides?.sections?.[state.selectedSectionIdx] : null;\n'
                                    '  const end = sec ? Math.min(sec.end_sec, getSectionTrimLimitSec()) : '
                                    'Infinity;\n'
                                    '  chartMetronome.update({\n'
                                    '    ticks:metronomeGridCache.ticks, time:getCurrentTimeSec(), '
                                    'playing:true,\n'
                                    '    speed:Number(document.getElementById("speedSelect").value) || 1,\n'
                                    '    end, now:performance.now(),\n'
                                    '  });\n'
                                    '}\n'
                                    '\n'
                                    'function playReferenceSound(drumClass) {'),
                                   ('function seekToSec(t) {\n  const dur',
                                    'function seekToSec(t) {\n  resetChartMetronome();\n  const dur'),
                                   ('function initWaveSurfer(audioUrl) {\n  waveformRegionsReady',
                                    'function initWaveSurfer(audioUrl) {\n'
                                    '  resetChartMetronome();\n'
                                    '  waveformRegionsReady'),
                                   ('  wavesurfer.on("interaction", (t) => {\n    state.viewTime = t;\n  });',
                                    '  wavesurfer.on("interaction", (t) => {\n'
                                    '    resetChartMetronome();\n'
                                    '    state.viewTime = t;\n'
                                    '  });\n'
                                    '  wavesurfer.on("seeking", resetChartMetronome);\n'
                                    '  wavesurfer.on("pause", resetChartMetronome);\n'
                                    '  wavesurfer.on("finish", resetChartMetronome);'),
                                   ('  const curT = getCurrentTimeSec();\n'
                                    '  const highwayT = getHighwayDisplayTime',
                                    '  if (!course) resetChartMetronome();\n'
                                    '  const curT = getCurrentTimeSec();\n'
                                    '  const highwayT = getHighwayDisplayTime'),
                                   ('    state.laneTimeMap = createLaneTimeMap(\n      course,',
                                    '    updateChartMetronome(course, mStartAt, mEndAt, offsetDelta);\n'
                                    '    state.laneTimeMap = createLaneTimeMap(\n'
                                    '      course,'),
                                   ('function chartBuilderActionAllowed(target) {',
                                    'function chartBuilderActionAllowed(target) {\n'
                                    '  if (target?.closest?.("#metronomeMode,#metronomeVol")) return true;'),
                                   ('document.getElementById("speedSelect").addEventListener("change", (e) '
                                    '=> {\n'
                                    '  if (wavesurfer)',
                                    'document.getElementById("speedSelect").addEventListener("change", (e) '
                                    '=> {\n'
                                    '  resetChartMetronome();\n'
                                    '  if (wavesurfer)'),
                                   ('["referenceVol", "lblReferenceVol"]])',
                                    '["referenceVol", "lblReferenceVol"], ["metronomeVol", '
                                    '"lblMetronomeVol"]])'),
                                   ('document.getElementById("btnPlay").addEventListener("click", (e) => {',
                                    'document.getElementById("metronomeMode").addEventListener("change", e '
                                    '=> {\n'
                                    '  resetChartMetronome();\n'
                                    '  if (e.target.value !== "off") ensureAudioCtx();\n'
                                    '});\n'
                                    'document.getElementById("metronomeVol").addEventListener("input", e => '
                                    '{\n'
                                    '  const v = Number(e.target.value);\n'
                                    '  rememberMixerLevel("metronomeVol", v);\n'
                                    '  document.getElementById("lblMetronomeVol").textContent = '
                                    '`${Math.round(v * 100)}%`;\n'
                                    '  if (metronomeMasterGain && audioCtx) '
                                    'metronomeMasterGain.gain.setValueAtTime(v, audioCtx.currentTime);\n'
                                    '});\n'
                                    'window.addEventListener("pagehide", resetChartMetronome);\n'
                                    'document.getElementById("btnPlay").addEventListener("click", (e) => {'),
                                   ('  state.loopSection = !state.loopSection;\n  e.target.classList.toggle',
                                    '  resetChartMetronome();\n'
                                    '  state.loopSection = !state.loopSection;\n'
                                    '  e.target.classList.toggle')],
 'src/taikolab/ui/static/chart-dna-editor.js': [],
 'src/taikolab/ui/static/index.html': [('        <label class="mixer-lbl">Music <input',
                                        '        <label title="Independent grid click: Half-time plays beats '
                                        '1 and 3 in 4/4; Every beat follows the meter. Compound meters use '
                                        'dotted beats. Free-timing bars are silent.">Metronome\n'
                                        '          <select id="metronomeMode">\n'
                                        '            <option value="off" selected>Off</option>\n'
                                        '            <option value="half">Half-time (1 &amp; 3)</option>\n'
                                        '            <option value="beat">Every beat</option>\n'
                                        '          </select>\n'
                                        '        </label>\n'
                                        '        <label class="mixer-lbl" title="Independent metronome click '
                                        'volume.">Metro\n'
                                        '          <input type="range" id="metronomeVol" min="0" max="1" '
                                        'step="0.05" value="0.45" />\n'
                                        '          <span id="lblMetronomeVol">45%</span>\n'
                                        '        </label>\n'
                                        '        <label class="mixer-lbl">Music <input'),
                                       ('pattern-visuals.css?v=2', 'pattern-visuals.css?v=3'),
                                       ('  <script src="/static/app.js?v=musical-hybrid-1"></script>',
                                        '  <script src="/static/chart-metronome.js?v=1"></script>\n'
                                        '  <script src="/static/app.js?v=metronome-1"></script>'),
                                       ('chart-dna-editor.js?v=1', 'chart-dna-editor.js?v=2')],
 'src/taikolab/ui/static/pattern-visuals.css': []}
NEW_FILES = {'src/taikolab/ui/static/chart-metronome.js': '/* Chart-relative click track. No audio asset, note edits, or '
                                              'server work. */\n'
                                              '(function(root) {\n'
                                              '  "use strict";\n'
                                              '  function buildTicks(measures, mode, startAt, endAt) {\n'
                                              '    if (mode !== "half" && mode !== "beat") return [];\n'
                                              '    const ticks = [];\n'
                                              '    for (let i = 0; i < measures.length; i++) {\n'
                                              '      const m = measures[i];\n'
                                              '      const start = Number(startAt ? startAt(m,i) : '
                                              'm.start_sec);\n'
                                              '      const end = Number(endAt ? endAt(m,i) : m.end_sec);\n'
                                              '      const num = Number(m.numerator), den = '
                                              'Number(m.denominator);\n'
                                              '      if (m.free_timing || !Number.isFinite(start) || '
                                              '!Number.isFinite(end) || end <= start ||\n'
                                              '          !Number.isInteger(num) || num < 1 || num > 128 || '
                                              '!Number.isInteger(den) || den < 1) continue;\n'
                                              '      // Compound meters have dotted beats, e.g. two pulses '
                                              'per 6/8.\n'
                                              '      const compound = den === 8 && num >= 6 && num % 3 === '
                                              '0;\n'
                                              '      const beats = compound ? num / 3 : num;\n'
                                              "      // Half-time: 1/3 in 4/4; don't collapse short two-beat "
                                              'meters to one pulse.\n'
                                              '      const stride = mode === "half" && beats > 2 ? 2 : 1;\n'
                                              '      for (let b = 0; b < beats; b += stride) {\n'
                                              '        const time = start + (end-start)*b/beats;\n'
                                              '        if (time >= 0) ticks.push({time, accent:b===0});\n'
                                              '      }\n'
                                              '    }\n'
                                              '    ticks.sort((a,b)=>a.time-b.time);\n'
                                              '    // Guard malformed overlapping bars against double clicks '
                                              'at the same time.\n'
                                              '    const unique=[];\n'
                                              '    for (const t of ticks) {\n'
                                              '      const last=unique[unique.length-1];\n'
                                              '      if (last && Math.abs(t.time-last.time)<1e-6) '
                                              'last.accent ||= t.accent;\n'
                                              '      else unique.push(t);\n'
                                              '    }\n'
                                              '    return unique;\n'
                                              '  }\n'
                                              '\n'
                                              '  function lowerBound(ticks, time) {\n'
                                              '    let lo=0, hi=ticks.length;\n'
                                              '    while(lo<hi) {\n'
                                              '      const mid=(lo+hi)>>>1;\n'
                                              '      if(ticks[mid].time<time) lo=mid+1; else hi=mid;\n'
                                              '    }\n'
                                              '    return lo;\n'
                                              '  }\n'
                                              '\n'
                                              '  // Independent cursor and cancellable 35ms lookahead. Raw '
                                              'media time is\n'
                                              '  // authoritative, not frame interpolation, note events or '
                                              'highway speed.\n'
                                              '  function createScheduler(playTick) {\n'
                                              '    let grid=null, rate=1, limit=Infinity, cursor=0, '
                                              'lastTime=null,lastNow=null;\n'
                                              '    let pending=[];\n'
                                              '    function reset() {\n'
                                              '      for (const item of pending) {\n'
                                              '        try { item.cancel?.(); } catch (_) {}\n'
                                              '      }\n'
                                              '      pending=[];\n'
                                              '      grid=null; cursor=0; lastTime=null; lastNow=null;\n'
                                              '    }\n'
                                              '    function update({ticks, time, playing, speed=1, '
                                              'end=Infinity, now}) {\n'
                                              '      if (!playing || !ticks?.length || '
                                              '!Number.isFinite(time) || !Number.isFinite(now) || '
                                              '!(speed>0)) {\n'
                                              '        if(grid!==null || pending.length) reset();\n'
                                              '        return;\n'
                                              '      }\n'
                                              '      pending=pending.filter(item=>item.doneAt>now);\n'
                                              '      const elapsed=lastNow===null?0:(now-lastNow)/1000;\n'
                                              '      const delta=lastTime===null?0:time-lastTime;\n'
                                              '      const changed=grid!==ticks || rate!==speed || '
                                              'limit!==end;\n'
                                              '      const jump=lastNow!==null && (elapsed<0 || elapsed>.15 '
                                              '|| delta<-.01 || delta>elapsed*speed+.07);\n'
                                              '      if(changed || jump) {\n'
                                              '        reset();\n'
                                              '        grid=ticks; rate=speed; limit=end;\n'
                                              '        cursor=lowerBound(ticks,time-.008);\n'
                                              '      }\n'
                                              "      // Don't emit a backlog after a late frame.\n"
                                              '      while(cursor<ticks.length && '
                                              'ticks[cursor].time<time-.04*speed) cursor++;\n'
                                              '      const until=Math.min(end,time+.035*speed);\n'
                                              '      while(cursor<ticks.length && ticks[cursor].time<until) '
                                              '{\n'
                                              '        const tick=ticks[cursor++];\n'
                                              '        if(tick.time>=end) break;\n'
                                              '        const delay=Math.max(0,(tick.time-time)/speed);\n'
                                              '        const cancel=playTick(tick,delay);\n'
                                              '        pending.push({cancel,doneAt:now+delay*1000+100});\n'
                                              '      }\n'
                                              '      lastTime=time; lastNow=now;\n'
                                              '    }\n'
                                              '    return {update,reset};\n'
                                              '  }\n'
                                              '  const api={buildTicks,lowerBound,createScheduler};\n'
                                              '  if(typeof module!=="undefined" && module.exports) '
                                              'module.exports=api;\n'
                                              '  else root.TaikoChartMetronome=api;\n'
                                              '})(typeof window!=="undefined"?window:globalThis);\n',
 'tests/test_chart_metronome.js': 'const assert=require("node:assert/strict");\n'
                                  'const '
                                  '{buildTicks,createScheduler}=require("../src/taikolab/ui/static/chart-metronome.js");\n'
                                  'const '
                                  'm=(start,end,num=4,den=4,free=false)=>({start_sec:start,end_sec:end,numerator:num,denominator:den,free_timing:free});\n'
                                  'const times=x=>x.map(t=>Number(t.time.toFixed(9)));\n'
                                  'assert.deepEqual(times(buildTicks([m(0,2),m(2,3)],"half")),[0,1,2,2.5]);\n'
                                  'assert.deepEqual(times(buildTicks([m(0,2),m(2,3)],"beat")),[0,.5,1,1.5,2,2.25,2.5,2.75]);\n'
                                  'assert.deepEqual(buildTicks([m(0,2)],"half").map(t=>t.accent),[true,false]);\n'
                                  'assert.deepEqual(times(buildTicks([m(0,1.5,6,8)],"half")),[0,.75]);\n'
                                  'assert.deepEqual(times(buildTicks([m(0,2.5,5,4)],"half")),[0,1,2]);\n'
                                  'assert.deepEqual(times(buildTicks([m(0,1.75,7,8)],"beat")),[0,.25,.5,.75,1,1.25,1.5]);\n'
                                  'assert.deepEqual(buildTicks([m(0,2,4,4,true)],"beat"),[]);\n'
                                  'assert.deepEqual(buildTicks([m(0,2)],"off"),[]);\n'
                                  'assert.deepEqual(times(buildTicks([m(0,2)],"half",()=>.2,()=>2.4)),[.2,1.3]);\n'
                                  'assert.deepEqual(times(buildTicks([m(-1,1)],"half")),[0]);\n'
                                  'const ticks=buildTicks([m(0,2),m(2,3)],"beat");\n'
                                  'let played=[],cancelled=[];\n'
                                  'const sched=createScheduler((tick,delay)=>{\n'
                                  '  played.push([tick.time,delay]);\n'
                                  '  return ()=>cancelled.push(tick.time);\n'
                                  '});\n'
                                  'const '
                                  'frame=(time,now,extra={})=>sched.update({ticks,time,now,playing:true,...extra});\n'
                                  'frame(0,0);\n'
                                  'frame(.01,10);\n'
                                  'frame(.48,480); // recover after a frame stall, not a whole backlog\n'
                                  'frame(.49,490);\n'
                                  'assert.deepEqual(played.map(x=>x[0]),[0,.5]);\n'
                                  'assert.ok(Math.abs(played[1][1]-.02)<1e-6);\n'
                                  'frame(.49,491,{playing:false});\n'
                                  'assert.ok(cancelled.includes(.5));\n'
                                  'played=[];sched.reset();\n'
                                  'frame(1,1000,{speed:.5});\n'
                                  'frame(1.23,1460,{speed:.5});\n'
                                  'frame(1.24,1480,{speed:.5});\n'
                                  'assert.deepEqual(played.map(x=>x[0]),[1]); // next tick is 1.5\n'
                                  'frame(1.49,1980,{speed:.5});\n'
                                  'assert.equal(played[1][0],1.5);\n'
                                  'assert.ok(Math.abs(played[1][1]-.02)<1e-6);\n'
                                  'played=[];sched.reset();\n'
                                  'frame(1.48,2000,{end:1.5});\n'
                                  'assert.deepEqual(played,[]); // cannot leak a click beyond loop end\n'
                                  'sched.reset();frame(0,2010,{end:1.5});\n'
                                  'assert.deepEqual(played.map(x=>x[0]),[0]);\n'
                                  'played=[];sched.reset();frame(1.99,3000);frame(.49,3010);\n'
                                  'assert.deepEqual(played.map(x=>x[0]),[2,.5]); // backward seek resets '
                                  'cursor\n'
                                  'console.log("Chart metronome timing and scheduling checks passed.");\n',
 'tests/test_chart_metronome.py': '"""Frontend wiring and optional executable transport-clock tests."""\n'
                                  'from pathlib import Path\n'
                                  'import shutil\n'
                                  'import subprocess\n'
                                  'import pytest\n'
                                  '\n'
                                  'ROOT = Path(__file__).resolve().parents[1]\n'
                                  'STATIC = ROOT / "src" / "taikolab" / "ui" / "static"\n'
                                  '\n'
                                  '\n'
                                  'def test_metronome_is_independent_and_uses_visible_measure_grid():\n'
                                  '    js = (STATIC / "app.js").read_text(encoding="utf-8")\n'
                                  '    html = (STATIC / "index.html").read_text(encoding="utf-8")\n'
                                  '    assert \'id="metronomeMode"\' in html\n'
                                  '    assert \'id="metronomeVol"\' in html\n'
                                  '    assert html.index("chart-metronome.js") < html.index("app.js?v=")\n'
                                  '    assert "TaikoChartMetronome.buildTicks(course.measures, mode, '
                                  'startAt, endAt)" in js\n'
                                  '    assert "updateChartMetronome(course, mStartAt, mEndAt, offsetDelta)" '
                                  'in js\n'
                                  '    assert "osc.connect(gain).connect(metronomeMasterGain)" in js\n'
                                  '    assert \'wavesurfer.on("pause", resetChartMetronome)\' in js\n'
                                  '    assert "Chart Rebuilder" in html\n'
                                  '\n'
                                  '\n'
                                  'def test_pattern_preview_has_contained_responsive_strip():\n'
                                  '    css = (STATIC / "pattern-visuals.css").read_text(encoding="utf-8")\n'
                                  '    assert ".cb-pattern .dna-pattern-strip" in css\n'
                                  '    assert "grid-auto-columns:minmax(0,1fr)" in css\n'
                                  '    assert "overflow:hidden" in css\n'
                                  '\n'
                                  '\n'
                                  'def test_js_metronome_clock():\n'
                                  '    node = shutil.which("node")\n'
                                  '    if not node:\n'
                                  '        pytest.skip("Node.js unavailable; frontend clock tests run '
                                  'separately.")\n'
                                  '    subprocess.run([node, str(ROOT / "tests" / '
                                  '"test_chart_metronome.js")], check=True)\n'}
CSS_APPEND = '\n/* Rebuilder examples are single visual strips, not eight independent grid\n   children. Override the legacy per-hit grid container only in this panel. */\n.cb-pattern-examples {\n  display:grid !important;\n  grid-template-columns:repeat(2,minmax(0,1fr)) !important;\n  gap:4px !important;\n  min-width:0;\n}\n.cb-pattern-examples > .cb-pattern {\n  display:flex !important;\n  align-items:center;\n  justify-content:center;\n  min-width:0 !important;\n  width:100%;\n  box-sizing:border-box;\n  overflow:hidden;\n  padding:3px 5px !important;\n  height:auto !important;\n  min-height:24px;\n}\n.cb-pattern [data-source-pattern] {\n  display:flex;\n  justify-content:center;\n  width:100%;\n  min-width:0;\n}\n.cb-pattern .dna-pattern-strip {\n  display:grid !important;\n  grid-auto-flow:column;\n  grid-auto-columns:minmax(0,1fr);\n  align-items:center;\n  justify-items:center;\n  gap:2px;\n  width:min(100%,144px);\n  min-width:0;\n  margin:0 auto;\n}\n.cb-pattern .dna-pattern-dot {\n  width:min(12px,100%);\n  height:auto;\n  aspect-ratio:1;\n  margin:0;\n  flex:none;\n}\n.cb-pattern .dna-pattern-dot.dna-rest { width:min(5px,100%); margin:0; }\n'
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()
    updates = {}
    try:
        for name, edits in CHANGES.items():
            path = root / name
            text = path.read_text(encoding="utf-8")
            for old, new in edits:
                if text.count(old) != 1:
                    raise ValueError(f"{name}: expected one matching source anchor {old[:80]!r}. Nothing written.")
                text = text.replace(old, new, 1)
            if name.endswith(("app.js", "index.html", "chart-dna-editor.js")):
                text = text.replace("Chart Builder", "Chart Rebuilder")
            if name.endswith("pattern-visuals.css"):
                if "/* Rebuilder examples are single visual strips" in text:
                    raise ValueError("Rebuilder preview rules already present")
                text = text.rstrip() + "\n" + CSS_APPEND
            if name.endswith(".py"):
                ast.parse(text, filename=name)
            updates[name] = text
        for name, text in NEW_FILES.items():
            if (root / name).exists():
                raise ValueError(f"New file already exists: {name}")
            if name.endswith(".py"):
                ast.parse(text, filename=name)
            updates[name] = text
        todo = root / "TODO.md"
        if todo.exists():
            updates["TODO.md"] = todo.read_text(encoding="utf-8").replace("- [ ] Editor: independent chart-synced metronome", "- [x] Editor: independent chart-synced metronome").rstrip() + "\n\n## Chart Rebuilder polish\n\n- [x] Grid metronome, Half-time/Every beat, separate volume.\n- [x] Chart Rebuilder labels and bounded pattern previews.\n- [ ] Verify metronome live (variable BPM, loop, seek, speed, global offset) and preview layout.\n- [ ] Next: default profile overhaul on successful Hybrid engine.\n"
    except (OSError, ValueError, SyntaxError) as exc:
        raise SystemExit(f"Validation failed: {exc}") from exc
    print(f"Validated {len(updates)} files. Alignment untouched; all existing phrase styles unchanged.")
    if args.check:
        return
    backup = root / ".taikolab_patch_backup" / ("chart-rebuilder-metronome-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir(parents=True)
    existed = {name: (root / name).exists() for name in updates}
    for name in updates:
        if not existed[name]: continue
        target = backup / name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(root / name, target)
    (backup / "manifest.json").write_text(json.dumps(existed, indent=2), encoding="utf-8")
    written = []
    try:
        for name,text in updates.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".taikolab-metronome-tmp")
            if tmp.exists():
                raise OSError(f"Unexpected temporary file: {tmp}")
            try:
                tmp.write_text(text,encoding="utf-8",newline="\n")
                tmp.replace(path)
                written.append(name)
            finally:
                if tmp.exists():
                    tmp.unlink()
    except Exception:
        for name in reversed(written):
            if existed[name]: shutil.copy2(backup / name, root / name)
            else: (root / name).unlink(missing_ok=True)
        raise
    print(f"Applied. Backup: {backup.relative_to(root)}")

if __name__ == "__main__":
    main()
