// Source checkboxes and the canonical follow-mode dropdown stay in sync.
const rhythmSourceModes = {
  drums:["drums"], vocals:["vocals"], guitar:["guitar"],
  hybrid:["drums","guitar"], drums_vocals:["drums","vocals"],
  vocals_guitar:["vocals","guitar"], all_balanced:["drums","vocals","guitar"],
};
function syncRhythmSourceChecks(id) {
  const select = document.getElementById(id);
  const sources = rhythmSourceModes[select?.value] || [];
  document.querySelectorAll(`[data-rhythm-mode="${id}"] [data-rhythm-source]`).forEach(
    box => { box.checked = sources.includes(box.dataset.rhythmSource); });
}
function bindRhythmSourceChecks() {
  document.querySelectorAll("[data-rhythm-mode]").forEach(row => {
    const id = row.dataset.rhythmMode;
    const select = document.getElementById(id);
    if (!select) return;
    select.addEventListener("change", () => syncRhythmSourceChecks(id));
    row.addEventListener("change", () => {
      const sources = [...row.querySelectorAll("[data-rhythm-source]:checked")].map(b => b.dataset.rhythmSource);
      select.value = Object.keys(rhythmSourceModes).find(
        mode => rhythmSourceModes[mode].length === sources.length &&
                sources.every(s => rhythmSourceModes[mode].includes(s))) || "auto";
      select.dispatchEvent(new Event("change", {bubbles:true}));
    });
    syncRhythmSourceChecks(id);
  });
}

const ACTIVE_WORKSPACE_KEY = "taikolab-active-workspace-v1";
function updateBuilderBackLink(songId, draftId = null) {
  const btn = document.getElementById("btnBackToBuilder");
  if (btn) btn.href = songId ? `/wizard?song=${encodeURIComponent(songId)}${draftId ? "&draft=" + encodeURIComponent(draftId) : ""}` : "/wizard?new=1";
  try {
    if (songId) localStorage.setItem(ACTIVE_WORKSPACE_KEY, songId);
    else localStorage.removeItem(ACTIVE_WORKSPACE_KEY);
  } catch (_) {}
  if (songId) {
    const url = new URL(window.location.href);
    url.searchParams.delete("empty");
    url.searchParams.delete("import_id");
    url.searchParams.set("song", draftId ? `project:${draftId}` : songId);
    history.replaceState(null, "", url);
  }
}
// Forward uncaught UI/JS errors to the command window for instant debugging
window.addEventListener("error", (ev) => {
  const msg = `${ev.message || "JS Error"} (${ev.filename || "app.js"}:${ev.lineno || 0}:${ev.colno || 0})`;
  console.error("[TaikoLab UI]", msg, ev.error);
  fetch("/api/client-log", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ level: "error", message: msg, stack: ev.error?.stack || "" }),
  }).catch(() => {});
});
window.addEventListener("unhandledrejection", (ev) => {
  const msg = `Unhandled Promise Rejection: ${ev.reason?.message || ev.reason || "unknown"}`;
  console.error("[TaikoLab UI]", msg);
  fetch("/api/client-log", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ level: "error", message: msg, stack: ev.reason?.stack || "" }),
  }).catch(() => {});
});

// TaikoLab Director's Console Frontend (Space Lock, Fluid Grid/Barlines, Multi-Select, Scrollbars)

const NOTE_COLORS = {
  1: "#f14a3b", // Don
  2: "#2ca8e8", // Kat
  3: "#f14a3b", // Big Don
  4: "#2ca8e8", // Big Kat
  5: "#f5b935", // Drumroll
  6: "#f5b935", // Big Drumroll
};

const REGION_PALETTE = [
  "rgba(44, 168, 232, 0.16)",
  "rgba(241, 74, 59, 0.15)",
  "rgba(61, 220, 132, 0.15)",
  "rgba(245, 185, 53, 0.15)",
];

const ROLL_EDGE_HIT_PX = 9;
const BARLINE_HIT_PX = 10;
const MAX_EDIT_HISTORY = 100;
const DEFAULT_HIGHWAY_SPEED = 101.343;
const DEFAULT_LANE_ZOOM = 340;

let state = {
  songId: null,
  importId: null,
  data: null,
  selectedSectionIdx: 0,
  loopSection: false,
  lastPlayTime: 0,
  lastAudioSchedTime: null,
  hitClickOffsetMs: 0,
  viewTime: 0,
  scrubbingLane: false,
  tapArmed: false,
  sessionTaps: [],
  punchStartBaseline: null,
  referenceHits: [],
  hitScreenItems: [],
  slotScreenItems: [],
  rollScreenItems: [],
  measureScreenItems: [],
  barlineScreenItems: [],
  laneTimeMap: null,
  selectedKeys: new Set(),
  selectedRollKeys: new Set(),
  clipboard: null,
  sourceTjaPath: null,
  activeProjectName: "",
  activeProjectId: null,
  markInSec: null,
  markOutSec: null,
  gridAnchorIdx: null,
  gridPreviewTimes: null,
  gridStatusText: "",
  activeTool: "select",
  hoverX: null,
  hoverY: null,
  drag: null,
  editUndo: [],
  editRedo: [],
  maxEditHistory: 50,
  _pendingSliderSnapshot: null,
  lastRegionKey: "",
  previewHighwaySpeed: null,
  editSeq: 0,
  rebuildInFlight: false,
  pendingRebuild: null,
};

const EDITOR_SESSION_KEY_PREFIX = "taikolab-editor-session:";
let editorSessionSaveTimer = null;

function editorSessionStorageKey() {
  const identity = state.importId
    ? `tja:${(state.sourceTjaPath || state.activeProjectName || state.songId).toLowerCase()}`
    : `song:${state.songId}`;
  return `${EDITOR_SESSION_KEY_PREFIX}${encodeURIComponent(identity)}`;
}

function saveEditorSliderSession() {
  if (!state.data || !state.songId) return;
  const sliders = Object.fromEntries(
    ["laneZoom","waveZoom"].map(id => document.getElementById(id)).filter(Boolean).map((control) => [
      control.id,
      control.value,
    ]),
  );
  const session = {
    difficulty: document.getElementById("diffSelect").value,
    section_index: state.selectedSectionIdx,
    sliders,
  };
  try {
    localStorage.setItem(editorSessionStorageKey(), JSON.stringify(session));
  } catch (error) {
    console.error("Could not save editor slider positions:", error);
  }
}

function scheduleEditorSliderSessionSave(immediate = false) {
  clearTimeout(editorSessionSaveTimer);
  if (immediate) {
    saveEditorSliderSession();
  } else {
    editorSessionSaveTimer = setTimeout(saveEditorSliderSession, 250);
  }
}

async function restoreEditorSliderSession() {
  let session;
  try {
    session = JSON.parse(localStorage.getItem(editorSessionStorageKey()) || "null");
  } catch (error) {
    console.error("Could not read editor slider positions:", error);
    return;
  }
  if (!session || typeof session !== "object") return;
  if (
    Number.isInteger(session.section_index) &&
    session.section_index >= 0 &&
    session.section_index < (state.data.overrides.sections || []).length
  ) {
    state.selectedSectionIdx = session.section_index;
  }
  renderSectionList();
  populateInspector();
  renderDiagnostics();
  populateChartControls();

  for (const [id, value] of Object.entries(session.sliders || {})) {
    if (!["laneZoom","waveZoom"].includes(id)) continue;
    const control = document.getElementById(id);
    const numericValue = Number(value);
    if (
      !control ||
      control.type !== "range" ||
      !Number.isFinite(numericValue) ||
      numericValue < Number(control.min) ||
      numericValue > Number(control.max)
    ) {
      continue;
    }
    control.value = String(numericValue);
    control.dispatchEvent(new Event("input", { bubbles: true }));
    if (id === "waveZoom" && wavesurfer) {
      const activeWaveSurfer = wavesurfer;
      const restoreWaveZoom = () => {
        if (wavesurfer === activeWaveSurfer) activeWaveSurfer.zoom(numericValue);
      };
      if (activeWaveSurfer.getDuration() > 0) {
        restoreWaveZoom();
      } else {
        activeWaveSurfer.once("ready", restoreWaveZoom);
      }
    }
  }
}

let wavesurfer = null;
let regionsPlugin = null;
let waveformRegionsReady = false;
let chartBuilderDraft = null;
let audioCtx = null;
let hitMasterGain = null;
let referenceMasterGain = null;
let metronomeMasterGain = null;

// --- Math Helpers ---
function gcd(a, b) {
  a = Math.abs(Math.round(a));
  b = Math.abs(Math.round(b));
  while (b !== 0) {
    const t = a % b;
    a = b;
    b = t;
  }
  return Math.max(1, a);
}

function lcm(a, b) {
  return Math.round((a * b) / gcd(a, b));
}

function isTextInputElement(el) {
  if (!(el instanceof HTMLElement)) return false;
  if (el.isContentEditable) return true;
  if (el.tagName === "TEXTAREA") return true;
  if (el.tagName === "INPUT") {
    const type = (el.getAttribute("type") || "text").toLowerCase();
    return !["range", "checkbox", "radio", "button", "submit", "reset"].includes(type);
  }
  return false;
}

// Global Customizer transport hotkey. Capture before all editor/sidebar
// hotkeys. Actual text editing and modal dialogs retain their keyboard behavior.
let globalTransportSpace = false;
function editorShortcutBlocked(e){
  return e.isComposing || Boolean(document.querySelector("dialog[open],.modal-backdrop:not(.hidden),.lab-overlay")) ||
    Boolean(e.target?.closest?.("select,[role=menu],.menu-dropdown,.lane-action-popup"));
}
function transportSpaceEvent(e) {
  if (e.code !== "Space" && e.key !== " ") return false;
  if (document.getElementById("recoveryDialog")?.open || e.target?.closest?.(".lab-overlay") ||
      !document.getElementById("sectionMatrixModal")?.classList.contains("hidden") ||
      !document.getElementById("saveAsModal")?.classList.contains("hidden") ||
      !document.getElementById("exportDraftModal")?.classList.contains("hidden")) return false;
  if(editorShortcutBlocked(e))return false;
  const typing = isTextInputElement(e.target);
  return !typing && !e.isComposing;
}
window.addEventListener("keydown", e => {
  if (!transportSpaceEvent(e)) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  globalTransportSpace = true;
  if (e.repeat) return;
  if (state.data && wavesurfer && !document.getElementById("btnPlay")?.disabled) {
    ensureAudioCtx();
    wavesurfer.playPause();
  }
}, true);
window.addEventListener("keyup", e => {
  if (e.code !== "Space" && e.key !== " ") return;
  if (!globalTransportSpace && !transportSpaceEvent(e)) return;
  globalTransportSpace = false;
  e.preventDefault();
  e.stopImmediatePropagation();
}, true);
window.addEventListener("blur", () => { globalTransportSpace = false; });

// --- WebAudio Synth Hitsounds with Boostable Gain & Limiter ---
function ensureAudioCtx() {
  try {
  if (!audioCtx || audioCtx.state === "closed") {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    audioCtx = new Ctx();
    const comp = audioCtx.createDynamicsCompressor();
    comp.threshold.value = -6;
    comp.ratio.value = 8;
    hitMasterGain = audioCtx.createGain();
    hitMasterGain.gain.value = parseFloat(document.getElementById("hitVol").value || "2.00");
    const hitLimiter = audioCtx.createDynamicsCompressor();
    hitLimiter.threshold.value = -0.5;
    hitLimiter.ratio.value = 20;
    hitMasterGain.connect(hitLimiter).connect(audioCtx.destination);
    referenceMasterGain = audioCtx.createGain();
    referenceMasterGain.gain.value = parseFloat(document.getElementById("referenceVol").value || "0.8");
    referenceMasterGain.connect(comp).connect(audioCtx.destination);
    metronomeMasterGain = audioCtx.createGain();
    metronomeMasterGain.gain.value = Number(document.getElementById("metronomeVol").value || "0.45");
    const metroLimiter = audioCtx.createDynamicsCompressor();
    metroLimiter.threshold.value = -6;
    metroLimiter.knee.value = 0;
    metroLimiter.ratio.value = 20;
    metroLimiter.attack.value = 0.001;
    metroLimiter.release.value = 0.04;
    metronomeMasterGain.connect(metroLimiter).connect(audioCtx.destination);
  }
  if (audioCtx.state === "suspended") {
    void audioCtx.resume().catch(error => console.warn("Audio resume failed:", error));
  }
  return true;
  } catch (error) {
    console.warn("Could not initialize synthesizer audio:", error);
    const failed = audioCtx;
    audioCtx = hitMasterGain = referenceMasterGain = metronomeMasterGain = null;
    if (failed && failed.state !== "closed") void failed.close().catch(() => {});
    return false;
  }
}

function playTaikoSound(noteCode, delaySec = 0) {
  if (!document.getElementById("chkHitsounds").checked) return;
  if (!ensureAudioCtx()) return;
  const now = audioCtx.currentTime + Math.max(0, delaySec);

  if (noteCode === 1 || noteCode === 3) {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(noteCode === 3 ? 130 : 150, now);
    osc.frequency.exponentialRampToValueAtTime(52, now + 0.065);
    gain.gain.setValueAtTime(noteCode === 3 ? 0.95 : 0.80, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.085);
    osc.connect(gain).connect(hitMasterGain);
    osc.start(now);
    osc.stop(now + 0.09);
  } else if (noteCode === 2 || noteCode === 4) {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(noteCode === 4 ? 1150 : 1380, now);
    osc.frequency.exponentialRampToValueAtTime(480, now + 0.035);
    gain.gain.setValueAtTime(noteCode === 4 ? 0.85 : 0.70, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.048);
    osc.connect(gain).connect(hitMasterGain);
    osc.start(now);
    osc.stop(now + 0.055);
  }
}

function playTapTickSound() {
  if (!ensureAudioCtx()) return;
  const now = audioCtx.currentTime;
  const osc = audioCtx.createOscillator();
  const gain = audioCtx.createGain();
  osc.type = "square";
  osc.frequency.setValueAtTime(880, now);
  osc.frequency.exponentialRampToValueAtTime(440, now + 0.025);
  gain.gain.setValueAtTime(0.28, now);
  gain.gain.exponentialRampToValueAtTime(0.001, now + 0.035);
  osc.connect(gain).connect(hitMasterGain);
  osc.start(now);
  osc.stop(now + 0.04);
}

function playGridMetronomeTick(tick, delaySec) {
  if (!ensureAudioCtx()) return;
  const now = audioCtx.currentTime + Math.max(0, delaySec);
  const osc = audioCtx.createOscillator();
  const gain = audioCtx.createGain();
  osc.type = "triangle";
  osc.frequency.setValueAtTime(tick.accent ? 1180 : 820, now);
  gain.gain.setValueAtTime(0.001, now);
  gain.gain.linearRampToValueAtTime(tick.accent ? 0.50 : 0.34, now + 0.002);
  gain.gain.exponentialRampToValueAtTime(0.001, now + 0.035);
  osc.connect(gain).connect(metronomeMasterGain);
  osc.onended = () => { osc.disconnect(); gain.disconnect(); };
  osc.start(now);
  osc.stop(now + 0.04);
  return () => { try { osc.stop(audioCtx.currentTime); } catch (_) {} };
}
const chartMetronome = TaikoChartMetronome.createScheduler(playGridMetronomeTick);
let metronomeGridCache = null;
function resetChartMetronome() {
  chartMetronome.reset();
}
function updateChartMetronome(course, startAt, endAt, offsetDelta) {
  const mode = document.getElementById("metronomeMode").value;
  if (!course || mode === "off" || !wavesurfer?.isPlaying()) {
    resetChartMetronome();
    return;
  }
  const old = metronomeGridCache;
  if (!old || old.course !== course || old.measures !== course.measures ||
      old.data !== state.data || old.editSeq !== state.editSeq || old.mode !== mode ||
      old.offsetDelta !== offsetDelta || old.previewTimes !== state.gridPreviewTimes) {
    metronomeGridCache = {
      course, measures:course.measures, data:state.data, editSeq:state.editSeq,
      mode, offsetDelta, previewTimes:state.gridPreviewTimes,
      ticks: TaikoChartMetronome.buildTicks(course.measures, mode, startAt, endAt),
    };
  }
  const sec = state.loopSection ? state.data?.overrides?.sections?.[state.selectedSectionIdx] : null;
  const end = sec ? Math.min(sec.end_sec, getSectionTrimLimitSec()) : Infinity;
  chartMetronome.update({
    ticks:metronomeGridCache.ticks, time:getCurrentTimeSec(), playing:true,
    speed:Number(document.getElementById("speedSelect").value) || 1,
    end, now:performance.now(),
  });
}

function playReferenceSound(drumClass) {
  if (!document.getElementById("chkReferenceClicks").checked) return;
  if (!ensureAudioCtx()) return;
  const now = audioCtx.currentTime;
  const isKick = drumClass === "kick";
  const osc = audioCtx.createOscillator();
  const gain = audioCtx.createGain();
  osc.type = isKick ? "sine" : "square";
  osc.frequency.setValueAtTime(isKick ? 220 : 1040, now);
  osc.frequency.exponentialRampToValueAtTime(isKick ? 75 : 520, now + 0.045);
  gain.gain.setValueAtTime(isKick ? 0.7 : 0.35, now);
  gain.gain.exponentialRampToValueAtTime(0.001, now + 0.055);
  osc.connect(gain).connect(referenceMasterGain);
  osc.start(now);
  osc.stop(now + 0.06);
}

function editorDiagnostic(category,message,context=state.songId||state.activeProjectName){
  window.TaikoDiagnostics?.log(category,message,context);
}
function showToast(msg) {
  const d=window.TaikoDiagnostics;
  if(d)editorDiagnostic(d.classify(String(msg),/^(Undid|Redid):/.test(String(msg))?"history":"editor"),msg);
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 2800);
}

function fmtTime(sec) {
  const safe = Math.max(0, sec || 0);
  const m = Math.floor(safe / 60);
  const s = (safe % 60).toFixed(2).padStart(5, "0");
  return `${m}:${s}`;
}

function getActiveCourse() {
  if (!state.data || !state.data.chart) return null;
  const diff = document.getElementById("diffSelect").value;
  return (
    state.data.chart.courses.find((c) => c.difficulty === diff) ||
    state.data.chart.courses[0] ||
    null
  );
}

function hasWaveAudio() {
  return Boolean(wavesurfer && wavesurfer.getDuration() > 0);
}

function getChartDuration() {
  if (hasWaveAudio()) return wavesurfer.getDuration();
  const course = getActiveCourse();
  if (course && course.measures.length > 0) {
    return course.measures[course.measures.length - 1].end_sec;
  }
  return state.data?.analysis_summary?.duration_sec || 0;
}

function getCurrentTimeSec() {
  if (hasWaveAudio()) return wavesurfer.getCurrentTime();
  return state.viewTime;
}
// Experimental visual-only interpolation. Audio timing remains authoritative.
const HIGHWAY_VISUAL_CLOCK = {
  enabled: true,
  visualTime: null,
  lastNow: null,
  anchorAudioTime: null,
  lastRawAudioTime: null,
  rawSampleCount: 0,
  unchangedReads: 0,
  lastCorrectionMs: 0,
  lastErrorMs: 0,
};

function getHighwayDisplayTime(audioTime, rafTimestamp) {
  const clock = HIGHWAY_VISUAL_CLOCK;
  const now = Number.isFinite(rafTimestamp) ? rafTimestamp : performance.now();
  const playing = Boolean(wavesurfer && wavesurfer.isPlaying());

  // Measure the raw audio clock, including repeated values.
  if (playing && Number.isFinite(audioTime)) {
    if (clock.lastRawAudioTime !== null) {
      clock.rawSampleCount += 1;
      if (Math.abs(audioTime - clock.lastRawAudioTime) < 0.0001) {
        clock.unchangedReads += 1;
      }
    }
    clock.lastRawAudioTime = audioTime;
  } else {
    clock.lastRawAudioTime = null;
  }

  // Only interpolate while audio is playing.
  if (!clock.enabled || !playing || !Number.isFinite(audioTime)) {
    clock.visualTime = audioTime;
    clock.lastNow = now;
    clock.anchorAudioTime = audioTime;
    clock.lastCorrectionMs = 0;
    clock.lastErrorMs = 0;
    return audioTime;
  }

  // Seed the visual clock.
  if (
    !Number.isFinite(clock.visualTime) ||
    !Number.isFinite(clock.lastNow) ||
    !Number.isFinite(clock.anchorAudioTime)
  ) {
    clock.visualTime = audioTime;
    clock.lastNow = now;
    clock.anchorAudioTime = audioTime;
    return audioTime;
  }

  const dt = now - clock.lastNow;
  const playbackRate =
    Number(document.getElementById("speedSelect")?.value) || 1;
  const expectedDelta = dt * playbackRate / 1000;
  const rawDelta = audioTime - clock.anchorAudioTime;
  const predictedTime = clock.visualTime + expectedDelta;
  const error = audioTime - predictedTime;

  // Reset after seeks, loops, large stalls, or unexpected clock jumps.
  if (
    dt <= 0 ||
    dt > 100 ||
    rawDelta < -0.02 ||
    rawDelta > expectedDelta + 0.08 ||
    Math.abs(error) > 0.06
  ) {
    clock.visualTime = audioTime;
    clock.lastCorrectionMs = 0;
    clock.lastErrorMs = 0;
  } else {
    // Small phase corrections prevent the visual clock drifting away from audio.
    const correction = Math.max(
      -0.0015,
      Math.min(0.0015, error * 0.12)
    );

    clock.visualTime = Math.max(
      clock.visualTime,
      predictedTime + correction
    );
    clock.lastCorrectionMs = correction * 1000;
    clock.lastErrorMs = error * 1000;
  }

  clock.lastNow = now;
  clock.anchorAudioTime = audioTime;

  return clock.visualTime;
}

// F9: reset the always-on highway-only smoothing clock.
function toggleHighwayVisualSmoothing() {
  const clock = HIGHWAY_VISUAL_CLOCK;
  clock.enabled = true;

  clock.visualTime = null;
  clock.lastNow = null;
  clock.anchorAudioTime = null;
  clock.lastRawAudioTime = null;
  clock.rawSampleCount = 0;
  clock.unchangedReads = 0;
  clock.lastCorrectionMs = 0;
  clock.lastErrorMs = 0;

  showToast(
    "Highway visual smoothing " +
    (clock.enabled ? "ON" : "OFF") +
    " — visual clock reset"
  );
}

window.addEventListener("keydown", (event) => {
  if (editorShortcutBlocked(event) || (event.code !== "F9" && event.key !== "F9") || event.repeat) return;

  event.preventDefault();
  event.stopImmediatePropagation();
  toggleHighwayVisualSmoothing();
}, true);

let pendingLaneWheel = null;
let laneWheelFrame = 0;
function cancelLaneWheel() {
  if (laneWheelFrame) cancelAnimationFrame(laneWheelFrame);
  laneWheelFrame = 0;
  pendingLaneWheel = null;
}
function seekToSec(t) {
  cancelLaneWheel();
  resetChartMetronome();
  const dur = getChartDuration();
  const clamped = Math.max(0, Math.min(dur || 0, t));
  state.viewTime = clamped;
  if (hasWaveAudio()) {
    wavesurfer.setTime(clamped);
  }
  const scroll = document.getElementById("laneScroll");
  if (scroll && !state.scrubbingLane) {
    scroll.max = String(dur || 1);
    scroll.value = String(clamped);
  }
  if(document.getElementById("motifDestinationMode")?.value==="playhead")refreshMotifPreview();
}

function courseHighwayTarget(ov,diff=document.getElementById("diffSelect").value){
  return ov?.target_highway_speed_by_course?.[diff]??ov?.target_highway_speed??DEFAULT_HIGHWAY_SPEED;
}
function setCourseHighwayTarget(ov,diff,speed){
  ov.target_highway_speed_by_course||={};
  ov.target_highway_speed_by_course[diff]=speed;
}
function currentGlobalHighwaySpeed() {
  const speed = Number(
    state.previewHighwaySpeed
      ?? (getVisibleChartBuilderPreview() ? courseHighwayTarget(chartBuilderDraft.overrides) : null)
      ?? courseHighwayTarget(state.data?.overrides)
      ?? DEFAULT_HIGHWAY_SPEED
  );
  return Number.isFinite(speed) && speed > 0 ? speed : DEFAULT_HIGHWAY_SPEED;
}

function effectiveHighwaySpeedForMeasure(measure, targetSpeed, imported) {
  const sectionMultiplier = Number.isFinite(Number(measure.scroll)) ? Number(measure.scroll) : 1;
  const bpm = Number(measure.bpm) || 0;
  if (imported) return bpm * sectionMultiplier;
  if (bpm <= 0) return targetSpeed * sectionMultiplier;
  const tjaScroll = Math.round(
    Math.max(0.05, Math.min(10, (targetSpeed * sectionMultiplier) / bpm)) * 1000
  ) / 1000;
  return bpm * tjaScroll;
}

function createLaneTimeMap(course, getStart, getEnd, targetSpeed, imported) {
  const segments = [];
  let previous = null;

  for (let idx = 0; idx < course.measures.length; idx++) {
    const measure = course.measures[idx];
    const start = getStart(measure, idx);
    const end = getEnd(measure, idx);
    const speed = effectiveHighwaySpeedForMeasure(measure, targetSpeed, imported);
    const distanceStart = previous
      ? previous.distanceEnd + (start - previous.end) * previous.speed
      : 0;
    const segment = {
      mIdx: measure.measure_idx,
      start,
      end,
      speed,
      distanceStart,
      distanceEnd: distanceStart + (end - start) * speed,
    };
    segments.push(segment);
    previous = segment;
  }

  return { segments };
}

function laneSegmentIndexAtTime(time, laneTimeMap) {
  const segments = laneTimeMap?.segments;
  if (!segments?.length) return -1;
  let low = 0;
  let high = segments.length;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    if (segments[mid].start <= time) low = mid + 1;
    else high = mid;
  }
  return Math.max(0, low - 1);
}

function laneDistanceAtTime(time, laneTimeMap) {
  const segments = laneTimeMap?.segments;
  if (!segments?.length) return time * DEFAULT_HIGHWAY_SPEED;
  const first = segments[0];
  if (time < first.start) {
    return first.distanceStart + (time - first.start) * first.speed;
  }
  const segment = segments[laneSegmentIndexAtTime(time, laneTimeMap)];
  return segment.distanceStart + (time - segment.start) * segment.speed;
}

function laneScreenXForTime(time, laneTimeMap = state.laneTimeMap) {
  if (!laneTimeMap) return 110 + (time - getCurrentTimeSec()) * DEFAULT_LANE_ZOOM;
  const referenceDistance = laneTimeMap.originDistance
    ?? laneDistanceAtTime(laneTimeMap.currentTime, laneTimeMap);
  const distance = laneDistanceAtTime(time, laneTimeMap);
  return laneTimeMap.hitX
    + ((distance - referenceDistance) * laneTimeMap.zoom / DEFAULT_HIGHWAY_SPEED);
}

function laneSpeedAtTime(time, laneTimeMap = state.laneTimeMap) {
  const idx = laneSegmentIndexAtTime(time, laneTimeMap);
  return idx < 0 ? DEFAULT_HIGHWAY_SPEED : laneTimeMap.segments[idx].speed;
}

function laneScreenSpansBetween(start, end, laneTimeMap = state.laneTimeMap) {
  const low = Math.min(start, end);
  const high = Math.max(start, end);
  const boundaries = [low, high];
  const segments = laneTimeMap?.segments || [];
  const firstIdx = Math.max(0, laneSegmentIndexAtTime(low, laneTimeMap));
  for (let idx = firstIdx; idx < segments.length && segments[idx].start < high; idx++) {
    const segment = segments[idx];
    if (segment.start > low && segment.start < high) boundaries.push(segment.start);
    if (segment.end > low && segment.end < high) boundaries.push(segment.end);
  }
  boundaries.sort((a, b) => a - b);
  const uniqueBoundaries = boundaries.filter(
    (time, idx) => idx === 0 || time - boundaries[idx - 1] > 1e-8
  );
  const spans = [];
  for (let idx = 0; idx < uniqueBoundaries.length - 1; idx++) {
    const x1 = laneScreenXForTime(uniqueBoundaries[idx], laneTimeMap);
    const x2 = laneScreenXForTime(uniqueBoundaries[idx + 1], laneTimeMap);
    spans.push({ x1, x2, left: Math.min(x1, x2), right: Math.max(x1, x2) });
  }
  return spans;
}

function laneMeasureAtX(x, referenceTime = getCurrentTimeSec()) {
  const measures = state.measureScreenItems;
  if (!measures.length) return null;
  let best = null;
  for (const measure of measures) {
    const left = Math.min(measure.x1, measure.x2);
    const right = Math.max(measure.x1, measure.x2);
    const distance = x < left ? left - x : x > right ? x - right : 0;
    const timeDistance = Math.abs((measure.start + measure.end) / 2 - referenceTime);
    if (!best || distance < best.distance || (distance === best.distance && timeDistance < best.timeDistance)) {
      const span = measure.x2 - measure.x1;
      const position = Math.max(0, Math.min(1, span === 0 ? 0 : (x - measure.x1) / span));
      best = { measure, distance, timeDistance, position };
    }
  }
  return best;
}

function laneTimeAtX(
  x,
  referenceTime = getCurrentTimeSec(),
  finalMeasureScreen = null,
  firstMeasureScreen = null
) {
  const result = laneMeasureAtX(x, referenceTime);
  if (!result) return null;
  if (firstMeasureScreen) {
    const screenSpan = firstMeasureScreen.x2 - firstMeasureScreen.x1;
    if (screenSpan) {
      const progress = (x - firstMeasureScreen.x1) / screenSpan;
      if (progress < 0) {
        return firstMeasureScreen.start
          + progress * (firstMeasureScreen.end - firstMeasureScreen.start);
      }
    }
  }
  if (finalMeasureScreen) {
    const screenSpan = finalMeasureScreen.x2 - finalMeasureScreen.x1;
    if (screenSpan) {
      const progress = (x - finalMeasureScreen.x1) / screenSpan;
      if (progress >= 0) {
        return finalMeasureScreen.start
          + progress * (finalMeasureScreen.end - finalMeasureScreen.start);
      }
    }
  }
  return result.measure.start + result.position * (result.measure.end - result.measure.start);
}

function syncLastSectionEndWithChartEnd(originalEnd, endSec) {
  const sections = state.data?.overrides?.sections || [];
  const lastSection = sections.reduce(
    (latest, section) => !latest || section.end_sec > latest.end_sec ? section : latest,
    null
  );
  if (!lastSection || endSec <= lastSection.start_sec + 0.05) return;
  const sectionMatchedOldEnd = Math.abs(lastSection.end_sec - originalEnd) <= 0.05;
  const sectionStopsBeforeNewEnd = lastSection.end_sec < endSec - 0.001;
  if (!sectionMatchedOldEnd && !sectionStopsBeforeNewEnd) return;
  lastSection.end_sec = Number(endSec.toFixed(4));
}

function getImportedOffsetDeltaSec() {
  const requestedDelta = (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
  const times = state.data?.overrides?.barline_times;
  const sourceOffset = times?.length ? times[0] : Number(state.data?.analysis_summary?.source_offset_sec);
  if (!Number.isFinite(sourceOffset)) return requestedDelta;
  return Math.max(0.0, sourceOffset + requestedDelta) - Math.max(0.0, sourceOffset);
}

function getBaseBarlinesForCourse(course) {
  if (!course || !course.measures.length) return [];
  const offsetDelta = state.importId
    ? getImportedOffsetDeltaSec()
    : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
  if (
    state.importId &&
    state.data?.overrides?.barline_times?.length === course.measures.length + 1
  ) {
    return [...state.data.overrides.barline_times];
  }
  if (
    !state.importId &&
    state.data?.overrides?.barline_times?.length === course.measures.length + 1
  ) {
    return [...state.data.overrides.barline_times];
  }
  const times = course.measures.map((m) =>
    state.importId ? Math.max(0, m.start_sec - offsetDelta) : m.start_sec
  );
  const last = course.measures[course.measures.length - 1];
  times.push(state.importId ? Math.max(0, last.end_sec - offsetDelta) : last.end_sec);
  return times;
}

function getSharedTailTrimCutoffs() {
  const courses = state.data?.chart?.courses?.filter((course) => course.measures?.length) || [];
  if (!courses.length) return [];
  const referenceTimes = getBaseBarlinesForCourse(courses[0]);
  const cutoffs = referenceTimes.slice(1, -1).filter((timeSec) =>
    courses.every((course) => {
      const times = getBaseBarlinesForCourse(course);
      return times.some(
        (candidate, idx) =>
          idx > 0 && idx < course.measures.length && Math.abs(candidate - timeSec) <= 0.025
      );
    })
  );
  // An existing trim can change its fade without dropping one more measure.
  const current = Number(state.data?.overrides?.trim_end_sec);
  if (current > 0 && courses.every((course) =>
    Math.abs(getBaseBarlinesForCourse(course).at(-1) - current) <= 0.025
  ) && !cutoffs.some((t) => t.toFixed(3) === current.toFixed(3))) {
    cutoffs.push(current);
  }
  return cutoffs;
}

function getTailTrimInfo(cutoffSec) {
  const courses = state.data?.chart?.courses || [];
  let barIdx = -1;
  const removedByCourse = courses.map((course) => {
    const times = getBaseBarlinesForCourse(course);
    const boundaryIdx = times.findIndex(
      (timeSec, idx) => idx > 0 && Math.abs(timeSec - cutoffSec) <= 0.025
    );
    if (barIdx < 0 && boundaryIdx > 0) {
      barIdx = boundaryIdx;
    }
    return {
      difficulty: course.difficulty,
      removed: boundaryIdx < 0 ? 0 : Math.max(0, course.measures.length - boundaryIdx),
    };
  });
  return {
    barIdx,
    lastKeptBar: barIdx > 0 ? barIdx - 1 : -1,
    removedMeasures: removedByCourse.reduce((sum, course) => sum + course.removed, 0),
    courseCount: removedByCourse.filter((course) => course.removed > 0).length,
  };
}

function getSectionTrimLimitSec() {
  const storedCutoff = Number(state.data?.overrides?.trim_end_sec);
  if (Number.isFinite(storedCutoff) && storedCutoff > 0) return storedCutoff;
  const ends = (state.data?.chart?.courses || [])
    .flatMap((course) => course.measures || [])
    .map((measure) => measure.end_sec);
  if (!ends.length) return Number.POSITIVE_INFINITY;
  const importedOffset = state.importId ? getImportedOffsetDeltaSec() : 0;
  return Math.max(...ends) - importedOffset;
}

let tailChoiceData = null, tailChoiceManual = false;
function suggestedTailCutoff(cutoffs) {
  if (!cutoffs.length) return "";
  const course = getActiveCourse();
  const pinned = Number.isInteger(state.gridAnchorIdx) ? getBaseBarlinesForCourse(course)[state.gridAnchorIdx] : null;
  if (Number.isFinite(pinned)) {
    const match = cutoffs.find(t=>Math.abs(t-pinned)<=.025);
    if (match !== undefined) return match.toFixed(3);
  }
  const baseTime = getCurrentTimeSec()-sectionDisplayOffset();
  return cutoffs.reduce((best,t)=>Math.abs(t-baseTime)<Math.abs(best-baseTime)?t:best).toFixed(3);
}
function chooseHighwayTailCutoff() {
  const select = document.getElementById("trimCutoffSelect");
  select.value = suggestedTailCutoff(getSharedTailTrimCutoffs());
  document.getElementById("btnApplyTailTrim").disabled = !select.value;
}
function refreshTailTrimControls() {
  const select = document.getElementById("trimCutoffSelect");
  if (!select) return;
  const currentCutoff = Number(state.data?.overrides?.trim_end_sec);
  const hasCurrentCutoff = Number.isFinite(currentCutoff) && currentCutoff > 0;
  if (tailChoiceData !== state.data) {
    tailChoiceData = state.data;
    tailChoiceManual = false;
  }
  const previousValue = select.value;
  const cutoffs = getSharedTailTrimCutoffs();
  select.innerHTML = '<option value="">Choose a barline</option>';

  for (const cutoffSec of cutoffs) {
    const info = getTailTrimInfo(cutoffSec);
    const option = document.createElement("option");
    option.value = cutoffSec.toFixed(3);
    const barLabel = info.barIdx > 0
      ? `After Bar #${info.lastKeptBar} (at #${info.barIdx})`
      : `After ${fmtTime(cutoffSec)}`;
    option.textContent = info.removedMeasures === 0 ? `Current end at ${fmtTime(cutoffSec)}` : `${barLabel} \u00b7 remove ${info.removedMeasures} measures`;
    select.appendChild(option);
  }

  const currentOptionValue = hasCurrentCutoff ? currentCutoff.toFixed(3) : "";
  if (hasCurrentCutoff && !cutoffs.some((timeSec) => Math.abs(timeSec - currentCutoff) <= 0.025)) {
    const option = document.createElement("option");
    option.value = currentOptionValue;
    option.textContent = `Current trim ${fmtTime(currentCutoff)} (not a shared barline)`;
    option.disabled = true;
    select.appendChild(option);
  }
  if (tailChoiceManual && cutoffs.some(t=>t.toFixed(3)===previousValue)) {
    select.value = previousValue;
  } else if (hasCurrentCutoff) {
    select.value = currentOptionValue;
  } else {
    select.value = suggestedTailCutoff(cutoffs);
  }

  const fadeCheck = document.getElementById("chkTrimFade");
  const fadeDuration = document.getElementById("trimFadeDurationSec");
  const fadeWrap = document.getElementById("trimFadeDurationWrap");
  if (fadeCheck && fadeDuration) {
    fadeCheck.checked = state.data?.overrides?.audio_fade_duration_sec != null;
    if (fadeCheck.checked) {
      fadeDuration.value = String(state.data.overrides.audio_fade_duration_sec);
    }
    fadeWrap?.classList.toggle("hidden", !fadeCheck.checked);
    document.getElementById("outroWrap").classList.toggle("hidden", fadeCheck.checked);
    document.getElementById("outroBars").value = String(state.data?.overrides?.outro_bars ?? 0);
  }

  const applyButton = document.getElementById("btnApplyTailTrim");
  const clearButton = document.getElementById("btnClearTailTrim");
  const summary = document.getElementById("tailTrimSummary");
  const selectedIsValid = cutoffs.some(
    (timeSec) => timeSec.toFixed(3) === select.value
  );
  if (applyButton) applyButton.disabled = !selectedIsValid;
  clearButton?.classList.toggle("hidden", !hasCurrentCutoff);

  if (summary) {
    if (hasCurrentCutoff) {
      const courseCount = state.data?.chart?.courses?.length || 0;
      const curInfo = getTailTrimInfo(currentCutoff);
      const curLabel = curInfo.barIdx > 0
        ? `Bar #${curInfo.lastKeptBar} (at #${curInfo.barIdx})`
        : fmtTime(currentCutoff);
      summary.textContent =
        `Currently trimmed after ${curLabel} across ${courseCount} difficulties. ` +
        (fadeCheck?.checked ? (state.importId ? "Audio fades to silence at the chart end." : "Audio fades after the playable cutoff; no extra chart bars.") : `Full audio. Extra empty bars in TJA: ${state.data.overrides.outro_bars || 0}.`);
    } else {
      summary.textContent =
        "Trim all difficulties together. Leave fade off to keep the full recording.";
    }
  }
}

function measureDurationBounds(measure) {
  const minDur = Math.max(0.15, (240.0 * measure.numerator) / (measure.denominator * 370.0));
  const maxDur = Math.min(8.0, (240.0 * measure.numerator) / (measure.denominator * 32.0));
  return { minDur, maxDur };
}

function computeBarlineDragResult(origTimes, course, barIdx, rawTargetTime, anchorIdx, shiftFollowing) {
  const times = [...origTimes];
  const measures = course.measures;
  if (times.length !== measures.length + 1) return { times, status: "" };

  const formatBpm = (idx) => {
    const m = measures[idx];
    const dur = Math.max(0.05, times[idx + 1] - times[idx]);
    return ((240.0 * m.numerator) / (m.denominator * dur)).toFixed(1);
  };

  if (anchorIdx !== null && anchorIdx !== barIdx) {
    const a = Math.min(anchorIdx, barIdx);
    const b = Math.max(anchorIdx, barIdx);
    const draggedIsEnd = barIdx === b;
    const oldSpan = Math.max(0.05, origTimes[b] - origTimes[a]);

    let minSpan = 0.0;
    let maxSpan = 0.0;
    for (let i = a; i < b; i++) {
      const { minDur, maxDur } = measureDurationBounds(measures[i]);
      const ratio = (origTimes[i + 1] - origTimes[i]) / oldSpan;
      minSpan = Math.max(minSpan, minDur / Math.max(1e-4, ratio));
      maxSpan = maxSpan === 0 ? maxDur / Math.max(1e-4, ratio) : Math.min(maxSpan, maxDur / Math.max(1e-4, ratio));
    }

    if (draggedIsEnd) {
      let maxB = origTimes[a] + maxSpan;
      let minB = origTimes[a] + minSpan;
      if (!shiftFollowing && b < measures.length) {
        const nextBounds = measureDurationBounds(measures[b]);
        minB = Math.max(minB, origTimes[b + 1] - nextBounds.maxDur);
        maxB = Math.min(maxB, origTimes[b + 1] - nextBounds.minDur);
      }
      const clampedB = Math.max(minB, Math.min(maxB, rawTargetTime));
      const newSpan = clampedB - origTimes[a];
      for (let j = a + 1; j <= b; j++) {
        const ratio = (origTimes[j] - origTimes[a]) / oldSpan;
        times[j] = Number((origTimes[a] + ratio * newSpan).toFixed(4));
      }
      if (shiftFollowing) {
        const delta = times[b] - origTimes[b];
        for (let j = b + 1; j < times.length; j++) {
          times[j] = Number(Math.max(times[j - 1] + 0.12, origTimes[j] + delta).toFixed(4));
        }
      }
      return {
        times,
        status: `Stretch #${a}–#${b - 1}: ~${formatBpm(a)} BPM`,
      };
    }

    // Dragging start anchor `a` while `b` is pinned
    let minA = origTimes[b] - maxSpan;
    let maxA = origTimes[b] - minSpan;
    minA = Math.max(0, minA);
    if (a > 0) {
      const prevBounds = measureDurationBounds(measures[a - 1]);
      minA = Math.max(minA, origTimes[a - 1] + prevBounds.minDur);
      maxA = Math.min(maxA, origTimes[a - 1] + prevBounds.maxDur);
    }
    const clampedA = Math.max(minA, Math.min(maxA, rawTargetTime));
    const newSpan = origTimes[b] - clampedA;
    for (let j = a; j < b; j++) {
      const ratio = (origTimes[b] - origTimes[j]) / oldSpan;
      times[j] = Number((origTimes[b] - ratio * newSpan).toFixed(4));
    }
    return {
      times,
      status: `Stretch #${a}–#${b - 1}: ~${formatBpm(a)} BPM`,
    };
  }

  // Single barline drag (or shift downstream)
  if (shiftFollowing) {
    let delta = rawTargetTime - origTimes[barIdx];
    if (barIdx === 0) {
      delta = Math.max(-origTimes[0], delta);
    } else {
      const prevBounds = measureDurationBounds(measures[barIdx - 1]);
      const minT = origTimes[barIdx - 1] + prevBounds.minDur;
      const maxT = origTimes[barIdx - 1] + prevBounds.maxDur;
      delta = Math.max(minT - origTimes[barIdx], Math.min(maxT - origTimes[barIdx], delta));
    }
    for (let j = barIdx; j < times.length; j++) {
      times[j] = Number(Math.max(0, origTimes[j] + delta).toFixed(4));
    }
    const label = barIdx > 0 ? `Bar #${barIdx - 1}: ${formatBpm(barIdx - 1)} BPM` : `Start: ${times[0].toFixed(3)}s`;
    return { times, status: `${label} (+downstream)` };
  }

  if (barIdx === 0) {
    const firstBounds = measureDurationBounds(measures[0]);
    const minT = Math.max(0, origTimes[1] - firstBounds.maxDur);
    const maxT = origTimes[1] - firstBounds.minDur;
    times[0] = Number(Math.max(minT, Math.min(maxT, rawTargetTime)).toFixed(4));
    return { times, status: `Bar #0: ${formatBpm(0)} BPM` };
  }
  if (barIdx === times.length - 1) {
    const lastBounds = measureDurationBounds(measures[measures.length - 1]);
    const minT = origTimes[barIdx - 1] + lastBounds.minDur;
    const maxT = origTimes[barIdx - 1] + lastBounds.maxDur;
    times[barIdx] = Number(Math.max(minT, Math.min(maxT, rawTargetTime)).toFixed(4));
    return { times, status: `Bar #${measures.length - 1}: ${formatBpm(measures.length - 1)} BPM` };
  }

  const prevBounds = measureDurationBounds(measures[barIdx - 1]);
  const nextBounds = measureDurationBounds(measures[barIdx]);
  const minT = Math.max(origTimes[barIdx - 1] + prevBounds.minDur, origTimes[barIdx + 1] - nextBounds.maxDur);
  const maxT = Math.min(origTimes[barIdx - 1] + prevBounds.maxDur, origTimes[barIdx + 1] - nextBounds.minDur);
  times[barIdx] = Number(Math.max(minT, Math.min(maxT, rawTargetTime)).toFixed(4));
  return {
    times,
    status: `Bar #${barIdx - 1}: ${formatBpm(barIdx - 1)} BPM | #${barIdx}: ${formatBpm(barIdx)} BPM`,
  };
}

// TIMING-ONLY GRID: work from the accepted chart, never the arranger.
function timingEditAllowed() {
  if (!state.data || chartBuilderDraft || state.rebuildInFlight || editorBusy || state.tapArmed || state.drag) {
    showToast("Finish the current editor operation before changing timing.");
    return false;
  }
  return true;
}

function timingRawBarlines(course) {
  const delta = state.importId ? getImportedOffsetDeltaSec() : 0;
  return [...course.measures.map(m => m.start_sec - delta), course.measures.at(-1).end_sec - delta];
}

function applyTimingBarlines(times, label = "Adjust Grid", patch = {}, meters = null, syncEnd = false) {
  if (!timingEditAllowed()) return false;
  const original = state.data.chart;
  const ov = structuredClone(state.data.overrides);
  Object.assign(ov, structuredClone(patch));
  const chart = structuredClone(original);
  const first = chart.courses[0];
  const oldTimes = first?.measures.length ? timingRawBarlines(original.courses[0]) : [];
  if (!first || !first.measures.length || times.length !== first.measures.length + 1 ||
      times.some(t => !Number.isFinite(t) || t < 0) ||
      (meters && meters.length !== first.measures.length)) {
    showToast("Grid change rejected: the new bar count or timing is invalid. Notes unchanged.");
    return false;
  }
  const lockError=alignmentLocksMatch(times,ov);
  if(lockError){showToast(lockError);return false;}
  const requested = (ov.global_offset_ms || 0) / 1000;
  const resetting = label === "Reset Grid" || label === "Clear Taps";
  const sourceOffset = Number(state.data.analysis_summary?.source_offset_sec);
  const importBase = resetting && Number.isFinite(sourceOffset) ? sourceOffset : times[0];
  const importHeader = requested === 0 ? importBase : Math.max(0, importBase + requested);
  const delta = state.importId ? Math.max(0, importHeader) - Math.max(0, importBase) : 0;
  for (let c = 0; c < chart.courses.length; c++) {
    const course = chart.courses[c];
    const previous = original.courses[c];
    const previousTimes = previous.measures.length ? timingRawBarlines(previous) : [];
    if (previousTimes.length !== oldTimes.length ||
        previousTimes.some((value,i) => Math.abs(value-oldTimes[i]) > 0.025) ||
        previous.measures.some((m,i) => i+1<previous.measures.length && Math.abs(m.end_sec-previous.measures[i+1].start_sec)>0.025)) {
      showToast("Grid change rejected: difficulties do not share one timing grid. Notes unchanged.");
      return false;
    }
    for (let i = 0; i < course.measures.length; i++) {
      const m = course.measures[i];
      const dur = times[i+1] - times[i];
      const [n,d] = meters ? meters[i] : [m.numerator,m.denominator];
      const bpm = 240*n/(d*dur);
      if (!Number.isInteger(n) || !Number.isInteger(d) || n<1 || d<1 || n>32 || d>32 ||
          dur < 0.12 || !(bpm > 20 && bpm < 500)) {
        showToast(`Grid change rejected: bar #${i} would have invalid timing or BPM. Notes unchanged.`);
        return false;
      }
      m.start_sec = times[i]+delta;
      m.end_sec = times[i+1]+delta;
      m.bpm = bpm;
      m.numerator = n;
      m.denominator = d;
    }
  }
  ov.barline_times = label === "Reset Grid" || label === "Clear Taps" ? [] : [...times];
  if (ov.trim_end_sec != null) ov.trim_end_sec = times.at(-1);
  chart.offset_sec = state.importId ? importHeader : times[0]+requested;
  // Base BPM is a header reference; per-bar BPM is authoritative.
  if (!state.importId) {
    const bpms = first.measures.map(m => m.bpm).sort((a,b)=>a-b);
    chart.base_bpm = (bpms[(bpms.length-1)>>1]+bpms[bpms.length>>1])/2;
  }
  saveUndoPoint(label);
  state.data = {...state.data, chart, overrides:ov};
  if (syncEnd) syncLastSectionEndWithChartEnd(oldTimes.at(-1), times.at(-1));
  finishTimingEdit();
  return true;
}

function finishTimingEdit() {
  finishLocalNoteEdit();
  updateTapStatusBadge();
  updateGridUI();
  renderSectionList();
  renderRegions(false);
  refreshEditorAudio();
  // Timeline extent may change, but selection and note identities do not.
  const scroll = document.getElementById("laneScroll");
  if (scroll) scroll.max = String(getChartDuration() || 1);
}

function applyTimingOffset(value) {
  const input = document.getElementById("globalOffsetInput");
  const before = state.data?.overrides?.global_offset_ms || 0;
  if (!timingEditAllowed() || !Number.isFinite(value) || Math.abs(value)>60000) {
    if (input) input.value = String(before);
    return false;
  }
  if (value === before) return true;
  if(alignmentAnchors().length){if(input)input.value=String(before);showToast("Global offset would move locked alignment anchors. Unlock them first.");return false;}
  const chart = structuredClone(state.data.chart);
  const ov = {...state.data.overrides, global_offset_ms:value};
  if (state.importId) {
    const rawOffset = ov.barline_times?.length ? ov.barline_times[0] : Number(state.data.analysis_summary?.source_offset_sec);
    const basis = Number.isFinite(rawOffset) ? rawOffset : chart.offset_sec-before/1000;
    const nextOffset = value === 0 ? basis : Math.max(0,basis+value/1000);
    const actual = Math.max(0,nextOffset)-Math.max(0,chart.offset_sec);
    chart.offset_sec = nextOffset;
    for (const course of chart.courses) for (const m of course.measures) {
      m.start_sec += actual;
      m.end_sec += actual;
    }
  } else {
    chart.offset_sec = chart.courses[0].measures[0].start_sec + value/1000;
  }
  saveUndoPoint("Global Offset");
  state.data = {...state.data,chart,overrides:ov};
  if (input) input.value = String(value);
  finishTimingEdit();
  return true;
}

function timingRequestStamp() {
  return {song:state.songId, imported:state.importId, seq:state.editSeq, stamp:editStamp()};
}
function timingRequestCurrent(token) {
  return !!token && token.song===state.songId && token.imported===state.importId &&
    token.seq===state.editSeq && token.stamp===editStamp() && !chartBuilderDraft && !state.tapArmed && !state.drag && !editorBusy && !state.rebuildInFlight;
}

async function deriveTimingGrid(patch, label) {
  if (!timingEditAllowed()) return false;
  if(alignmentAnchors().length){showToast("Unlock alignment anchors before resetting or deriving a different source grid.");return false;}
  if((state.data?.overrides?.meter_pair_starts?.length || state.data?.overrides?.meter_pair_singletons?.length) && Object.hasOwn(patch,"custom_downbeats")){
    showToast("Tap-derived regridding is unavailable on paired grids. Undo pairing first.");return false;
  }
  if (state.importId && label !== "Reset Grid") {
    showToast("Tap-derived timing requires cached song analysis.");
    renderRegions(true);
    return false;
  }
  const count = getActiveCourse()?.measures.length;
  if (!count) return false;
  const token = timingRequestStamp();
  try {
    if (state.importId) {
      const res = await fetch(`/api/imported/${encodeURIComponent(state.importId)}`);
      const json = await res.json();
      if (!timingRequestCurrent(token)) return false;
      const active = getActiveCourse().difficulty;
      const original = json.chart?.courses.find(c=>c.difficulty===active);
      const bars = original?.measures?.slice(0,count);
      if (!res.ok || bars?.length !== count || (state.data.overrides.trim_end_sec == null && original.measures.length !== count)) {
        showToast("Cannot restore an imported grid with a different bar count. Notes unchanged.");
        return false;
      }
      return applyTimingBarlines([...bars.map(m=>m.start_sec),bars.at(-1).end_sec],label,patch,bars.map(m=>[m.numerator,m.denominator]));
    }
    const res = await fetch(`/api/songs/${encodeURIComponent(state.songId)}/grid/derive-timing`, {
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({overrides:{...state.data.overrides,...patch},measure_count:count}),
    });
    const json = await res.json();
    if (!timingRequestCurrent(token)) return false;
    if (!res.ok) {
      showToast(typeof json.detail==="string"?json.detail:"Timing change rejected.");
      renderRegions(true);
      return false;
    }
    const course = getActiveCourse();
    if (json.meters?.some(([n,d],i)=>n!==course.measures[i]?.numerator || d!==course.measures[i]?.denominator)) {
      showToast("Proposed grid changes time signatures. Existing grid and notes unchanged.");
      renderRegions(true);
      return false;
    }
    const ok = applyTimingBarlines(json.barline_times,label,patch);
    if (!ok) renderRegions(true);
    return ok;
  } catch (error) {
    if (timingRequestCurrent(token)) { showToast(error.message || "Timing calculation failed."); renderRegions(true); }
    return false;
  }
}

async function runTapTimingTool(endpoint, body, label) {
  if (!timingEditAllowed() || state.importId) return false;
  const token = timingRequestStamp();
  try {
    const res = await fetch(`/api/songs/${encodeURIComponent(state.songId)}/taps/${endpoint}`, {
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),
    });
    const json = await res.json();
    if (!timingRequestCurrent(token)) return false;
    if (!res.ok || !Array.isArray(json.taps)) {
      showToast(typeof json.detail==="string"?json.detail:"Tap correction failed.");
      return false;
    }
    return deriveTimingGrid({custom_downbeats:json.taps,barline_times:[]},label);
  } catch (error) {
    if (timingRequestCurrent(token)) showToast(error.message || "Tap correction failed.");
    return false;
  }
}

function computeFlattenedEvents(course) {
  if (!course) return { notes: [], rolls: [] };
  const offsetDelta = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000.0;
  const notes = [];
  const rolls = [];
  let rollStart = null;

  for (const m of course.measures) {
    const start = m.start_sec + offsetDelta;
    const end = m.end_sec + offsetDelta;
    const dur = end - start;
    const L = m.notes.length;

    for (let s = 0; s < L; s++) {
      const code = m.notes[s];
      const t = start + (s / L) * dur;
      if (code === 5 || code === 6 || code === 7 || code === 9) {
        rollStart = {
          time: t,
          big: code === 6,
          balloon: code === 7,
          kusudama: code === 9,
          mIdx: m.measure_idx,
          sIdx: s,
          grid: L,
          editIdentity: resolveRenderedEditIdentity(m.measure_idx, s, L, code),
        };
      } else if (code === 8 && rollStart) {
        const endIdentity = resolveRenderedEditIdentity(m.measure_idx, s, L, code);
        rolls.push({
          ...rollStart,
          start: rollStart.time,
          end: t,
          endMIdx: m.measure_idx,
          endSIdx: s,
          endGrid: L,
          startKey: rollStart.editIdentity.key,
          endKey: endIdentity.key,
          identityAmbiguous: rollStart.editIdentity.ambiguous || endIdentity.ambiguous,
        });
        rollStart = null;
      } else if (code >= 1 && code <= 4) {
        const identity = resolveRenderedEditIdentity(m.measure_idx, s, L, code);
        notes.push({
          time: t,
          code,
          mIdx: m.measure_idx,
          sIdx: s,
          grid: L,
          key: identity.key,
          identityAmbiguous: identity.ambiguous,
        });
      }
    }
  }
  return { notes, rolls };
}

// Render-only cache. Editing operations retain their direct computation path.
let renderFlattenedEventsCache = null;

function getRenderFlattenedEvents(course) {
  if (!course) return { notes: [], rolls: [] };

  const difficulty = document.getElementById("diffSelect")?.value || "";
  const offsetDelta = state.importId
    ? 0.0
    : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
  const noteEdits = state.data?.overrides?.note_edits || null;
  const cache = renderFlattenedEventsCache;

  if (
    cache &&
    cache.course === course &&
    cache.measures === course.measures &&
    cache.data === state.data &&
    cache.noteEdits === noteEdits &&
    cache.difficulty === difficulty &&
    cache.editSeq === state.editSeq &&
    cache.offsetDelta === offsetDelta &&
    cache.importId === state.importId
  ) {
    return cache.result;
  }

  const result = computeFlattenedEvents(course);

  renderFlattenedEventsCache = {
    course,
    measures: course.measures,
    data: state.data,
    noteEdits,
    difficulty,
    editSeq: state.editSeq,
    offsetDelta,
    importId: state.importId,
    result,
  };

  return result;
}

function orderedBalloonKeys(course) {
  if (!course) return [];
  const keys = [];
  for (const m of course.measures) {
    const L = m.notes.length;
    for (let s = 0; s < L; s++) {
      if (m.notes[s] === 7 || m.notes[s] === 9) {
        keys.push(editKey(m.measure_idx, s, L));
      }
    }
  }
  return keys;
}

function getEffectiveBalloonCounts(course, difficulty) {
  const overrideCounts = state.data?.overrides?.balloon_counts_by_course?.[difficulty];
  if (Array.isArray(overrideCounts)) {
    return [...overrideCounts];
  }
  return [...(course?.balloon_counts || [])];
}

// Sprint 14K2: exact overwrite span is optional on older editor revisions.
var selectionOverwriteRange=null;
function overwriteSelectionSignature(){
  return JSON.stringify([[...(state.selectedKeys||[])].sort(),[...(state.selectedRollKeys||[])].sort()]);
}
function rememberOverwriteRange(range,course=getActiveCourse()){
  selectionOverwriteRange=range&&course?{range:{...range},course,data:state.data,
    seq:state.editSeq,signature:overwriteSelectionSignature()}:null;
}
function getOverwriteRange(course=getActiveCourse()){
  const r=selectionOverwriteRange;
  return r&&r.course===course&&r.data===state.data&&r.seq===state.editSeq&&
    r.signature===overwriteSelectionSignature()?{...r.range}:null;
}

// Sprint 14K2: selection compatibility
function clearSelection() {
  rememberOverwriteRange(null);
  state.selectedKeys.clear();
  state.selectedRollKeys.clear();
  updateSelectionUI();
}

function selectAllChartItems() {
  const course = getActiveCourse();
  if (!course) return;
  const { notes, rolls } = computeFlattenedEvents(course);
  state.selectedKeys = new Set(notes.filter((note) => !note.identityAmbiguous && note.key).map((note) => note.key));
  state.selectedRollKeys = new Set(rolls.filter((roll) => !roll.identityAmbiguous && roll.startKey).map((roll) => roll.startKey));
  updateSelectionUI();
}

function selectedSectionRange() {
  const sec = state.data?.overrides?.sections?.[state.selectedSectionIdx];
  return sec && sec.end_sec > sec.start_sec ? [sec.start_sec, Math.min(sec.end_sec, getSectionTrimLimitSec())] : null;
}
function sectionDisplayOffset() {
  return state.importId ? getImportedOffsetDeltaSec() : (Number(state.data?.overrides?.global_offset_ms) || 0) / 1000;
}
function selectSectionNotes() {
  openSelectionAdjustments();
  const course = getActiveCourse();
  const range = selectedSectionRange();
  if (!course || !range || range[1] <= range[0]) return showToast("Select a section first.");
  const offset = sectionDisplayOffset();
  const lo = range[0] + offset, hi = range[1] + offset;
  const {notes, rolls} = computeFlattenedEvents(course);
  state.selectedKeys = new Set(notes.filter(n=>n.key && !n.identityAmbiguous && n.time >= lo-1e-7 && n.time < hi-1e-7).map(n=>n.key));
  state.selectedRollKeys = new Set(rolls.filter(r=>r.startKey && !r.identityAmbiguous && r.end > lo+1e-7 && r.start < hi-1e-7).map(r=>r.startKey));
  updateSelectionUI();
  showToast(`Selected ${state.selectedKeys.size} notes and ${state.selectedRollKeys.size} rolls in section.`);
}
function setSingleNoteSelection(key) {
  rememberOverwriteRange(null);
  state.selectedKeys.clear();
  state.selectedRollKeys.clear();
  if (key) state.selectedKeys.add(key);
  updateSelectionUI();
}

function setSingleRollSelection(startKey) {
  rememberOverwriteRange(null);
  state.selectedKeys.clear();
  state.selectedRollKeys.clear();
  if (startKey) state.selectedRollKeys.add(startKey);
  updateSelectionUI();
}

function hasSelection() {
  return state.selectedKeys.size > 0 || state.selectedRollKeys.size > 0;
}

function getSingleSelectedRollKey() {
  if (state.selectedKeys.size === 0 && state.selectedRollKeys.size === 1) {
    return [...state.selectedRollKeys][0];
  }
  return null;
}

function updateBalloonControl() {
  const control = document.getElementById("balloonCountControl");
  const input = document.getElementById("balloonCount");
  const course = getActiveCourse();
  const difficulty = document.getElementById("diffSelect").value;
  const singleRollKey = getSingleSelectedRollKey();
  let selectedBalloonIdx = -1;

  if (singleRollKey && course) {
    selectedBalloonIdx = orderedBalloonKeys(course).indexOf(singleRollKey);
  }

  const show = state.activeTool === "7" || state.activeTool === "9" || selectedBalloonIdx >= 0;
  control.classList.toggle("hidden", !show);

  if (selectedBalloonIdx >= 0 && course) {
    const counts = getEffectiveBalloonCounts(course, difficulty);
    input.value = String(counts[selectedBalloonIdx] ?? 10);
  }
}

function syncShiftAllButton() {
  const side = document.getElementById("chkShiftFollowing");
  const button = document.getElementById("btnShiftAll");
  if (!side || !button) return;
  const enabled = Boolean(state.data);
  button.disabled = !enabled;
  button.setAttribute("aria-pressed", String(side.checked));
  button.title = enabled
    ? (side.checked
      ? "SHIFT ALL ON — Dragging a barline moves all following barlines by the same amount. Click to turn OFF."
      : "SHIFT ALL OFF — Dragging a barline changes its adjacent timing only. Click to turn ON.")
    :  "Open a chart to toggle SHIFT ALL. Current setting: " + (side.checked ? "ON" : "OFF") + ".";
}


// Persistent alignment anchors are separate from the transient Grid pin.
let alignmentAnchorBusy=false;
function alignmentAnchors(ov=state.data?.overrides){return ov?.alignment_anchors||[];}
function alignmentChartIndex(anchor,ov=state.data?.overrides){
  const pairs=ov?.meter_pair_starts||[],source=anchor.source_bar_index;
  if(pairs.includes(source-1))return -1;
  return source-pairs.filter(i=>i<source).length;
}
function alignmentLocksMatch(times,ov=state.data?.overrides){
  const off=(Number(ov?.global_offset_ms)||0)/1000;
  for(const a of alignmentAnchors(ov)){
    const i=alignmentChartIndex(a,ov);
    if(i<0||i>=times.length-1||Math.abs(times[i]+off-a.audio_time_sec)>.001)
      return "Locked MIDI source bar "+(a.source_bar_index+1)+" would move. Unlock it first.";
  }
  return "";
}
function updateAlignmentAnchorUI(){
  const list=document.getElementById("alignmentAnchorList");
  if(!list)return;
  const course=getActiveCourse(),ov=state.data?.overrides,anchors=alignmentAnchors(ov);
  const summary=state.data?.analysis_summary,verified=!state.importId&&Boolean(summary?.alignment_id&&summary?.source_grid_count);
  const previous=list.value;
  list.replaceChildren(...anchors.map(a=>{
    const i=alignmentChartIndex(a,ov),stale=a.alignment_id!==summary?.alignment_id;
    const o=new Option(`Source ${a.source_bar_index+1} · Highway #${i} · ${fmtTime(a.audio_time_sec)}${stale?" · STALE":""}`,String(a.source_bar_index));
    o.title=`Retained MIDI source bar ${a.source_bar_index+1}; solver index ${a.solver_bar_index}; exact audio ${a.audio_time_sec.toFixed(4)} s`;
    return o;
  }));
  if(anchors.some(a=>String(a.source_bar_index)===previous))list.value=previous;
  else if(anchors.length)list.selectedIndex=0;
  document.getElementById("alignmentBarNumber").max=String(Math.max(0,(course?.measures?.length||1)-1));
  const canPin=!!course&&!state.importId;
  document.getElementById("btnPinAlignmentBar").disabled=!canPin||alignmentAnchorBusy;
  document.getElementById("btnLockAlignmentAnchor").disabled=!verified||!course||alignmentAnchorBusy||
    !Number.isInteger(state.gridAnchorIdx)||state.gridAnchorIdx<0||state.gridAnchorIdx>=course.measures.length||
    anchors.some(a=>alignmentChartIndex(a,ov)===state.gridAnchorIdx);
  for(const id of ["btnJumpAlignmentAnchor","btnRemoveAlignmentAnchor","btnClearAlignmentAnchors"])
    document.getElementById(id).disabled=!anchors.length||alignmentAnchorBusy;
  document.getElementById("btnGuidedAlignment").disabled=!verified||!anchors.length||alignmentAnchorBusy||
    anchors.some(a=>a.alignment_id!==summary?.alignment_id);
  document.getElementById("alignmentAnchorStatus").textContent=anchors.some(a=>a.alignment_id!==summary?.alignment_id)
    ?"One or more locks refer to an older source alignment. Unlock before editing or rebuilding."
    :!verified?"Locking requires a workspace with a captured MIDI measure grid."
    :`${anchors.length} locked source bar(s). Save draft or export to persist. Select an anchor to realign subsequent bars.`;
}
function selectedAlignmentAnchor(){
  const value=document.getElementById("alignmentAnchorList").value;
  return alignmentAnchors().find(a=>String(a.source_bar_index)===value);
}
function pinNumberedAlignmentBar(i){
  const course=getActiveCourse();
  if(!timingEditAllowed()||state.importId||!Number.isInteger(i)||!course?.measures[i])
    return showToast("Choose an existing numbered measure (not the final barline).");
  state.gridAnchorIdx=i;
  document.getElementById("alignmentBarNumber").value=String(i);
  if(wavesurfer?.isPlaying())wavesurfer.pause();
  seekToSec(course.measures[i].start_sec+(Number(state.data.overrides.global_offset_ms)||0)/1000);
  updateGridUI();
}
async function lockAlignmentPin(){
  if(alignmentAnchorBusy||!timingEditAllowed()||state.importId)return;
  const i=state.gridAnchorIdx,first=state.data.chart.courses[0];
  if(!Number.isInteger(i)||!first?.measures[i])return showToast("Pin a numbered measure first.");
  const token=timingRequestStamp(),ov=structuredClone(state.data.overrides);
  ov.barline_times=timingRawBarlines(first);
  alignmentAnchorBusy=true;updateAlignmentAnchorUI();
  try{
    const res=await fetch(`/api/songs/${encodeURIComponent(state.songId)}/alignment/anchor`,{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({overrides:ov,chart_snapshot:state.data.chart,chart_bar_index:i})
    });
    const data=await res.json();
    if(!timingRequestCurrent(token)||state.gridAnchorIdx!==i)return;
    if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Anchor rejected.");
    saveUndoPoint("Lock alignment anchor");
    ov.alignment_anchors=[...alignmentAnchors(ov),data.anchor].sort((a,b)=>a.source_bar_index-b.source_bar_index);
    state.data.overrides=ov;
    finishLocalNoteEdit();updateGridUI();
    document.getElementById("alignmentAnchorList").value=String(data.anchor.source_bar_index);
    editorDiagnostic("editor",`Locked MIDI source bar ${data.anchor.source_bar_index+1} at ${data.anchor.audio_time_sec.toFixed(4)}s`);
    showToast("Alignment anchor locked. Save draft/export when ready.");
  }catch(e){if(timingRequestCurrent(token))showToast(e.message);}
  finally{alignmentAnchorBusy=false;updateAlignmentAnchorUI();}
}
async function guidedAlignment(){
  if(alignmentAnchorBusy||!timingEditAllowed()||state.importId)return;
  const a=selectedAlignmentAnchor();
  if(!a)return showToast("Choose a saved alignment anchor first.");
  const start=alignmentChartIndex(a),first=state.data.chart.courses[0];
  if(start<0||!first?.measures[start])return showToast("Anchor does not match this chart.");
  if(wavesurfer?.isPlaying())wavesurfer.pause();
  const token=timingRequestStamp(),ov=structuredClone(state.data.overrides);
  ov.barline_times=timingRawBarlines(first);
  const result=document.getElementById("guidedAlignmentResult");
  alignmentAnchorBusy=true;updateAlignmentAnchorUI();
  const mode=document.getElementById("guidedAlignmentMode").value;
  const scope=document.getElementById("guidedAlignmentScope").value;
  result.textContent=(mode==="raw_midi_reseed"?"Reconstructing raw MIDI timing":"Polishing accepted timing")+" from highway #"+start+" at "+a.audio_time_sec.toFixed(4)+"s"+(scope==="next_anchor"?" to next lock":" to song end")+"…";
  editorDiagnostic("editor",result.textContent+" Locked intro and existing notes preserved.");
  try{
    const res=await fetch(`/api/songs/${encodeURIComponent(state.songId)}/alignment/guided-preview`,{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({overrides:ov,chart_snapshot:state.data.chart,source_bar_index:a.source_bar_index,mode,scope})
    });
    const data=await res.json();
    if(!timingRequestCurrent(token)){result.textContent="Alignment preview discarded: chart changed.";return;}
    if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Guided alignment failed.");
    const q=data.summary;
    const stats=q.before==null?"":` Onset score ${q.before.toFixed(3)} → ${q.after.toFixed(3)} (heuristic).`;
    const details=q.mode==="raw_midi_reseed"&&q.source_seed_end_sec!=null
      ? ` Raw MIDI seed end ${q.source_seed_end_sec}s; previous end ${q.existing_end_sec}s; candidate end ${q.proposed_end_sec}s. Seed deviation ${q.max_seed_shift_ms}ms; worse evidence bars ${q.worse_evidence_bars??0}.`
      : "";
    const audit=q.match_audit;
    const auditText=audit? `\nOne-to-one ±${audit.tolerance_ms}ms onset match: ${audit.before_matches}/${audit.expected} → ${audit.after_matches}/${audit.expected} (${audit.status.replaceAll("_"," ")}; flux proxy).` : "";
    const windows=audit?.regressed_windows?.length ? "\nRegressed windows (1-based): "+audit.regressed_windows.map(w=>w.first_bar+"–"+w.last_bar+" ("+Math.round(w.before*100)+"% → "+Math.round(w.after*100)+"%)").join(", ") : "";
    const range=`\nSource bar ${q.source_anchor_bar}; highway #${start} through boundary #${q.end_bar}.`;
    result.textContent=q.reason+stats+details+range+auditText+windows;
    editorDiagnostic("editor","Guided alignment preview: "+result.textContent);
    if(!data.changed){showToast(q.reason);return;}
    const msg=`From highway #${start}: ${q.changed_barlines} barline(s) would move, maximum ${q.max_move_ms} ms.
${q.evidence_bars} bars had kick/snare evidence.${stats}${details}${range}${auditText}${windows}

The opening, saved anchors, meter, note patterns and other difficulties stay intact; all difficulties share the corrected timing. Section boundaries and original analysis are not rewritten. This is a timing edit, not a new audio import. Verify by ear after applying. Undo restores the previous grid. Save/export when ready.`;
    if(!await labConfirm("Apply guided realignment?",msg,"Apply timing")){result.textContent="Preview discarded. Grid unchanged.";return;}
    if(!timingRequestCurrent(token)){result.textContent="Alignment preview discarded: chart changed.";return;}
    if(applyTimingBarlines(data.barline_times,"Guided Alignment from Anchor",{},null,false)){
      result.textContent=`Applied ${q.changed_barlines} barline moves (max ${q.max_move_ms} ms).`+stats+range+auditText;
      editorDiagnostic("editor",result.textContent);
      showToast("Guided timing applied. Listen, undo if needed, then save/export.");
    }else result.textContent="Grid rejected. Nothing changed.";
  }catch(e){if(timingRequestCurrent(token)){result.textContent=e.message;showToast(e.message);editorDiagnostic("error",e.message);}}
  finally{alignmentAnchorBusy=false;updateAlignmentAnchorUI();}
}
function removeAlignmentAnchor(all=false){
  if(alignmentAnchorBusy||!timingEditAllowed())return;
  const current=alignmentAnchors(),a=selectedAlignmentAnchor();
  if(!current.length||(!all&&!a))return;
  saveUndoPoint(all?"Clear alignment anchors":"Unlock alignment anchor");
  state.data.overrides.alignment_anchors=all?[]:current.filter(x=>x.source_bar_index!==a.source_bar_index);
  finishLocalNoteEdit();updateGridUI();
  editorDiagnostic("editor",all?"Cleared alignment locks":`Unlocked MIDI source bar ${a.source_bar_index+1}`);
  showToast("Alignment lock removed. Timing unchanged.");
}

var timingReviewState=null;
var timingReviewBusy=false;
function timingReviewCurrent(){
  const r=timingReviewState;
  return !!r&&r.data===state.data&&r.seq===state.editSeq&&r.song===state.songId&&!state.importId;
}
const timingReviewNames={weak:"Weak match",review:"Review",offset_candidate:"Offset candidate",supported:"Supported",low_evidence:"Low evidence",unverified:"Unverified",geometry:"Bar distortion",phase_candidate:"Phase candidate",proxy_only:"Flux only"};
const timingReviewIssues=new Set(["weak","review","offset_candidate","unverified","geometry","phase_candidate"]);
function timingReviewMatches(w,filter){
  return filter==="all"||(filter==="issues"&&timingReviewIssues.has(w.status))||
    filter===w.status||(filter==="weak"&&(w.captured_status==="weak"||w.detector_status==="weak"))||
    (filter==="offset_candidate"&&(w.flux_alternative_ms!=null||w.alternative_ms!=null))||
    (filter==="phase_candidate"&&w.captured_status==="alternative");
}
function timingReviewRows(){
  if(!timingReviewCurrent())return [];
  const filter=document.getElementById("timingReviewFilter")?.value;
  return timingReviewState.report.windows.filter(w=>timingReviewMatches(w,filter));
}
function refreshTimingReview(rebuild=false){
  const list=document.getElementById("timingReviewList");
  if(!list)return;
  const status=document.getElementById("timingReviewStatus");
  const btn=document.getElementById("btnScanTimingReview");
  btn.disabled=timingReviewBusy||!state.data||!!state.importId;
  if(!timingReviewCurrent()){
    list.replaceChildren();
    if(!timingReviewBusy)status.textContent=timingReviewState?"Review stale after chart edit or song change. Scan again.":"Scan the current workspace grid against its audio. No edits.";
  }else if(rebuild){
    const prev=list.value,rows=timingReviewRows();
    list.replaceChildren(...rows.map(w=>new Option(
      "#"+w.first+"–"+w.last+" · "+timingReviewNames[w.status]+" · "+(w.recall===null?"—":Math.round(w.recall*100)+"%")+
      (w.alternative_ms!==null?" · "+(w.alternative_ms>0?"+":"")+w.alternative_ms+"ms":"")+(w.geometry?.length?" · "+w.geometry.map(g=>"#"+g.bar).join(", "):""),String(w.first))));
    if(rows.some(w=>String(w.first)===prev))list.value=prev;
    else if(rows.length)list.selectedIndex=0;
    const report=timingReviewState.report;
    status.textContent=rows.length+"/"+report.windows.length+" windows · "+report.source+"\n"+report.method+(report.note?"\n"+report.note:"");
  }
  const enabled=timingReviewCurrent()&&list.options.length>0;
  for(const id of ["btnTimingReviewPrev","btnTimingReviewNext","btnTimingReviewJump","btnTimingReviewPin"])
    document.getElementById(id).disabled=!enabled;
  const pinBtn=document.getElementById("btnTimingReviewPin");
  if(pinBtn){
    const canPin=enabled&&timingReviewState.report.can_pin!==false;
    pinBtn.disabled=!canPin;
    pinBtn.title=canPin?"Pin the numbered MIDI source bar.":"Numbered MIDI identities are required to pin from this review.";
  }
  const w=enabled?timingReviewRows().find(w=>String(w.first)===list.value):null;
  document.getElementById("timingReviewDetail").textContent=w?
    "Highway #"+w.first+"–"+w.last+" · "+(w.status==="unverified"?"Unverified source mapping. Navigation only.":w.matched+"/"+w.expected+" matches (±35ms).")+
    (w.alternative_ms!==null?" Local "+(w.alternative_ms>0?"+":"")+w.alternative_ms+"ms candidate: "+w.alternative_matches+"/"+w.expected+" matches. Review only.":"")+(w.detail?" "+w.detail:""):"";
}
async function scanTimingReview(){
  if(timingReviewBusy||state.importId||!timingEditAllowed())return;
  const first=state.data?.chart?.courses?.[0];if(!first?.measures?.length)return;
  const token=timingRequestStamp(),ov=structuredClone(state.data.overrides);
  ov.barline_times=timingRawBarlines(first);
  const status=document.getElementById("timingReviewStatus");
  timingReviewBusy=true;timingReviewState=null;refreshTimingReview();
  status.textContent="Scanning audio onset evidence…";
  try{
    const res=await fetch("/api/songs/"+encodeURIComponent(state.songId)+"/alignment/review",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({overrides:ov,chart_snapshot:state.data.chart})
    });
    const report=await res.json();
    if(!timingRequestCurrent(token)){status.textContent="Scan discarded: chart or workspace changed.";return;}
    if(!res.ok)throw Error(typeof report.detail==="string"?report.detail:"Timing review failed.");
    timingReviewState={data:state.data,seq:state.editSeq,song:state.songId,report};
    refreshTimingReview(true);
    editorDiagnostic("editor","Timing review: "+report.windows.length+" windows; "+report.windows.filter(w=>timingReviewIssues.has(w.status)).length+" to review. "+report.source+". Saved detector windows="+(report.detector_windows??0)+"; captured detector windows="+(report.captured_windows??0)+"; geometry bars="+(report.geometry_bars||[]).join(",")+"; "+JSON.stringify(report.status_counts||{})+". No edits.");
  }catch(e){
    if(timingRequestCurrent(token)){status.textContent=e.message;editorDiagnostic("error",e.message);}
  }finally{
    timingReviewBusy=false;
    // Preserve the meaningful scan failure/discard message.
    const msg=status.textContent;
    refreshTimingReview(!!timingReviewState);
    if(!timingReviewState)status.textContent=msg;
  }
}
function jumpTimingReview(step=0,pin=false){
  if(!timingReviewCurrent()){refreshTimingReview();return showToast("Scan again before navigating timing issues.");}
  const list=document.getElementById("timingReviewList");
  const rows=timingReviewRows();
  if(!rows.length)return;
  if(step)list.selectedIndex=Math.max(0,Math.min(rows.length-1,list.selectedIndex+step));
  const w=rows.find(w=>String(w.first)===list.value);
  if(!w)return;
  if(pin){if(timingReviewState.report.can_pin===false)return showToast("Numbered MIDI source identity unavailable for this workspace.");pinNumberedAlignmentBar(w.first);}
  else {if(wavesurfer?.isPlaying())wavesurfer.pause();seekToSec(w.start_sec);}
  refreshTimingReview();
}
function drawTimingReview(ctx,xForTime,W,ghostY){
  if(!timingReviewCurrent()||!document.getElementById("timingReviewOverlay")?.checked||
      getVisibleChartBuilderPreview()||state.gridPreviewTimes)return;
  ctx.save();
  for(const w of timingReviewState.report.windows){
    const a=xForTime(w.start_sec),b=xForTime(w.end_sec);
    if(Math.max(a,b)<0||Math.min(a,b)>W)continue;
    const fill={weak:"#e35c61",review:"#dca94d",offset_candidate:"#e89b40",supported:"#4fbc90",low_evidence:"#707b8d",unverified:"#707b8d",geometry:"#f45f98",phase_candidate:"#f1bc58",proxy_only:"#707b8d"}[w.status];
    ctx.globalAlpha=.75;ctx.fillStyle=fill;
    ctx.fillRect(Math.max(0,Math.min(a,b)),ghostY-46,Math.max(0,Math.min(W,Math.max(a,b))-Math.max(0,Math.min(a,b))),3);
  }
  ctx.restore();
}

function updateGridUI() {
  refreshTimingReview();
  syncShiftAllButton();
  const gridControls = document.getElementById("gridControls");
  const badge = document.getElementById("gridAnchorBadge");
  const resetBtn = document.getElementById("btnResetGrid");
  const hasWarps = Boolean(state.data?.overrides?.barline_times?.length);
  gridControls.classList.remove("hidden");
  document.getElementById("btnMovePinToPlayhead").disabled=!state.data||!Number.isInteger(state.gridAnchorIdx);
  document.getElementById("barMeterSelect").disabled=!getActiveCourse();

  if (state.gridAnchorIdx !== null) {
    badge.textContent = `Pin: Bar #${state.gridAnchorIdx} (drag another barline)`;
    badge.style.borderColor = "#3ddc84";
  } else {
    badge.textContent = "Pin: none (double-click barline to pin)";
    badge.style.borderColor = "#2a303d";
  }
  resetBtn.disabled = !hasWarps;
  updateAlignmentAnchorUI();
}

function openSelectionAdjustments() {
  const panel=document.querySelector(".selection-adjustment-card");
  if(panel)panel.open=true;
}
function updateSelectionUI() {
  const count = state.selectedKeys.size + state.selectedRollKeys.size;
  // Compare membership, not just count: selecting a different same-sized group is a new selection.
  const panel=document.querySelector(".selection-adjustment-card");
  const signature=[...state.selectedKeys].join("|")+";"+[...state.selectedRollKeys].join("|");
  if(panel){
    if(count && panel.dataset.selectionSignature!==signature)openSelectionAdjustments();
    panel.dataset.selectionSignature=signature;
  }
  const badge = document.getElementById("selectionBadge");
  badge.textContent = `${count} selected`;
  badge.style.borderColor = count > 0 ? "#3ddc84" : "#2a303d";

  const disabled = count === 0;
  const selectAllButton = document.getElementById("btnSelectAll");
  if (selectAllButton) selectAllButton.disabled = !state.data;
  document.getElementById("btnSelectSectionNotes").disabled = !selectedSectionRange();
  document.getElementById("btnFitSelection").disabled=!count;
  document.getElementById("btnFitSection").disabled=!selectedSectionRange();
  for(const id of ["btnFitSong","btnFitSongQuick","btnAdvancedSelect","btnAdvancedInvert"])
    document.getElementById(id).disabled=!getActiveCourse();
  document.getElementById("btnRemoveBigNotes").disabled = !getActiveCourse();
  document.getElementById("btnRemoveSectionBigNotes").disabled = !selectedSectionRange();
  const canTransfer = (state.data?.chart?.courses?.length || 0)>1;
  document.getElementById("btnSendSelection").disabled = !canTransfer || count===0;
  document.getElementById("btnSendSection").disabled = !canTransfer || !selectedSectionRange();
  for (const id of ["btnApplyKaBalance","btnShuffleKaBalance","btnApplySelectionComplexity","btnSmallSelection","btnBigSelection"])
    document.getElementById(id).disabled = state.selectedKeys.size===0;
  document.getElementById("btnInchLeft").disabled = disabled;
  document.getElementById("btnInchRight").disabled = disabled;
  document.getElementById("btnFlipSelection").disabled = state.selectedKeys.size === 0;
  document.getElementById("btnQuantizeNotes").disabled = state.selectedKeys.size === 0;
  for (const id of ["btnSetDonSelection", "btnSetKaSelection", "btnSetBigDonSelection", "btnSetBigKaSelection"]) {
    document.getElementById(id).disabled = state.selectedKeys.size === 0;
  }
  document.getElementById("btnCopySelection").disabled = disabled;
  document.getElementById("btnPasteSelection").disabled = !state.clipboard;
  document.getElementById("btnDeleteSelection").disabled = disabled;
  document.getElementById("btnClearSelection").disabled = disabled;
  const mCopy = document.getElementById("menuCopy");
  const mPaste = document.getElementById("menuPaste");
  const mFlip = document.getElementById("menuFlip");
  const mDel = document.getElementById("menuDeleteSel");
  if (mCopy) mCopy.disabled = disabled;
  if (mPaste) mPaste.disabled = !state.clipboard;
  if (mFlip) mFlip.disabled = state.selectedKeys.size === 0;
  if (mDel) mDel.disabled = disabled;
  updateBalloonControl();
  updateGridUI();
  refreshComparisonControls();
  globalThis.TaikoSidePanels?.refreshSelection();
  globalThis.TaikoRhythmPrinterUI?.refresh();
}

const DEFAULT_ROLL_DENSITY = { easy: 15, normal: 35, hard: 0, oni: 0, ura: 0 };
const DEFAULT_GROOVE_TRIPLE_DENSITY = { easy: 0, normal: 15, hard: 45, oni: 70, ura: 75 };
const DEFAULT_GROOVE_DOUBLE_DENSITY = { easy: 0, normal: 0, hard: 0, oni: 35, ura: 40 };
const DEFAULT_GROOVE_QUAD_DENSITY = { easy: 0, normal: 0, hard: 0, oni: 0, ura: 0 };
const DEFAULT_TRIPLE_COMPLEXITY = { easy: 0, normal: 15, hard: 25, oni: 80, ura: 85 };

function setScenePresetControl(value) {
  const sceneSelect = document.getElementById("scenePresetInput");
  const customInput = document.getElementById("customScenePresetInput");
  if (!sceneSelect || !customInput) return;

  const scene = value === null || value === undefined ? "MARIO" : String(value);
  if ([...sceneSelect.options].some((option) => option.value === scene && scene !== "__custom__")) {
    sceneSelect.value = scene;
    customInput.value = "";
    customInput.classList.add("hidden");
  } else {
    sceneSelect.value = "__custom__";
    customInput.value = scene;
    customInput.classList.remove("hidden");
  }
}

function currentScenePresetValue() {
  const sceneSelect = document.getElementById("scenePresetInput");
  if (sceneSelect?.value === "__custom__") {
    return document.getElementById("customScenePresetInput")?.value.trim()
      || state.data?.overrides?.scene_preset
      || "";
  }
  return sceneSelect?.value || "";
}

function commitScenePreset(value) {
  if (!state.data) return;
  const scene = String(value || "").trim();
  if ((state.data.overrides.scene_preset || "") === scene) return;
  saveUndoPoint("Scene Preset");
  state.data.overrides.scene_preset = scene;
  state.data.chart.scene_preset = scene;
  finishLocalNoteEdit();
  showToast(`Scene preset: ${scene || "Auto"}`);
}

TaikoTomUI.mount("ctrlTomControls","ctrlTom",false,(values)=>{
  const draft=beginChartBuilderDraft();
  if(!draft || draft.applying) { if(!draft) populateChartControls(); return; }
  Object.assign(draft.overrides,values);
  draft.arrangementChanged=true;
  invalidateChartBuilderPreview();
});
TaikoTomUI.mount("secTomControls","secTom",true,()=>{
  document.getElementById("secTomControls").dataset.dirty="1";
});

function populateChartControls(overrideValues = null) {
  if (!state.data || state.importId) return;
  state.previewHighwaySpeed = null;
  const ov = overrideValues || state.data.overrides || {};
  paintQuickMidiRouting(ov);
  TaikoHoriUI.write(ov.hori_overrides || {});
  const diff = document.getElementById("diffSelect").value;
  document.getElementById("lblCtrlCourseName").textContent = diff.toUpperCase();

  const speed = courseHighwayTarget(ov,diff);
  document.getElementById("ctrlHighwaySpeed").value = String(speed);
  document.getElementById("lblCtrlSpeed").textContent = Number(speed).toFixed(0);
  const laneSpeedInp = document.getElementById("laneHighwaySpeed");
  const laneSpeedLbl = document.getElementById("lblLaneSpeed");
  if (laneSpeedInp && laneSpeedLbl) {
    laneSpeedInp.disabled = Boolean(chartBuilderDraft || state.rebuildInFlight);
    laneSpeedInp.value = String(Math.round(Number(speed)));
    laneSpeedLbl.textContent = Number(speed).toFixed(0);
  }

  const big = ov.big_note_threshold ?? 0.88;
  document.getElementById("ctrlBigNote").value = String(TaikoControlUI.display("ctrlBigNote", big));
  document.getElementById("lblCtrlBig").textContent = TaikoControlUI.format("ctrlBigNote", document.getElementById("ctrlBigNote").value);

  const quiet = ov.quiet_guitar_rms_threshold ?? 0.25;
  document.getElementById("ctrlQuietThreshold").value = String(quiet);
  document.getElementById("lblCtrlQuiet").textContent = Number(quiet).toFixed(2);
  document.getElementById("ctrlQuietBehavior").value = ov.quiet_guitar_behavior || "downbeat";

  const diffOv = ov.difficulty_overrides?.[diff] || {};
  document.getElementById("ctrlCourseFollow").value = diffOv.follow_mode || "";
  document.getElementById("ctrlCoursePolicy").value = diffOv.source_policy || "";
  document.getElementById("ctrlHonorSectionSources").checked = diffOv.honor_section_sources !== false;
  syncRhythmSourceChecks("ctrlCourseFollow");

  const densityPct = Math.round((diffOv.density_scale ?? 1.0) * 100);
  document.getElementById("ctrlCourseDensity").value = String(densityPct);
  document.getElementById("lblCtrlDensity").textContent = `${densityPct}%`;

  const varPct = Math.round((diffOv.phrase_variation ?? 0.0) * 100);
  const varInput = document.getElementById("ctrlCourseVariation");
  varInput.value = String(varPct);
  varInput.disabled = diff === "easy" || diff === "normal";
  document.getElementById("btnResetCtrlVariation").disabled = varInput.disabled;
  document.getElementById("lblCtrlVariation").textContent = `${varPct}%`;

  const rollDenRaw = ov.fill_roll_density_by_course?.[diff];
  const rollCapLegacy = ov.fill_rolls_by_course?.[diff] ?? ov.fill_rolls_per_course;
  const rollDenPct = rollDenRaw !== undefined && rollDenRaw !== null
    ? Math.round(rollDenRaw * 100)
    : (rollCapLegacy !== undefined && rollCapLegacy !== null ? Math.min(100, Math.round(rollCapLegacy * 15)) : (DEFAULT_ROLL_DENSITY[diff] ?? 0));
  document.getElementById("ctrlCourseRolls").value = String(rollDenPct);
  document.getElementById("lblCtrlRolls").textContent = `${rollDenPct}%`;
  const breathPct=Math.round(100*(ov.breathing_room_by_course?.[diff]??0));
  document.getElementById("ctrlBreathingRoom").value=String(breathPct);
  document.getElementById("ctrlRecoveryCadence").value=ov.recovery_cadence_by_course?.[diff]||"adaptive";
  document.getElementById("lblCtrlBreath").textContent=breathPct+"%";

  const tripleDenRaw = ov.groove_triple_density_by_course?.[diff];
  const tripleDenPct = tripleDenRaw !== undefined && tripleDenRaw !== null
    ? Math.round(tripleDenRaw * 100)
    : (DEFAULT_GROOVE_TRIPLE_DENSITY[diff] ?? 0);
  document.getElementById("ctrlCourseTriples").value = String(tripleDenPct);
  document.getElementById("lblCtrlTriples").textContent = `${tripleDenPct}%`;

  const doubleDenRaw = ov.groove_double_density_by_course?.[diff];
  const doubleDenPct = doubleDenRaw !== undefined && doubleDenRaw !== null
    ? Math.round(doubleDenRaw * 100)
    : (DEFAULT_GROOVE_DOUBLE_DENSITY[diff] ?? 0);
  const dblInp = document.getElementById("ctrlCourseDoubles");
  const dblLbl = document.getElementById("lblCtrlDoubles");
  if (dblInp && dblLbl) {
    dblInp.value = String(doubleDenPct);
    dblLbl.textContent = `${doubleDenPct}%`;
  }

  const quadDenRaw = ov.groove_quad_density_by_course?.[diff];
  const quadDenPct = quadDenRaw !== undefined && quadDenRaw !== null
    ? Math.round(quadDenRaw * 100)
    : (DEFAULT_GROOVE_QUAD_DENSITY[diff] ?? 0);
  const quadInp = document.getElementById("ctrlCourseQuads");
  const quadLbl = document.getElementById("lblCtrlQuads");
  if (quadInp && quadLbl) {
    quadInp.value = String(quadDenPct);
    quadLbl.textContent = `${quadDenPct}%`;
  }

  const streamPct = Math.round(100 * (ov.groove_stream_density_by_course?.[diff] ??
    (diff === "ura" ? ov.groove_stream_density_by_course?.oni : 0) ?? 0));
  const streamInp = document.getElementById("ctrlCourseStreams");
  streamInp.value = String(streamPct);
  streamInp.disabled = diff === "easy" || diff === "normal";
  document.getElementById("lblCtrlStreams").textContent = `${streamPct}%`;
  const cadenceSel = document.getElementById("ctrlPhraseCadence");
  if (cadenceSel) cadenceSel.value = ov.groove_phrase_cadence || "classic_4bar";
  const snareUpPct = Math.round((ov.snare_upbeat_triple_chance ?? 0.15) * 100);
  const snareUpInp = document.getElementById("ctrlSnareUpbeat");
  const snareUpLbl = document.getElementById("lblCtrlSnareUpbeat");
  if (snareUpInp && snareUpLbl) { snareUpInp.value = String(snareUpPct); snareUpLbl.textContent = `${snareUpPct}%`; }
  const syncPct = Math.round((ov.groove_syncopation_variety ?? 0.25) * 100);
  const syncInp = document.getElementById("ctrlSyncopation");
  const syncLbl = document.getElementById("lblCtrlSyncopation");
  if (syncInp && syncLbl) { syncInp.value = String(syncPct); syncLbl.textContent = `${syncPct}%`; }
  const dkPct = Math.round((ov.groove_don_kat_balance ?? 0.35) * 100);
  const dkInp = document.getElementById("ctrlDonKatBalance");
  const dkLbl = document.getElementById("lblCtrlDonKatBalance");
  if (dkInp && dkLbl) { dkInp.value = String(dkPct); dkLbl.textContent = `${dkPct}%`; }
/* STUDIO_COLOR_CONTROLS_BEGIN */
  if(document.getElementById("ctrlStreamRate"))document.getElementById("ctrlStreamRate").value=String(ov.stream_rate_limit??"auto");
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
  if(document.getElementById("ctrlPatternPockets"))document.getElementById("ctrlPatternPockets").value=String(ov.pattern_pockets_per_bar??1);
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
  {const v=Math.round((ov.source_balloon_share??0)*100);const input=document.getElementById("ctrlSourceBalloonShare"),label=document.getElementById("lblCtrlSourceBalloonShare");if(input&&label){input.value=String(v);label.textContent=v+"%";}}
  {const v=Math.round((ov.isolated_cymbal_ka_ratio??1.0)*100);const input=document.getElementById("ctrlCymbalKa"),label=document.getElementById("lblCtrlCymbalKa");if(input&&label){input.value=String(v);label.textContent=v<0?"Auto":v+"%";}}
  {const v=Math.round((ov.unknown_drum_ka_ratio??0.5)*100);const input=document.getElementById("ctrlUnknownDrumKa"),label=document.getElementById("lblCtrlUnknownDrumKa");if(input&&label){input.value=String(v);label.textContent=v<0?"Auto":v+"%";}}
  {const v=Math.round((ov.audio_found_ka_ratio??-0.05)*100);const input=document.getElementById("ctrlAudioFoundKa"),label=document.getElementById("lblCtrlAudioFoundKa");if(input&&label){input.value=String(v);label.textContent=v<0?"Auto":v+"%";}}
/* STUDIO_COLOR_CONTROLS_END */

  const kusuPct = Math.round((ov.kusudama_density ?? 0.0) * 100);
  const kusuInp = document.getElementById("ctrlKusudamaDensity");
  const kusuLbl = document.getElementById("lblCtrlKusudama");
  if (kusuInp && kusuLbl) {
    kusuInp.value = String(kusuPct);
    kusuLbl.textContent = `${kusuPct}%`;
  }

  setScenePresetControl(ov.scene_preset);

  const compRaw = ov.groove_triple_complexity_by_course?.[diff] ?? ov.groove_triple_complexity;
  const compPct = compRaw !== undefined && compRaw !== null
    ? Math.round(compRaw * 100)
    : (DEFAULT_TRIPLE_COMPLEXITY[diff] ?? 35);
  const compInp = document.getElementById("ctrlTripleComp");
  compInp.value = String(compPct);
  compInp.disabled = diff === "easy";
  document.getElementById("btnResetCtrlTripleComp").disabled = compInp.disabled;
  document.getElementById("lblCtrlTripleComp").textContent = `${compPct}%`;

  document.getElementById("ctrlRhythmPulse").value=String(ov.rhythm_pulse_multiplier??1);
  document.getElementById("ctrlRhythmSpeed").value=ov.rhythm_speed_mode||"auto";
  const burstValue=ov.burst_speed_ceiling??115;
  document.getElementById("ctrlBurstCeiling").value=String(burstValue);
  document.getElementById("lblCtrlBurstCeiling").textContent=burstValue>=120?String(burstValue):"Legacy";
  const maxBpm = Math.round(ov.groove_triple_max_bpm ?? 235);
  document.getElementById("ctrlTripleMaxBpm").value = String(maxBpm);
  document.getElementById("lblCtrlTripleBpm").textContent = String(maxBpm);

  const tStyle = ov.groove_triple_style || "pockets";
  const tStyleSel = document.getElementById("ctrlTripleStyle");
  if (tStyleSel) tStyleSel.value = tStyle;
  const rampPct = Math.round((ov.groove_triple_ramp ?? 0.50) * 100);
  document.getElementById("ctrlTripleRamp").value = String(rampPct);
  document.getElementById("lblCtrlTripleRamp").textContent = `${rampPct}%`;
  const maxHits = Math.round(ov.groove_triple_max_hits ?? 6);
  document.getElementById("ctrlTripleMaxHits").value = String(maxHits);
  document.getElementById("lblCtrlTripleMaxHits").textContent = String(maxHits);

  const secVarPct = Math.round((ov.section_phrase_variety ?? 0.35) * 100);
  document.getElementById("ctrlSectionVariety").value = String(secVarPct);
  document.getElementById("lblCtrlSecVariety").textContent = `${secVarPct}%`;

  const vocMin = ov.vocal_min_strength ?? 0.36;
  document.getElementById("ctrlVocalMin").value = String(TaikoControlUI.display("ctrlVocalMin", vocMin));
  document.getElementById("lblCtrlVocalMin").textContent = TaikoControlUI.format("ctrlVocalMin", document.getElementById("ctrlVocalMin").value);

  const gtrMin = ov.guitar_min_strength ?? 0.58;
  document.getElementById("ctrlGuitarMin").value = String(TaikoControlUI.display("ctrlGuitarMin", gtrMin));
  document.getElementById("lblCtrlGuitarMin").textContent = TaikoControlUI.format("ctrlGuitarMin", document.getElementById("ctrlGuitarMin").value);

  const cymSensPct = Math.round((ov.cymbal_sensitivity ?? 1.0) * 100);
  document.getElementById("ctrlCymbalSens").value = String(cymSensPct);
  document.getElementById("lblCtrlCymbalSens").textContent = `${cymSensPct}%`;
  document.getElementById("ctrlRideMode").value = ov.ride_cymbal_mode || "accents_and_solo";
  document.getElementById("ctrlHihatMode").value = ov.hihat_mode || "legacy";
  TaikoTomUI.write("ctrlTomControls",ov);
  document.getElementById("ctrlEnableBigNotes").checked = ov.enable_big_notes !== false;
  TaikoControlUI.syncBig("ctrlEnableBigNotes","ctrlBigNote","btnResetCtrlBig");
  document.getElementById("ctrlFoldBlasts").checked = false;
  document.getElementById("ctrlDefaultBlendStyle").value = ov.default_blend_style || "simultaneous";
  document.getElementById("ctrlDefaultPhrasingLead").value = ov.default_phrasing_lead || "auto";
  document.getElementById("ctrlSelectivePhraseParts").checked = Boolean(ov.selective_phrase_parts);
}

function applyChartControlsToOverrides(ov) {
  if (!state.data || state.importId || !ov) return;
  const diff = document.getElementById("diffSelect").value;

  if (ov.target_highway_speed === null || ov.target_highway_speed === undefined) {
    ov.target_highway_speed = DEFAULT_HIGHWAY_SPEED;
  }
  ov.big_note_threshold = TaikoControlUI.raw("ctrlBigNote", document.getElementById("ctrlBigNote").value);
  ov.quiet_guitar_rms_threshold = parseFloat(document.getElementById("ctrlQuietThreshold").value);
  ov.quiet_guitar_behavior = document.getElementById("ctrlQuietBehavior").value;

  if (!ov.fill_roll_density_by_course) ov.fill_roll_density_by_course = {};
  ov.fill_roll_density_by_course[diff] = parseFloat(document.getElementById("ctrlCourseRolls").value) / 100.0;
  ov.breathing_room_by_course ||= {};
  ov.breathing_room_by_course[diff]=Number(document.getElementById("ctrlBreathingRoom").value)/100;
  ov.recovery_cadence_by_course||={};
  ov.recovery_cadence_by_course[diff]=document.getElementById("ctrlRecoveryCadence").value||"adaptive";
  if (ov.fill_rolls_by_course && diff in ov.fill_rolls_by_course) {
    delete ov.fill_rolls_by_course[diff];
  }

  if (!ov.groove_triple_density_by_course) ov.groove_triple_density_by_course = {};
  ov.groove_triple_density_by_course[diff] = parseFloat(document.getElementById("ctrlCourseTriples").value) / 100.0;

  if (!ov.groove_double_density_by_course) ov.groove_double_density_by_course = {};
  const dblEl = document.getElementById("ctrlCourseDoubles");
  if (dblEl) ov.groove_double_density_by_course[diff] = parseFloat(dblEl.value) / 100.0;
  if (!ov.groove_quad_density_by_course) ov.groove_quad_density_by_course = {};
  const quadEl = document.getElementById("ctrlCourseQuads");
  if (quadEl) ov.groove_quad_density_by_course[diff] = parseFloat(quadEl.value) / 100.0;
  ov.groove_stream_density_by_course ||= {};
  if (["hard", "oni", "ura"].includes(diff)) {
    ov.groove_stream_density_by_course[diff] = Number(document.getElementById("ctrlCourseStreams").value) / 100;
  }
  ov.groove_phrase_cadence = document.getElementById("ctrlPhraseCadence")?.value || "classic_4bar";
  const snEl = document.getElementById("ctrlSnareUpbeat");
  if (snEl) ov.snare_upbeat_triple_chance = parseFloat(snEl.value) / 100.0;
  const syEl = document.getElementById("ctrlSyncopation");
  if (syEl) ov.groove_syncopation_variety = parseFloat(syEl.value) / 100.0;
  const dkEl = document.getElementById("ctrlDonKatBalance");
  if (dkEl) ov.groove_don_kat_balance = parseFloat(dkEl.value) / 100.0;
/* STUDIO_COLOR_CONTROLS_BEGIN */
  if(document.getElementById("ctrlStreamRate")){const v=document.getElementById("ctrlStreamRate").value;ov.stream_rate_limit=v==="auto"?null:Number(v);}
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
  if(document.getElementById("ctrlPatternPockets"))ov.pattern_pockets_per_bar=Number(document.getElementById("ctrlPatternPockets").value);
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
  if(document.getElementById("ctrlSourceBalloonShare"))ov.source_balloon_share=Number(document.getElementById("ctrlSourceBalloonShare").value)/100;
  if(document.getElementById("ctrlCymbalKa")){const v=Number(document.getElementById("ctrlCymbalKa").value);ov.isolated_cymbal_ka_ratio=v<0?null:v/100;}
  if(document.getElementById("ctrlUnknownDrumKa")){const v=Number(document.getElementById("ctrlUnknownDrumKa").value);ov.unknown_drum_ka_ratio=v<0?null:v/100;}
  if(document.getElementById("ctrlAudioFoundKa")){const v=Number(document.getElementById("ctrlAudioFoundKa").value);ov.audio_found_ka_ratio=v<0?null:v/100;}
/* STUDIO_COLOR_CONTROLS_END */

  const kusuEl = document.getElementById("ctrlKusudamaDensity");
  if (kusuEl) ov.kusudama_density = parseFloat(kusuEl.value) / 100.0;

  if (!ov.groove_triple_complexity_by_course) ov.groove_triple_complexity_by_course = {};
  if (diff !== "easy") {
    ov.groove_triple_complexity_by_course[diff] = parseFloat(document.getElementById("ctrlTripleComp").value) / 100.0;
  }
  ov.rhythm_pulse_multiplier=Number(document.getElementById("ctrlRhythmPulse").value);
  ov.rhythm_speed_mode=document.getElementById("ctrlRhythmSpeed").value;
  const burstValue=Number(document.getElementById("ctrlBurstCeiling").value);
  ov.burst_speed_ceiling=burstValue>=120?burstValue:null;
  ov.groove_triple_max_bpm = parseFloat(document.getElementById("ctrlTripleMaxBpm").value);
  ov.groove_triple_ramp = parseFloat(document.getElementById("ctrlTripleRamp").value) / 100.0;
  ov.groove_triple_max_hits = parseInt(document.getElementById("ctrlTripleMaxHits").value, 10);
  ov.groove_triple_style = document.getElementById("ctrlTripleStyle")?.value || "pockets";
  ov.section_phrase_variety = parseFloat(document.getElementById("ctrlSectionVariety").value) / 100.0;
  ov.vocal_min_strength = TaikoControlUI.raw("ctrlVocalMin", document.getElementById("ctrlVocalMin").value);
  ov.guitar_min_strength = TaikoControlUI.raw("ctrlGuitarMin", document.getElementById("ctrlGuitarMin").value);
  ov.cymbal_sensitivity = parseFloat(document.getElementById("ctrlCymbalSens").value) / 100.0;
  ov.ride_cymbal_mode = document.getElementById("ctrlRideMode").value;
  ov.hihat_mode = document.getElementById("ctrlHihatMode").value;
  Object.assign(ov,TaikoTomUI.read("ctrlTomControls"));
  ov.enable_big_notes = document.getElementById("ctrlEnableBigNotes").checked;
  ov.fold_blasts_to_rolls = false;
  const defBlend = document.getElementById("ctrlDefaultBlendStyle").value;
  ov.default_blend_style = defBlend === "simultaneous" ? null : defBlend;
  const defLead = document.getElementById("ctrlDefaultPhrasingLead").value;
  ov.default_phrasing_lead = defLead === "auto" ? null : defLead;
  ov.selective_phrase_parts = document.getElementById("ctrlSelectivePhraseParts").checked;

  if (!ov.difficulty_overrides) ov.difficulty_overrides = {};
  const existing = ov.difficulty_overrides[diff] || {};
  const followVal = document.getElementById("ctrlCourseFollow").value;
  ov.difficulty_overrides[diff] = {
    ...existing,
    follow_mode: followVal || null,
    source_policy: document.getElementById("ctrlCoursePolicy").value || null,
    honor_section_sources: document.getElementById("ctrlHonorSectionSources").checked,
    density_scale: parseFloat(document.getElementById("ctrlCourseDensity").value) / 100.0,
    phrase_variation: parseFloat(document.getElementById("ctrlCourseVariation").value) / 100.0,
  };
}

function cycleEditorTool(direction) {
  if(state.drag || state.tapArmed || editorBusy || state.rebuildInFlight)return;
  const tools=[...document.querySelectorAll(".tool-palette .tool-btn[data-tool]:not(:disabled)")];
  const current=tools.findIndex(btn=>btn.dataset.tool===state.activeTool);
  if(current<0)return;
  const next=Math.max(0, Math.min(tools.length-1,current+direction));
  if(next!==current)setEditorTool(tools[next].dataset.tool,false);
}
function setEditorTool(value, revealTiming=true) {
  if(value==="grid"&&revealTiming)window.TaikoSidePanels?.open("timing",{automatic:true});
  state.activeTool = value;
  document.querySelectorAll(".tool-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tool === value);
  });
  const canvas = document.getElementById("taikoCanvas");
  if (value === "select") {
    canvas.style.cursor = "default";
  } else if (value === "erase") {
    canvas.style.cursor = "not-allowed";
  } else if (value === "grid") {
    canvas.style.cursor = "ew-resize";
  } else {
    canvas.style.cursor = "crosshair";
  }
  updateBalloonControl();
  updateGridUI();
}

function sanitizeOverridesForClone(overrides) {
  // Identify malformed nested rule references without deleting anything from
  // the accepted overrides. Undo/preview creation must be read-only.
  const nestedRules = new WeakSet();
  for (const sec of overrides?.sections || []) {
    if (sec?.difficulty_rules && typeof sec.difficulty_rules === "object") {
      for (const rule of Object.values(sec.difficulty_rules)) {
        if (rule && typeof rule === "object") nestedRules.add(rule);
      }
    }
  }
  const seen = new WeakSet();
  return JSON.parse(JSON.stringify(overrides || {}, function(k, v) {
    if (k === "difficulty_rules" && nestedRules.has(this)) return undefined;
    if (v && typeof v === "object") {
      if (seen.has(v)) return undefined;
      seen.add(v);
    }
    return v;
  }));
}

function cloneEditState(actionLabel = "Edit") {
  const diff = document.getElementById("diffSelect")?.value || "hard";
  return {
    label: actionLabel,
    activeDifficulty: diff,
    viewTime: getCurrentTimeSec(),
    selectionRange: getOverwriteRange(),
    selectedKeys: [...state.selectedKeys],
    selectedRollKeys: [...state.selectedRollKeys],
    overrides: sanitizeOverridesForClone(state.data?.overrides || {}),
    chartSnapshot: JSON.parse(JSON.stringify(state.data?.chart || null)),
    diagnosticsSnapshot: JSON.parse(JSON.stringify(state.data?.diagnostics || [])),
    selectedSectionIdx: state.selectedSectionIdx,
  };
}

function trimUndoHistory() {
  const limit = Math.max(5, Math.min(100, Math.round(Number(state.maxEditHistory) || 50)));
  while (state.editUndo.length > limit) state.editUndo.shift();
  while (state.editRedo.length > limit) state.editRedo.shift();
}

function saveUndoPoint(actionLabel = "Edit") {
  if (!state.data) return;
  const diff = document.getElementById("diffSelect")?.value?.toUpperCase() || "";
  const fullLabel = diff && !actionLabel.includes("(") ? `${actionLabel} (${diff})` : actionLabel;
  state.editUndo.push(cloneEditState(fullLabel));
  editorDiagnostic("history","Undo checkpoint: "+fullLabel+" @ "+fmtTime(getCurrentTimeSec()));
  trimUndoHistory();
  state.editRedo = [];
  updateUndoButtons();
}

function pushUndoSnapshot(snapshot) {
  if (!snapshot) return;
  state.editUndo.push(snapshot);
  editorDiagnostic("history","Undo checkpoint: "+(snapshot.label||"Edit")+" ("+String(snapshot.activeDifficulty||"").toUpperCase()+") @ "+fmtTime(snapshot.viewTime));
  trimUndoHistory();
  state.editRedo = [];
  updateUndoButtons();
}

function updateUndoButtons() {
  const btnUndo = document.getElementById("btnUndo");
  const btnRedo = document.getElementById("btnRedo");
  const menuUndo = document.getElementById("menuUndo");
  const menuRedo = document.getElementById("menuRedo");
  const statusHint = document.getElementById("menuStatusHint");

  const topUndo = state.editUndo.length > 0 ? state.editUndo[state.editUndo.length - 1] : null;
  const topRedo = state.editRedo.length > 0 ? state.editRedo[state.editRedo.length - 1] : null;

  if (btnUndo) {
    btnUndo.disabled = !topUndo;
    btnUndo.title = topUndo ? `Undo: ${topUndo.label} (Ctrl+Z)` : "Nothing to undo (Ctrl+Z)";
  }
  if (btnRedo) {
    btnRedo.disabled = !topRedo;
    btnRedo.title = topRedo ? `Redo: ${topRedo.label} (Ctrl+Y)` : "Nothing to redo (Ctrl+Y)";
  }
  if (menuUndo) {
    menuUndo.disabled = !topUndo;
    menuUndo.innerHTML = `${topUndo ? `Undo: ${topUndo.label}` : "Undo"} <span class="menu-kbd">Ctrl+Z</span>`;
  }
  if (menuRedo) {
    menuRedo.disabled = !topRedo;
    menuRedo.innerHTML = `${topRedo ? `Redo: ${topRedo.label}` : "Redo"} <span class="menu-kbd">Ctrl+Y</span>`;
  }
  if (statusHint) {
    statusHint.textContent = state.data
      ? `History: ${state.editUndo.length}/${state.maxEditHistory}${topUndo ? ` · Last: ${topUndo.label}` : ""}`
      : "";
  }
}

function restoreEditState(snapshot) {
  if (!state.data || !snapshot) return;
  state.data.overrides = JSON.parse(JSON.stringify(snapshot.overrides || {}));
  if (snapshot.chartSnapshot) {
    state.data.chart = JSON.parse(JSON.stringify(snapshot.chartSnapshot));
  } else if (Array.isArray(snapshot.coursesSnapshot) && state.data.chart) {
    state.data.chart.courses = JSON.parse(JSON.stringify(snapshot.coursesSnapshot));
  }
  if (Array.isArray(snapshot.diagnosticsSnapshot)) state.data.diagnostics = JSON.parse(JSON.stringify(snapshot.diagnosticsSnapshot));
  if (Number.isInteger(snapshot.selectedSectionIdx)) state.selectedSectionIdx = snapshot.selectedSectionIdx;
  setScenePresetControl(state.data.chart?.scene_preset || "");
  document.getElementById("globalOffsetInput").value = state.data.overrides.global_offset_ms ?? 0;
  if (document.getElementById("tapLatencyInput")) document.getElementById("tapLatencyInput").value = state.data.overrides.tap_latency_ms ?? (state.importId ? 0 : -20);
  if (state.data.overrides.preset) {
    const presetSel = document.getElementById("presetSelect");
    if (presetSel) presetSel.value = state.data.overrides.preset;
  }

  refreshSongInfo();
  syncCourseDropdown();
  const diffSel = document.getElementById("diffSelect");
  if (snapshot.activeDifficulty && [...diffSel.options].some((o) => o.value === snapshot.activeDifficulty)) {
    diffSel.value = snapshot.activeDifficulty;
  }

  state.selectedKeys = new Set(snapshot.selectedKeys || []);
  state.selectedRollKeys = new Set(snapshot.selectedRollKeys || []);

  updateTapStatusBadge();
  renderSectionList();
  renderRegions(false);
  renderDiagnostics();
  populateChartControls();
  populateInspector();
  updateSelectionUI();
  refreshEditorAudio();
  updateUndoButtons();

  finishLocalNoteEdit();
  rememberOverwriteRange(snapshot.selectionRange||null,getActiveCourse());
  updateSelectionUI();
}

// Find actual changed measures, independent of which difficulty is currently displayed.
function historyAffected(before, after, preferred) {
  return TaikoEditorCorrectness.historyAffected(before, after, preferred);
}
function navigateHistoryChange(affected, snapshot) {
  state.historyFocus = null;
  if (!affected) return;
  const course = getActiveCourse();
  const first = course?.measures?.find(m => m.measure_idx >= affected.first) || course?.measures?.at(-1);
  if (!first) return;
  const last = [...course.measures].reverse().find(m => m.measure_idx <= affected.last) || first;
  const offset = state.importId ? 0 : (Number(state.data.overrides.global_offset_ms) || 0) / 1000;
  const start = first.start_sec + offset;
  const end = last.end_sec + offset;
  state.historyFocus = {difficulty:course.difficulty, first:first.measure_idx, last:Math.max(first.measure_idx,last.measure_idx),
    until:performance.now()+5000, data:state.data};
  if (wavesurfer?.isPlaying()) wavesurfer.pause();
  // Audio refresh can be asynchronous after a trim undo. Seek once ready.
  const wave = wavesurfer;
  const data = state.data;
  const target = Math.max(0, start);
  state.viewTime = target;
  if (wave && !hasWaveAudio()) wave.once("ready", () => {
    if (wavesurfer === wave && state.data === data) seekToSec(target);
  });
  else seekToSec(target);
}
function applyHistoryStep(source, destination, verb) {
  if (!state.data || !source.length) return;
  const target = source.pop();
  const current = cloneEditState(target.label);
  const affected = historyAffected(current.chartSnapshot, target.chartSnapshot, target.activeDifficulty);
  // Preserve the action's course on both history stacks, even if the user has since switched courses.
  const focus = affected?.difficulty || target.activeDifficulty;
  if (affected && wavesurfer?.isPlaying()) wavesurfer.pause();
  destination.push({...current, activeDifficulty:focus});
  trimUndoHistory();
  restoreEditState({...target, activeDifficulty:focus,
    selectionRange:focus === target.activeDifficulty ? target.selectionRange : null,
    selectedKeys:focus === target.activeDifficulty ? target.selectedKeys : [],
    selectedRollKeys:focus === target.activeDifficulty ? target.selectedRollKeys : []});
  navigateHistoryChange(affected, target);
  showToast(`${verb}: ${target.label}${affected ? " · " + affected.difficulty.toUpperCase() +
    " · bars " + affected.first + "–" + affected.last : ""}`);
}
function undoEdit() {
  if (chartBuilderDraft) return discardChartBuilderDraft();
  if (state.rebuildInFlight || editorBusy) return showToast("Wait for the current operation.");
  applyHistoryStep(state.editUndo, state.editRedo, "Undid");
}
function redoEdit() {
  if (chartBuilderDraft) return showToast("Apply or discard the Chart Rebuilder preview first.");
  if (state.rebuildInFlight || editorBusy) return showToast("Wait for the current operation.");
  applyHistoryStep(state.editRedo, state.editUndo, "Redid");
}

function editKey(measureIndex, numerator, denominator, difficulty = document.getElementById("diffSelect").value) {
  const nRaw = Math.max(0, Math.min(denominator - 1, Math.round(numerator)));
  const divisor = gcd(nRaw, denominator);
  const n = nRaw / divisor;
  const d = denominator / divisor;
  return `${difficulty}:${measureIndex}:p${n}/${d}`;
}

// Match Python's round() behavior (ties to even) when materializing fractions.
function roundToNearestEven(value) {
  const lower = Math.floor(value);
  const fraction = value - lower;
  if (Math.abs(fraction - 0.5) < 1e-9) return lower % 2 === 0 ? lower : lower + 1;
  return Math.round(value);
}

// A chart slot is only the current display representation of a note position.
// When an off-grid edit is rendered on a coarser grid, preserve the original
// active note_edits key so a later move/delete tombstones the real ledger entry.
function resolveRenderedEditIdentity(measureIndex, slotIndex, grid, visibleCode, difficulty = document.getElementById("diffSelect").value) {
  const prefix = `${difficulty}:${measureIndex}:`;
  const edits = state.data?.overrides?.note_edits || {};
  let matchedKey = null;
  let ambiguous = false;

  for (const [key, rawCode] of Object.entries(edits)) {
    if (!key.startsWith(prefix)) continue;
    const code = Number(rawCode);
    if (!Number.isInteger(code) || code === 0) continue;

    const position = key.slice(prefix.length);
    let targetSlot;
    if (position.startsWith("p")) {
      const match = position.match(/^p(\d+)\/(\d+)$/);
      if (!match) continue;
      const numerator = Number(match[1]);
      const denominator = Number(match[2]);
      if (!Number.isInteger(numerator) || !Number.isInteger(denominator) || denominator < 1 || numerator < 0 || numerator >= denominator) continue;
      targetSlot = Math.max(0, Math.min(grid - 1, roundToNearestEven((numerator / denominator) * grid)));
    } else {
      const sourceSlot = Number(position);
      if (!Number.isInteger(sourceSlot) || sourceSlot < 0) continue;
      targetSlot = sourceSlot;
    }

    if (targetSlot !== slotIndex) continue;
    if (code !== visibleCode || matchedKey !== null) {
      ambiguous = true;
      break;
    }
    matchedKey = key;
  }

  if (ambiguous) return { key: null, ambiguous: true };
  return {
    key: matchedKey || editKey(measureIndex, slotIndex, grid, difficulty),
    ambiguous: false,
  };
}

function applyOptimisticNotePatch(patch) {
  const course = getActiveCourse();
  if (!course) return;

  const activeDiff = document.getElementById("diffSelect").value;
  const prefix = `${activeDiff}:`;
  const maxResolution = 4096;
  const editsByMeasure = new Map();

  function gcd(a, b) {
    while (b !== 0) {
      const remainder = a % b;
      a = b;
      b = remainder;
    }
    return Math.abs(a);
  }

  // Parse and canonicalize the complete patch before changing any measure.
  for (const [key, rawCode] of Object.entries(patch)) {
    if (!key.startsWith(prefix)) continue;
    const parts = key.split(":");
    if (parts.length !== 3 || !parts[2].startsWith("p")) continue;

    const mIdx = Number(parts[1]);
    const [rawNumerator, rawDenominator] = parts[2].slice(1).split("/").map(Number);
    const code = Number(rawCode);
    if (
      !Number.isInteger(mIdx) ||
      !Number.isInteger(rawNumerator) ||
      !Number.isInteger(rawDenominator) ||
      rawDenominator < 1 ||
      rawDenominator > maxResolution ||
      rawNumerator < 0 ||
      rawNumerator >= rawDenominator ||
      !Number.isInteger(code) ||
      code < 0 ||
      code > 9
    ) continue;

    const measure = course.measures[mIdx];
    if (!measure || !Array.isArray(measure.notes) || measure.notes.length < 1) continue;

    const divisor = gcd(rawNumerator, rawDenominator) || 1;
    const edit = {
      numerator: rawNumerator / divisor,
      denominator: rawDenominator / divisor,
      code,
    };
    if (!editsByMeasure.has(mIdx)) editsByMeasure.set(mIdx, []);
    editsByMeasure.get(mIdx).push(edit);
  }

  for (const [mIdx, edits] of editsByMeasure) {
    const measure = course.measures[mIdx];
    const baseResolution = measure.notes.length;
    if (!Number.isInteger(baseResolution) || baseResolution < 1) continue;

    // Match the backend's bounded LCM expansion. Deletions do not force a
    // larger grid; active placements do. Existing notes are copied to exact
    // equivalent positions in the expanded array.
    let targetResolution = baseResolution;
    let exceedsLimit = false;
    for (const edit of edits) {
      if (edit.code === 0) continue;
      const factor = edit.denominator / gcd(targetResolution, edit.denominator);
      if (targetResolution > Math.floor(maxResolution / factor)) {
        exceedsLimit = true;
        break;
      }
      targetResolution *= factor;
    }

    if (exceedsLimit) {
      targetResolution = Math.floor(maxResolution / baseResolution) * baseResolution;
    }

    if (targetResolution > baseResolution) {
      const scale = targetResolution / baseResolution;
      const expanded = Array(targetResolution).fill(0);
      for (let slotIdx = 0; slotIdx < baseResolution; slotIdx += 1) {
        expanded[slotIdx * scale] = measure.notes[slotIdx];
      }
      measure.notes = expanded;
    }

    const resolution = measure.notes.length;
    for (const edit of edits) {
      const slotIdx = Math.max(
        0,
        Math.min(
          resolution - 1,
          roundToNearestEven((edit.numerator / edit.denominator) * resolution)
        )
      );
      measure.notes[slotIdx] = edit.code;
    }
  }
}function refreshLocalCourseDiagnostics() {
  if (!state.data?.chart?.courses) return;
  for (const course of state.data.chart.courses) {
    const diagnostic = (state.data.diagnostics || []).find(
      (item) => item.difficulty === course.difficulty
    );
    if (!diagnostic) continue;

    let don = 0;
    let kat = 0;
    let big = 0;
    let rolls = 0;
    let peakNps = 0;
    for (const measure of course.measures || []) {
      let barNotes = 0;
      for (const code of measure.notes || []) {
        if (code === 1 || code === 3) {
          don += 1;
          barNotes += 1;
          if (code === 3) big += 1;
        } else if (code === 2 || code === 4) {
          kat += 1;
          barNotes += 1;
          if (code === 4) big += 1;
        } else if (code === 5 || code === 6) {
          rolls += 1;
        }
      }
      const duration = Math.max(0.05, measure.end_sec - measure.start_sec);
      peakNps = Math.max(peakNps, barNotes / duration);
    }
    const measures = course.measures || [];
    const totalDuration = measures.length
      ? Math.max(0.1, measures[measures.length - 1].end_sec - measures[0].start_sec)
      : 0.1;
    diagnostic.stars = course.level_stars;
    diagnostic.total_notes = don + kat;
    diagnostic.don_count = don;
    diagnostic.kat_count = kat;
    diagnostic.big_count = big;
    diagnostic.roll_count = rolls;
    diagnostic.avg_nps = Number(((don + kat) / totalDuration).toFixed(2));
    diagnostic.peak_nps = Number(peakNps.toFixed(2));
  }
  renderDiagnostics();
}

function finishLocalNoteEdit() {
  // Invalidate any older arrange response so it cannot overwrite the editor state.
  state.editSeq += 1;
  state.pendingRebuild = null;
  refreshLocalCourseDiagnostics();
  populateInspector();
  updateSelectionUI();
  updateUndoButtons();
}
function updateTapStatusBadge() {
  const taps = (state.tapArmed && state.pendingRecordedTaps) || state.data?.overrides?.custom_downbeats || [];
  const badge = document.getElementById("tapStatus");
  if (!badge) return;
  if (taps.length >= 2) {
    const durs = [];
    for (let i = 0; i < taps.length - 1; i++) {
      durs.push(taps[i + 1].time_sec - taps[i].time_sec);
    }
    const lastBpm = durs.length ? (240.0 / durs[durs.length - 1]).toFixed(1) : "--";
    badge.textContent = `Taps: ${taps.length} (Locked | Last ~${lastBpm} BPM)`;
    badge.style.borderColor = "#ffd06b";
  } else {
    badge.textContent = `Taps: ${taps.length} (Auto Grid)`;
    badge.style.borderColor = "#2a303d";
  }
}

function getEditorAudioUrl(stem = "mix") {
  const params = new URLSearchParams();
  const overrides = state.data?.overrides || {};
  if (overrides.trim_end_sec != null && overrides.audio_fade_duration_sec != null) {
    params.set("trim_end_sec", String(overrides.trim_end_sec));
    params.set("global_offset_ms", String(overrides.global_offset_ms || 0));
    params.set("fade_duration_sec", String(overrides.audio_fade_duration_sec));
  }
  let url;
  if (state.importId) {
    url = `/api/imported/${encodeURIComponent(state.importId)}/audio`;
  } else {
    params.set("stem", stem);
    url = `/api/songs/${encodeURIComponent(state.songId)}/audio`;
  }
  const query = params.toString();
  return query ? `${url}?${query}` : url;
}

function refreshEditorAudio() {
  if (!state.data) return;
  const url = getEditorAudioUrl(document.getElementById("stemSelect")?.value || "mix");
  if (url === state.audioUrl) return;
  const timeSec = state.viewTime || 0;
  initWaveSurfer(url);
  if (wavesurfer) wavesurfer.once("ready", () => seekToSec(timeSec));
}

function initWaveSurfer(audioUrl, { resetPosition = false } = {}) {
  resetChartMetronome();
  waveformRegionsReady = false;
  state.lastRegionKey = "";
  if (wavesurfer) {
    wavesurfer.destroy();
  }
  if(resetPosition){
    cancelLaneWheel();
    state.viewTime=0;state.lastPlayTime=0;state.loopSection=false;
    state.hitScreenItems=[];state.rollScreenItems=[];state.measureScreenItems=[];
    HIGHWAY_VISUAL_CLOCK.visualTime=null;
    HIGHWAY_VISUAL_CLOCK.anchorAudioTime=null;
    HIGHWAY_VISUAL_CLOCK.lastRawAudioTime=null;
  }
  state.audioUrl = audioUrl;
  const RegionsCls = window.WaveSurfer.Regions || window.WaveSurfer.RegionsPlugin;
  const TimelineCls = window.WaveSurfer.Timeline || window.WaveSurfer.TimelinePlugin;
  const waveZoomVal = Number(document.getElementById("waveZoom")?.value || "0");

  regionsPlugin = RegionsCls.create();
  wavesurfer = WaveSurfer.create({
    container: "#waveform",
    waveColor: "#485468",
    progressColor: "#2ca8e8",
    cursorColor: "#3ddc84",
    height: 92,
    normalize: true,
    minPxPerSec: waveZoomVal,
    dragToSeek: true,
    autoScroll: true,
    autoCenter: false,
    hideScrollbar: false,
    url: audioUrl,
    plugins: [
      regionsPlugin,
      TimelineCls.create({
        height: 20,
        style: { fontSize: "11px", color: "#8b95a8" },
      }),
    ],
  });

  wavesurfer.on("error", (err) => {
    const msg = `Audio waveform error: ${err?.message || err || "Failed to decode audio"}`;
    showToast(msg);
    fetch("/api/client-log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level: "error", message: msg }),
    }).catch(() => {});
  });

  const activeWave = wavesurfer;
  wavesurfer.on("ready", () => {
    if (wavesurfer !== activeWave) return;
    waveformRegionsReady = true;
    if(resetPosition)seekToSec(state.viewTime||0);
    wavesurfer.setVolume(parseFloat(document.getElementById("musicVol").value || "0.30"));
    const scroll = document.getElementById("laneScroll");
    if (scroll) {
      scroll.max = String(wavesurfer.getDuration() || 1);
      scroll.value = String(wavesurfer.getCurrentTime() || 0);
    }
    renderRegions(true);
  });

  wavesurfer.on("timeupdate", (t) => {
    if(wavesurfer!==activeWave||!waveformRegionsReady)return;
    state.viewTime = t;
  });

  wavesurfer.on("interaction", (t) => {
    if(wavesurfer!==activeWave||!waveformRegionsReady)return;
    resetChartMetronome();
    state.viewTime = t;
  });
  wavesurfer.on("seeking", resetChartMetronome);
  wavesurfer.on("pause", resetChartMetronome);
  wavesurfer.on("finish", resetChartMetronome);

  regionsPlugin.on("region-clicked", (region, e) => {
    if (chartBuilderDraft) {
      // Preview transport is read-only: do not select or edit any section.
      if (e?.shiftKey) {
        e.stopPropagation();
        seekToSec(region.start);
      } else if (Number.isFinite(e?.clientX)) {
        const rect=wavesurfer?.getWrapper?.()?.getBoundingClientRect();
        const duration=wavesurfer?.getDuration?.();
        if (rect?.width>0 && duration>0) {
          e.stopPropagation();
          seekToSec((e.clientX-rect.left)/rect.width*duration);
        }
      }
      return;
    }
    if (region.id.startsWith("sec-")) {
      const idx = parseInt(region.id.replace("sec-", ""), 10);
      if (!Number.isNaN(idx)) {
        selectSection(idx);
        if (e && e.shiftKey) {
          e.stopPropagation();
          seekToSec(region.start);
        }
      }
    } else if (region.id.startsWith("tap-")) {
      if (e && e.shiftKey) {
        e.stopPropagation();
        seekToSec(region.start);
      }
    }
  });

  regionsPlugin.on("region-double-clicked", (region, e) => {
    if (chartBuilderDraft) return;
    if (region.id.startsWith("tap-")) {
      e.stopPropagation();
      const idx = parseInt(region.id.replace("tap-", ""), 10);
      if (!Number.isNaN(idx) && state.data?.overrides?.custom_downbeats) {
        const next = state.data.overrides.custom_downbeats.filter((_, i) => i !== idx);
        deriveTimingGrid({custom_downbeats:next,barline_times:[]}, "Delete Downbeat").then(ok => {
          if (ok) showToast("Deleted tapped downbeat (notes locked).");
        });
      }
    }
  });

  regionsPlugin.on("region-updated", (region) => {
    if (chartBuilderDraft) { renderRegions(true); return; }
    if (region.id.startsWith("sec-")) {
      const idx = parseInt(region.id.replace("sec-", ""), 10);
      const secs = state.data?.overrides?.sections || [];
      if (!Number.isNaN(idx) && secs[idx]) {
        saveUndoPoint("Resize Section");
        const offsetDelta = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000.0;
        const rawStart = Math.max(0.0, region.start - offsetDelta);
        const rawEnd = Math.max(rawStart + 0.25, region.end - offsetDelta);
        const minStart = idx > 0 ? secs[idx - 1].start_sec + 0.25 : 0.0;
        const maxEnd = idx + 1 < secs.length ? secs[idx + 1].end_sec - 0.25 : getChartDuration();
        let newStart = snapTimeToBarline(rawStart, minStart, rawEnd - 0.25);
        let newEnd = snapTimeToBarline(rawEnd, newStart + 0.25, maxEnd || rawEnd + 10);
        if (idx === 0) newStart = 0.0;
        secs[idx].start_sec = Number(newStart.toFixed(3));
        secs[idx].end_sec = Number(newEnd.toFixed(3));
        if (idx > 0) secs[idx - 1].end_sec = secs[idx].start_sec;
        if (idx + 1 < secs.length) secs[idx + 1].start_sec = secs[idx].end_sec;
        state.lastRegionKey = "";
        renderSectionList();
        renderRegions(true);
        if (idx === state.selectedSectionIdx) populateInspector();
        finishLocalNoteEdit();
      }
    } else if (region.id.startsWith("tap-")) {
      const idx = parseInt(region.id.replace("tap-", ""), 10);
      const taps = state.data?.overrides?.custom_downbeats || [];
      if (!Number.isNaN(idx) && taps[idx]) {
        const next = structuredClone(taps);
        next[idx].time_sec = Number(region.start.toFixed(4));
        next.sort((a, b) => a.time_sec - b.time_sec);
        deriveTimingGrid({custom_downbeats:next,barline_times:[]}, "Move Downbeat").then(() => renderRegions(true));
      }
    }
  });
}

function renderRegions(force = false) {
  if (!regionsPlugin || !state.data || !waveformRegionsReady || !hasWaveAudio()) return;
  const secs = state.data.overrides.sections || [];
  const taps = (state.tapArmed && state.pendingRecordedTaps) || state.data.overrides.custom_downbeats || [];
  const offsetDelta = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000.0;
  const sectionLimit = getSectionTrimLimitSec() + offsetDelta;
  const sig = JSON.stringify({
    secs: secs.map(sec => [sec.start_sec, sec.end_sec, sec.label]),
    taps: taps.map(tp => tp.time_sec), offsetDelta, sectionLimit, readOnly: Boolean(chartBuilderDraft)
  });
  if (!force && sig === state.lastRegionKey) return;
  state.lastRegionKey = sig;

  regionsPlugin.clearRegions();
  secs.forEach((sec, idx) => {
    const rStart = idx === 0 ? 0.0 : Math.max(0.0, sec.start_sec + offsetDelta);
    if (rStart >= sectionLimit) return;
    const rEnd = Math.min(sectionLimit, Math.max(rStart + 0.1, sec.end_sec + offsetDelta));
    if (rEnd <= rStart) return;
    regionsPlugin.addRegion({
      id: `sec-${idx}`,
      start: rStart,
      end: rEnd,
      color: REGION_PALETTE[idx % REGION_PALETTE.length],
      content: sec.label || `Part ${idx + 1}`,
      drag: false,
      resize: !chartBuilderDraft,
    });
  });

  taps.forEach((tp, idx) => {
    regionsPlugin.addRegion({
      id: `tap-${idx}`,
      start: tp.time_sec,
      color: "rgba(255, 208, 107, 0.95)",
      drag: !chartBuilderDraft,
      resize: false,
    });
  });
}

function effectiveSectionSource(sec, diff) {
  const ov = state.data?.overrides || {};
  const rule = sec.difficulty_rules?.[diff] || sec;
  const course = ov.difficulty_overrides?.[diff] || {};
  if (course.honor_section_sources !== false && ["strict","preferred"].includes(rule.source_policy) && rule.follow_mode !== "auto") {
    return {...rule, source_policy:rule.source_policy};
  }
  if (["strict","preferred"].includes(course.source_policy) && course.follow_mode && course.follow_mode !== "auto") {
    return {...rule, follow_mode:course.follow_mode, source_policy:null, inherited:true};
  }
  return rule;
}

function formatSectionBadge(sec, diff = document.getElementById("diffSelect").value) {
  const rule = effectiveSectionSource(sec, diff);
  const labels = {
    auto: "Automatic", drums: "Drums", vocals: "Vocals", guitar: "Instruments",
    drums_vocals: "Drums + vocals", hybrid: "Drums + inst.",
    vocals_guitar: "Vocals + inst.", all_balanced: "All sources", chaos_roll: "Chaos rolls",
  };
  const source = labels[rule.follow_mode || "auto"] || "Custom sources";
  const policy = {strict:"Strict", preferred:"Preferred", automatic:"Automatic"}[rule.source_policy];
  const scope = rule.inherited ? "Inherited" : (rule.follow_mode === "auto" ? "Default" : (sec.difficulty_rules?.[diff] ? "Custom" : "Section"));
  const blend = {alt_2bar:"2-bar alternation", alt_4bar:"4-bar alternation", adaptive:"Adaptive blend"}[rule.blend_style];
  return [source, scope, policy, blend].filter(Boolean).join(" · ");
}

function renderSectionList() {
  const container = document.getElementById("sectionList");
  const previousScroll = container.scrollTop;
  const keepFocus = container.contains(document.activeElement);
  container.innerHTML = "";
  const secs = state.data?.overrides?.sections || [];
  const sectionLimit = getSectionTrimLimitSec();
  const visibleIndices = secs
    .map((sec, idx) => ({ sec, idx }))
    .filter(({ sec }) => sec.start_sec < sectionLimit && Math.min(sec.end_sec, sectionLimit) > sec.start_sec)
    .map(({ idx }) => idx);
  if (visibleIndices.length && !visibleIndices.includes(state.selectedSectionIdx)) {
    state.selectedSectionIdx = visibleIndices[visibleIndices.length - 1];
  }
  secs.forEach((sec, idx) => {
    if (sec.start_sec >= sectionLimit) return;
    const visibleEnd = Math.min(sec.end_sec, sectionLimit);
    if (visibleEnd <= sec.start_sec) return;
    const div = document.createElement("div");
    div.className = "section-item" + (idx === state.selectedSectionIdx ? " active" : "");
    div.innerHTML = `
      <div>
        <div><strong class="section-display-name"></strong></div>
        <div class="sec-meta">${fmtTime(sec.start_sec)} – ${fmtTime(visibleEnd)}</div>
      </div>
      <span class="section-source-summary"></span>
    `;
    div.querySelector(".section-display-name").textContent = sec.label || `Part ${idx + 1}`;
    const sourceSummary = div.querySelector(".section-source-summary");
    sourceSummary.textContent = formatSectionBadge(sec);
    sourceSummary.title = (state.data?.chart?.courses || []).map(c =>
      `${COURSE_LABELS[c.difficulty] || c.difficulty}: ${formatSectionBadge(sec, c.difficulty)}`
    ).join("\n");
    div.tabIndex = 0;
    div.setAttribute("role", "button");
    div.setAttribute("aria-current", idx === state.selectedSectionIdx ? "true" : "false");
    div.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        div.click();
      }
    });
    div.onclick = () => {
      selectSection(idx);
      seekToSec(sec.start_sec);
    };
    container.appendChild(div);
  });
  container.scrollTop = previousScroll;
  if (keepFocus) container.querySelector(".section-item.active")?.focus({preventScroll:true});
  refreshTailTrimControls();
}

function selectSection(idx) {
  openSelectionAdjustments();
  state.selectedSectionIdx = idx;
  renderSectionList();
  populateInspector();
  updateSelectionUI();
  scheduleEditorSliderSessionSave();
}

function snapTimeToBarline(timeSec, minSec, maxSec) {
  const clamped = Math.max(minSec, Math.min(maxSec, timeSec));
  const snapOn = document.getElementById("chkSnapSections")?.checked;
  if (!snapOn) {
    return clamped;
  }
  const course = getActiveCourse();
  const barlines = getBaseBarlinesForCourse(course);
  const candidates = barlines.filter((t) => t > minSec + 0.05 && t < maxSec - 0.05);
  if (candidates.length === 0) return clamped;
  let best = candidates[0];
  let bestDist = Math.abs(best - timeSec);
  for (const t of candidates) {
    const d = Math.abs(t - timeSec);
    if (d < bestDist) {
      best = t;
      bestDist = d;
    }
  }
  return bestDist <= 2.0 ? best : clamped;
}

function carveSectionRange(startSec, endSec, label) {
  if (!state.data) return false;
  const secs = state.data.overrides.sections || [];
  const s = Number(startSec.toFixed(3));
  const e = Number(endSec.toFixed(3));
  if (e - s < 0.25) {
    showToast("Selected range is too short for a section.");
    return false;
  }

  const nextSecs = [];
  let insertedIdx = -1;
  for (const sec of secs) {
    if (sec.end_sec <= s + 0.05 || sec.start_sec >= e - 0.05) {
      nextSecs.push({ ...sec });
      continue;
    }
    if (sec.start_sec < s - 0.05) {
      nextSecs.push({ ...sec, end_sec: s });
    }
    if (insertedIdx < 0) {
      insertedIdx = nextSecs.length;
      nextSecs.push({
        ...sec,
        start_sec: s,
        end_sec: e,
        label: label || `Section ${secs.length + 1}`,
      });
    }
    if (sec.end_sec > e + 0.05) {
      nextSecs.push({
        ...sec,
        start_sec: e,
        label: `${sec.label || "Part"} (cont.)`,
      });
    }
  }

  if (insertedIdx < 0) {
    insertedIdx = nextSecs.length;
    nextSecs.push({
      start_sec: s,
      end_sec: e,
      label: label || `Section ${nextSecs.length + 1}`,
      follow_mode: "auto",
    });
  }

  nextSecs.sort((a, b) => a.start_sec - b.start_sec);
  for (let i = 0; i < nextSecs.length - 1; i++) {
    nextSecs[i].end_sec = nextSecs[i + 1].start_sec;
  }
  state.data.overrides.sections = nextSecs.filter((sec) => sec.end_sec - sec.start_sec >= 0.05);
  const finalIdx = state.data.overrides.sections.findIndex(
    (sec) => Math.abs(sec.start_sec - s) < 0.02
  );
  selectSection(finalIdx >= 0 ? finalIdx : 0);
  renderRegions(true);
  finishLocalNoteEdit();
  return true;
}

function splitSectionAtPlayhead() {
  if (!state.data) return;
  saveUndoPoint("Split Section");
  const offsetDelta = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000.0;
  const rawT = getCurrentTimeSec() - offsetDelta;
  const secs = state.data.overrides.sections || [];
  const idx = secs.findIndex((s) => rawT >= s.start_sec && rawT <= s.end_sec);
  if (idx < 0) {
    showToast("Move playhead inside a section to split it.");
    return;
  }
  const orig = secs[idx];
  const snapped = snapTimeToBarline(rawT, orig.start_sec + 0.15, orig.end_sec - 0.15);
  if (snapped <= orig.start_sec + 0.15 || snapped >= orig.end_sec - 0.15) {
    showToast("Section is too short at the playhead to split.");
    return;
  }
  const t = Number(snapped.toFixed(3));
  const right = { ...orig, start_sec: t, label: `${orig.label || "Part"} (B)` };
  orig.end_sec = t;
  secs.splice(idx + 1, 0, right);
  selectSection(idx + 1);
  renderRegions(true);
  finishLocalNoteEdit();
  showToast(`Split section cleanly at barline ${fmtTime(t)}`);
}

function createSectionFromSelection() {
  if (!state.data || !hasSelection()) {
    showToast("Select notes or rolls on the lane first.");
    return;
  }
  const course = getActiveCourse();
  if (!course || !course.measures.length) return;
  const { notes, rolls } = computeFlattenedEvents(course);
  const indices = [];
  for (const n of notes) {
    if (state.selectedKeys.has(n.key)) indices.push(n.mIdx);
  }
  for (const r of rolls) {
    if (state.selectedRollKeys.has(r.startKey)) {
      indices.push(r.mIdx, r.endMIdx);
    }
  }
  if (!indices.length) return;
  const minIdx = Math.min(...indices);
  const maxIdx = Math.max(...indices);
  saveUndoPoint("Section from Selection");
  const barlines = getBaseBarlinesForCourse(course);
  const startSec = barlines[minIdx];
  const endSec = barlines[maxIdx + 1];
  if (carveSectionRange(startSec, endSec, `Bars #${minIdx}-#${maxIdx}`)) {
    showToast(`Created section for bars #${minIdx}–#${maxIdx}`);
  }
}

function straightenSelectedSectionBpm() {
  if (!state.data) return;
  const secs = state.data.overrides.sections || [];
  const sec = secs[state.selectedSectionIdx];
  const course = getActiveCourse();
  if (!sec || !course || !course.measures.length) return;

  const barlines = getBaseBarlinesForCourse(course);
  const matching = course.measures.filter((m, idx) => {
    const mid = 0.5 * (barlines[idx] + barlines[idx + 1]);
    return mid >= sec.start_sec && mid < sec.end_sec;
  });
  if (matching.length < 2) {
    showToast("Need at least 2 bars inside the section to straighten BPM.");
    return;
  }

  const firstIdx = matching[0].measure_idx;
  const lastIdx = matching[matching.length - 1].measure_idx;
  const spanStart = barlines[firstIdx];
  const spanEnd = barlines[lastIdx + 1];
  const totalSpan = spanEnd - spanStart;

  const weights = [];
  let totalWeight = 0.0;
  for (let i = firstIdx; i <= lastIdx; i++) {
    const m = course.measures[i];
    const w = m.numerator / m.denominator;
    weights.push(w);
    totalWeight += w;
  }

  let acc = 0.0;
  for (let offset = 0; offset < weights.length - 1; offset++) {
    acc += weights[offset];
    barlines[firstIdx + 1 + offset] = Number(
      (spanStart + (acc / totalWeight) * totalSpan).toFixed(4)
    );
  }
  if (!applyTimingBarlines(barlines, "Straighten Section Timing")) return;
  const avgBpm = ((240.0 * totalWeight) / totalSpan).toFixed(1);
  showToast(`Straightened ${matching.length} bars to ${avgBpm} BPM (notes locked)`);
}

function syncSourceCheckboxesFromFollow(mode) {
  const d = document.getElementById("secSrcDrums");
  const v = document.getElementById("secSrcVocals");
  const g = document.getElementById("secSrcGuitar");
  const map = {
    drums: [true, false, false],
    vocals: [false, true, false],
    guitar: [false, false, true],
    drums_vocals: [true, true, false],
    hybrid: [true, false, true],
    vocals_guitar: [false, true, true],
    all_balanced: [true, true, true],
  };
  const [bd, bv, bg] = map[mode] || [false, false, false];
  d.checked = bd;
  v.checked = bv;
  g.checked = bg;
}

function followModeFromSourceCheckboxes() {
  const bd = document.getElementById("secSrcDrums").checked;
  const bv = document.getElementById("secSrcVocals").checked;
  const bg = document.getElementById("secSrcGuitar").checked;
  if (bd && bv && bg) return "all_balanced";
  if (bd && bv) return "drums_vocals";
  if (bd && bg) return "hybrid";
  if (bv && bg) return "vocals_guitar";
  if (bd) return "drums";
  if (bv) return "vocals";
  if (bg) return "guitar";
  return "auto";
}

function sectionProfileDisplay(key,modified=false){
  const select=document.getElementById("secProfileSelect"),badge=document.getElementById("secProfileStatus");
  select.dataset.loadedProfile=key||"";select.dataset.modified=modified?"1":"0";
  if(key&&!Array.from(select.options).some(o=>o.value===key))select.add(new Option(TaikoProfiles.title(key)+" (saved)",key));
  select.value=key||"";
  badge.hidden=!key;badge.dataset.modified=String(modified);badge.textContent=modified?"Modified":"Loaded";
  badge.title=key?TaikoProfiles.title(key)+(modified?" — settings adjusted":" — profile settings loaded"):"";
  renderProfileDetails("secProfileSelect","secProfileDetails");
}
function sectionProfileMetadata(){
  const select=document.getElementById("secProfileSelect");
  return {profile_key:select.dataset.loadedProfile||null,profile_modified:select.dataset.modified==="1"};
}
function markSectionProfileModified(){
  const select=document.getElementById("secProfileSelect");
  if(select.dataset.loadedProfile){
    select.dataset.modified="1";
    const badge=document.getElementById("secProfileStatus");badge.textContent="Modified";badge.dataset.modified="true";
    badge.title="Loaded profile with local adjustments";
  }
}
for(const event of ["input","change"])document.getElementById("inspectorBody").addEventListener(event,e=>{
  if(e.target.matches("input,select")&&e.target.id!=="secLabel")markSectionProfileModified();
});
function populateInspector() {
  const secs = state.data?.overrides?.sections || [];
  const sec = secs[state.selectedSectionIdx];
  const applySpeedBtn = document.getElementById("btnApplySectionSpeed");
  if (applySpeedBtn) {
    applySpeedBtn.disabled = !sec || Boolean(state.importId);
    applySpeedBtn.title = state.importId
      ? "Speed-only edits are not yet supported for imported TJA charts."
      : "Apply only this section's highway speed. Existing notes and other section settings are left unchanged.";
  }
  populateSectionMidiRouting();
  if (!sec) {sectionProfileDisplay(null);return;}
  const diff = document.getElementById("diffSelect").value;
  const diffRule = sec.difficulty_rules?.[diff] || null;
  const scopeLbl = document.getElementById("lblSecCourseScope");
  if (scopeLbl) {
    scopeLbl.textContent = diffRule ? `${diff.toUpperCase()} CUSTOM` : "ALL / DEFAULT";
  }
  const activeRule = diffRule || sec;
  sectionProfileDisplay(activeRule.profile_key,activeRule.profile_modified);
  TaikoTomUI.write("secTomControls",activeRule);
  document.getElementById("secTomControls").dataset.dirty="0";

  const visibleEnd = Math.min(sec.end_sec, getSectionTrimLimitSec());
  const clippedNote = visibleEnd < sec.end_sec ? ` (trimmed from ${fmtTime(sec.end_sec)})` : "";
  document.getElementById("secRangeBadge").textContent =
    `${fmtTime(sec.start_sec)} - ${fmtTime(visibleEnd)}${clippedNote}`;
  document.getElementById("secLabel").value = sec.label || "";
  document.getElementById("sectionInspectorScope").textContent = `${sec.label || "Section"} · ${COURSE_LABELS[diff] || diff}`;
  const sourceRule = effectiveSectionSource(sec, diff);
  document.getElementById("secFollow").dataset.sourceDirty = "0";
  document.getElementById("secSourcePolicy").value = sourceRule.source_policy || "";
  document.getElementById("secFollow").value = sourceRule.follow_mode || "auto";
  syncSourceCheckboxesFromFollow(sourceRule.follow_mode || "auto");
  if (scopeLbl && sourceRule.inherited) scopeLbl.textContent = `${diff.toUpperCase()} INHERITED`;
  document.getElementById("secShiftMs").value = sec.offset_shift_ms || 0;
  document.getElementById("secBpm").value = sec.bpm || "";
  document.getElementById("secBpmMult").value = String(sec.bpm_multiplier || 1);
  document.getElementById("secMeter").value = (activeRule.free_timing || sec.free_timing) ? "free" : (sec.numerator && sec.denominator ? `${sec.numerator}/${sec.denominator}` : "auto");
  document.getElementById("secDrumSens").value = activeRule.drum_sensitivity || 1.0;
  document.getElementById("lblDrumSens").textContent = `${Number(activeRule.drum_sensitivity || 1.0).toFixed(2)}x`;
  const vocalSensitivityInput = document.getElementById("secVocalSens");
  const vocalSensitivityLabel = document.getElementById("lblVocalSens");
  if (vocalSensitivityInput) vocalSensitivityInput.value = activeRule.vocal_sensitivity || 1.0;
  if (vocalSensitivityLabel) vocalSensitivityLabel.textContent = Number(activeRule.vocal_sensitivity || 1.0).toFixed(2);
  document.getElementById("secMaxNps").value = activeRule.max_nps || "";
  document.getElementById("secBigNotes").checked = activeRule.enable_big_notes !== false;
  TaikoControlUI.syncBig("secBigNotes","secBigNoteThresh");
  document.getElementById("secFoldRolls").checked = false;
  const blendEl = document.getElementById("secBlendStyle");
  const leadEl = document.getElementById("secPhrasingLead");
  if (blendEl && leadEl) {
    blendEl.value = activeRule.blend_style || "simultaneous";
    leadEl.value = activeRule.phrasing_lead || "auto";
    leadEl.disabled = blendEl.value === "simultaneous";
  }
  const secTStyle = document.getElementById("secTripleStyle");
  if (secTStyle) {
    secTStyle.value = activeRule.groove_triple_style || "";
  }
  const secCad = document.getElementById("secPhraseCadence");
  if (secCad) {
    secCad.value = activeRule.groove_phrase_cadence || "";
  }
  const secTDen = document.getElementById("secTripleDensity");
  const lblSecT = document.getElementById("lblSecTriples");
  if (secTDen && lblSecT) {
    const hasT = activeRule.groove_triple_density !== null && activeRule.groove_triple_density !== undefined;
    secTDen.value = hasT ? String(Math.round(activeRule.groove_triple_density * 100)) : "-5";
    lblSecT.textContent = hasT ? `${Math.round(activeRule.groove_triple_density * 100)}%` : "Auto";
  }
  const secDDen = document.getElementById("secDoubleDensity");
  const lblSecD = document.getElementById("lblSecDoubles");
  if (secDDen && lblSecD) {
    const hasD = activeRule.groove_double_density !== null && activeRule.groove_double_density !== undefined;
    secDDen.value = hasD ? String(Math.round(activeRule.groove_double_density * 100)) : "-5";
    lblSecD.textContent = hasD ? `${Math.round(activeRule.groove_double_density * 100)}%` : "Auto";
  }

  const sMult = Number(activeRule.scroll_multiplier ?? 1.0);
  const elMult = document.getElementById("secScrollMult");
  if (elMult) {
    elMult.value = sMult.toFixed(2);
    document.getElementById("lblSecScrollMult").textContent = `${sMult.toFixed(2)}x`;
  }
  const sDens = Math.round((activeRule.density_scale ?? 1.0) * 100);
  const elDens = document.getElementById("secDensityScale");
  if (elDens) {
    elDens.value = String(sDens);
    document.getElementById("lblSecDensityScale").textContent = `${sDens}%`;
  }
  const setAutoRange = (inpId, lblId, val, unsetVal, fmtFn) => {
    const inp = document.getElementById(inpId);
    const lbl = document.getElementById(lblId);
    if (!inp || !lbl) return;
    if (val === null || val === undefined) {
      inp.value = String(unsetVal);
      lbl.textContent = "Auto";
    } else {
      inp.value = String(TaikoControlUI.display(inpId, val));
      lbl.textContent = fmtFn(TaikoControlUI.isReversed(inpId) ? inp.value : val);
    }
  };
  setAutoRange("secFillRollDensity", "lblSecRollDen", activeRule.fill_roll_density !== null && activeRule.fill_roll_density !== undefined ? Math.round(activeRule.fill_roll_density * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secBreathingRoom","lblSecBreath",activeRule.breathing_room==null?null:Math.round(activeRule.breathing_room*100),-5,v=>v+"%");
  document.getElementById("secRecoveryCadence").value=activeRule.recovery_cadence||"";
  setAutoRange("secKusudamaDensity", "lblSecKusuDen", activeRule.kusudama_density !== null && activeRule.kusudama_density !== undefined ? Math.round(activeRule.kusudama_density * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secBigNoteThresh", "lblSecBigThresh", activeRule.big_note_threshold, 0.58, (v) => TaikoControlUI.format("secBigNoteThresh", v));
  setAutoRange("secVocalMin", "lblSecVocalMin", activeRule.vocal_min_strength, 0.12, (v) => TaikoControlUI.format("secVocalMin", v));
  setAutoRange("secGuitarMin", "lblSecGuitarMin", activeRule.guitar_min_strength, 0.17, (v) => TaikoControlUI.format("secGuitarMin", v));
  setAutoRange("secCymbalSens", "lblSecCymSens", activeRule.cymbal_sensitivity !== null && activeRule.cymbal_sensitivity !== undefined ? Math.round(activeRule.cymbal_sensitivity * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secQuietThresh", "lblSecQuietThresh", activeRule.quiet_guitar_rms_threshold, 0.05, (v) => Number(v).toFixed(2));
  setAutoRange("secStreamDensity","lblSecStreams",activeRule.groove_stream_density==null?null:Math.round(activeRule.groove_stream_density*100),-5,v=>v+"%");
  setAutoRange("secBalloonShare","lblSecBalloonShare",activeRule.source_balloon_share==null?null:Math.round(activeRule.source_balloon_share*100),-5,v=>v+"%");
  document.getElementById("secPatternPockets").value=activeRule.pattern_pockets_per_bar??"";
  document.getElementById("secStreamRate").value=activeRule.stream_rate_limit??"";
  setAutoRange("secQuadDensity", "lblSecQuads", activeRule.groove_quad_density !== null && activeRule.groove_quad_density !== undefined ? Math.round(activeRule.groove_quad_density * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secSnareUpbeat", "lblSecSnareUpbeat", activeRule.snare_upbeat_triple_chance !== null && activeRule.snare_upbeat_triple_chance !== undefined ? Math.round(activeRule.snare_upbeat_triple_chance * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secSyncopation", "lblSecSyncopation", activeRule.groove_syncopation_variety !== null && activeRule.groove_syncopation_variety !== undefined ? Math.round(activeRule.groove_syncopation_variety * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secDonKatBalance", "lblSecDonKatBalance", activeRule.groove_don_kat_balance !== null && activeRule.groove_don_kat_balance !== undefined ? Math.round(activeRule.groove_don_kat_balance * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secTripleComp", "lblSecTripleComp", activeRule.groove_triple_complexity !== null && activeRule.groove_triple_complexity !== undefined ? Math.round(activeRule.groove_triple_complexity * 100) : null, -5, (v) => `${v}%`);
  setAutoRange("secTripleMaxHits", "lblSecTripleMaxHits", activeRule.groove_triple_max_hits, 3, (v) => String(Math.round(v)));
  setAutoRange("secTripleMaxBpm", "lblSecTripleMaxBpm", activeRule.groove_triple_max_bpm, 115, (v) => String(Math.round(v)));
  document.getElementById("secRhythmPulse").value=activeRule.rhythm_pulse_multiplier==null?"":String(activeRule.rhythm_pulse_multiplier);
  document.getElementById("secRhythmSpeed").value=activeRule.rhythm_speed_mode||"";
  setAutoRange("secBurstCeiling","lblSecBurstCeiling",activeRule.burst_speed_ceiling,115,v=>String(v));

  const rideEl = document.getElementById("secRideMode");
  if (rideEl) rideEl.value = activeRule.ride_cymbal_mode || "";
  const quietEl = document.getElementById("secQuietBehavior");
  if (quietEl) quietEl.value = activeRule.quiet_guitar_behavior || "";
  const invEl = document.getElementById("secInvertColors");
  if (invEl) invEl.checked = Boolean(activeRule.invert_colors);
  const gogoEl = document.getElementById("secGogoTime");
  if (gogoEl) gogoEl.checked = Boolean(activeRule.gogo_time);
  const barEl = document.getElementById("secBarlineOff");
  if (barEl) barEl.checked = Boolean(activeRule.barline_off);
}

document.getElementById("btnStageSectionProfile").addEventListener("click", () => {
  const sec = state.data?.overrides?.sections?.[state.selectedSectionIdx];
  if (!sec || state.importId || chartBuilderDraft || state.rebuildInFlight) return;
  const key = document.getElementById("secProfileSelect").value;
  const profile = selectedProfile(key);
  if (!key || !profile) return showToast("Select a section profile first.");
  const diff = document.getElementById("diffSelect").value;
  let routing,adjustment;
  const arr=state.data?.overrides?.source_arrangement;
  const studio=TaikoProfiles.studioRecipe(key,cachedProfileInfo,profile);
  try{
    if(studio){
      if(!arr)throw Error("Use a source-guided chart (Auto Builder or Quick Rebuilder) before loading this section profile.");
      if(document.getElementById("secUnifiedFocus").disabled)throw Error("This section has an advanced source scope; edit it in Quick Rebuilder.");
      const inventory=TaikoStudioSource.effectiveInventory(instrumentReferenceData,{engine:"unified",roleOverrides:arr.track_role_overrides||{},roleOverrideSha:arr.song.authorization.midi.sha256},{strict:true});
      adjustment=TaikoProfiles.sectionStudioAdjustment(TaikoProfiles.profileRecipe(key,cachedProfileInfo,profile),studio,arr.song,diff,inventory);
    }else routing=arr?undefined:TaikoProfiles.midiRouting(key,cachedProfileInfo,instrumentReferenceData,profile);
  }
  catch(error){return showToast(error.message);}
  if(adjustment){secUnifiedDirty=true;paintUnifiedSection(true,adjustment);}
  if(routing!==undefined){
    sectionMidiDraft=structuredClone(routing);sectionMidiAdjustment=null;sectionMidiMode().value=routing?"tracks":"legacy";
    sectionMidiDirty=true;paintSectionMidiRouting();
  }
  const patch = TaikoProfiles.sectionPatch(profile, diff);
  if(profile.recovery_cadence_by_course?.[diff])patch.recovery_cadence=profile.recovery_cadence_by_course[diff];
  if(profile.breathing_room_by_course?.[diff]!=null)patch.breathing_room=profile.breathing_room_by_course[diff];
  if (TaikoTomUI.fields.some(k=>Object.hasOwn(patch,k))) {
    TaikoTomUI.write("secTomControls",{...TaikoTomUI.read("secTomControls"),...patch});
    document.getElementById("secTomControls").dataset.dirty="1";
  }
  // Update source controls as a unit so the change handler cannot reset policy.
  if (!arr && (patch.follow_mode || patch.source_policy)) {
    const follow = document.getElementById("secFollow");
    if (patch.follow_mode) follow.value = patch.follow_mode;
    syncSourceCheckboxesFromFollow(follow.value);
    follow.dataset.sourceDirty = "1";
    document.getElementById("secSourcePolicy").value = patch.source_policy || "";
  }
  const inputs = {
    density_scale:["secDensityScale",100], groove_triple_density:["secTripleDensity",100],
    groove_double_density:["secDoubleDensity",100], groove_quad_density:["secQuadDensity",100],
    groove_stream_density:["secStreamDensity",100],source_balloon_share:["secBalloonShare",100],pattern_pockets_per_bar:["secPatternPockets"],stream_rate_limit:["secStreamRate"],
    groove_triple_complexity:["secTripleComp",100], fill_roll_density:["secFillRollDensity",100], breathing_room:["secBreathingRoom",100], recovery_cadence:["secRecoveryCadence"],
    kusudama_density:["secKusudamaDensity",100], groove_don_kat_balance:["secDonKatBalance",100],
    snare_upbeat_triple_chance:["secSnareUpbeat",100], groove_syncopation_variety:["secSyncopation",100],
    groove_triple_max_hits:["secTripleMaxHits"], groove_triple_max_bpm:["secTripleMaxBpm"],
    rhythm_pulse_multiplier:["secRhythmPulse"],rhythm_speed_mode:["secRhythmSpeed"],burst_speed_ceiling:["secBurstCeiling"],
    groove_triple_style:["secTripleStyle"], groove_phrase_cadence:["secPhraseCadence"],
    blend_style:["secBlendStyle"], phrasing_lead:["secPhrasingLead"],
    big_note_threshold:["secBigNoteThresh"], vocal_min_strength:["secVocalMin"],
    guitar_min_strength:["secGuitarMin"], cymbal_sensitivity:["secCymbalSens",100],
    quiet_guitar_rms_threshold:["secQuietThresh"], quiet_guitar_behavior:["secQuietBehavior"],
    ride_cymbal_mode:["secRideMode"], enable_big_notes:["secBigNotes"], fold_blasts_to_rolls:["secFoldRolls"]
  };
  for (const [field,[id,mult]] of Object.entries(inputs)) {
    if (!Object.hasOwn(patch,field)) continue;
    const el = document.getElementById(id);
    if (!el) continue;
    if (el.type === "checkbox") el.checked = patch[field];
    else if (TaikoControlUI.isReversed(id)) el.value = String(TaikoControlUI.display(id, patch[field]));
    else el.value = String(mult ? Math.round(patch[field]*mult) : patch[field]);
    el.dispatchEvent(new Event(el.type === "range" ? "input" : "change", {bubbles:true}));
  }
  sectionProfileDisplay(key);
  const honor = state.data.overrides.difficulty_overrides?.[diff]?.honor_section_sources !== false;
  showToast("Section settings loaded — Rebuild Section to apply visible values. " +
    (honor ? "Density is relative to the course." : "Course currently ignores section source overrides."));
});

function buildSectionRuleFromInspector() {
  const activeSection = state.data?.overrides?.sections?.[state.selectedSectionIdx];
  const activeDifficulty = document.getElementById("diffSelect").value;
  const activeRule = activeSection?.difficulty_rules?.[activeDifficulty] || activeSection || {};
  const vocalSensitivityInput = document.getElementById("secVocalSens");
  const maxNpsStr = document.getElementById("secMaxNps").value.trim();
  const tStyleVal = document.getElementById("secTripleStyle")?.value || "";
  const cadenceVal = document.getElementById("secPhraseCadence")?.value || "";
  const tDenRaw = parseFloat(document.getElementById("secTripleDensity")?.value ?? "-5");
  const dDenRaw = parseFloat(document.getElementById("secDoubleDensity")?.value ?? "-5");
  const qDenRaw = parseFloat(document.getElementById("secQuadDensity")?.value ?? "-5");
  const snUpRaw = parseFloat(document.getElementById("secSnareUpbeat")?.value ?? "-5");
  const syncRaw = parseFloat(document.getElementById("secSyncopation")?.value ?? "-5");
  const dkBalRaw = parseFloat(document.getElementById("secDonKatBalance")?.value ?? "-5");
  const rollRaw = parseFloat(document.getElementById("secFillRollDensity")?.value ?? "-5");
  const kusuRaw = parseFloat(document.getElementById("secKusudamaDensity")?.value ?? "-5");
  const bigRaw = TaikoControlUI.raw("secBigNoteThresh", document.getElementById("secBigNoteThresh")?.value ?? "0.58");
  const vocRaw = TaikoControlUI.raw("secVocalMin", document.getElementById("secVocalMin")?.value ?? "0.12");
  const gtrRaw = TaikoControlUI.raw("secGuitarMin", document.getElementById("secGuitarMin")?.value ?? "0.17");
  const cymRaw = parseFloat(document.getElementById("secCymbalSens")?.value ?? "-5");
  const quietRaw = parseFloat(document.getElementById("secQuietThresh")?.value ?? "0.05");
  const compRaw = parseFloat(document.getElementById("secTripleComp")?.value ?? "-5");
  const hitsRaw = parseInt(document.getElementById("secTripleMaxHits")?.value ?? "3", 10);
  const bpmRaw = parseFloat(document.getElementById("secTripleMaxBpm")?.value ?? "115");

  return {
    ...readSectionMidiRouting(),
    follow_mode: document.getElementById("secFollow").dataset.sourceDirty === "1"
      ? document.getElementById("secFollow").value : (activeRule.follow_mode || "auto"),
    source_policy: document.getElementById("secFollow").dataset.sourceDirty === "1"
      ? (document.getElementById("secSourcePolicy").value || null) : (activeRule.source_policy || null),
    drum_sensitivity: parseFloat(document.getElementById("secDrumSens").value || "1"),
    vocal_sensitivity: vocalSensitivityInput
      ? parseFloat(vocalSensitivityInput.value || "1")
      : Number(activeRule.vocal_sensitivity ?? 1),
    max_nps: maxNpsStr ? parseFloat(maxNpsStr) : null,
    enable_big_notes: document.getElementById("secBigNotes").checked,
    fold_blasts_to_rolls: false,
    scroll_multiplier: parseFloat(document.getElementById("secScrollMult")?.value || "1.0"),
    density_scale: parseFloat(document.getElementById("secDensityScale")?.value || "100") / 100.0,
    big_note_threshold: bigRaw >= 0.60 ? bigRaw : null,
    vocal_min_strength: vocRaw >= 0.15 ? vocRaw : null,
    guitar_min_strength: gtrRaw >= 0.20 ? gtrRaw : null,
    cymbal_sensitivity: cymRaw >= 0 ? cymRaw / 100.0 : null,
    ride_cymbal_mode: document.getElementById("secRideMode")?.value || null,
    ...TaikoTomUI.read("secTomControls"),
    quiet_guitar_rms_threshold: quietRaw >= 0.10 ? quietRaw : null,
    quiet_guitar_behavior: document.getElementById("secQuietBehavior")?.value || null,
    blend_style: document.getElementById("secBlendStyle")?.value || "simultaneous",
    phrasing_lead: document.getElementById("secPhrasingLead")?.value || "auto",
    groove_triple_style: tStyleVal || null,
    groove_phrase_cadence: cadenceVal || null,
    groove_triple_density: tDenRaw >= 0 ? tDenRaw / 100.0 : null,
    groove_double_density: dDenRaw >= 0 ? dDenRaw / 100.0 : null,
    groove_quad_density: qDenRaw >= 0 ? qDenRaw / 100.0 : null,
    groove_stream_density: Number(document.getElementById("secStreamDensity").value)>=0?Number(document.getElementById("secStreamDensity").value)/100:null,
    source_balloon_share: Number(document.getElementById("secBalloonShare").value)>=0?Number(document.getElementById("secBalloonShare").value)/100:null,
    pattern_pockets_per_bar: Number(document.getElementById("secPatternPockets").value)||null,
    stream_rate_limit: Number(document.getElementById("secStreamRate").value)||null,
    snare_upbeat_triple_chance: snUpRaw >= 0 ? snUpRaw / 100.0 : null,
    groove_syncopation_variety: syncRaw >= 0 ? syncRaw / 100.0 : null,
    groove_don_kat_balance: dkBalRaw >= 0 ? dkBalRaw / 100.0 : null,
    groove_triple_complexity: compRaw >= 0 ? compRaw / 100.0 : null,
    groove_triple_max_hits: hitsRaw >= 4 ? hitsRaw : null,
    groove_triple_max_bpm: bpmRaw >= 120 ? bpmRaw : null,
    rhythm_pulse_multiplier: document.getElementById("secRhythmPulse").value?Number(document.getElementById("secRhythmPulse").value):null,
    rhythm_speed_mode: document.getElementById("secRhythmSpeed").value||null,
    burst_speed_ceiling: Number(document.getElementById("secBurstCeiling").value)>=120?Number(document.getElementById("secBurstCeiling").value):null,
    fill_roll_density: rollRaw >= 0 ? rollRaw / 100.0 : null,
    breathing_room: Number(document.getElementById("secBreathingRoom").value)>=0?Number(document.getElementById("secBreathingRoom").value)/100:null,
    recovery_cadence: document.getElementById("secRecoveryCadence").value||null,
    kusudama_density: kusuRaw >= 0 ? kusuRaw / 100.0 : null,
    invert_colors: Boolean(document.getElementById("secInvertColors")?.checked),
    gogo_time: Boolean(document.getElementById("secGogoTime")?.checked),
    barline_off: Boolean(document.getElementById("secBarlineOff")?.checked),
    free_timing: document.getElementById("secMeter")?.value === "free",
  };
}

function readInspectorIntoSelected(targetDifficulties = null) {
  const secs = state.data?.overrides?.sections || [];
  const sec = secs[state.selectedSectionIdx];
  if (!sec) return;
  sec.label = document.getElementById("secLabel").value;
  sec.offset_shift_ms = parseFloat(document.getElementById("secShiftMs").value || "0");
  const bpmStr = document.getElementById("secBpm").value.trim();
  sec.bpm = bpmStr ? Math.max(30, Math.min(380, parseFloat(bpmStr))) : null;
  sec.bpm_multiplier = parseFloat(document.getElementById("secBpmMult").value || "1");
  const meterVal = document.getElementById("secMeter").value;
  if (meterVal === "auto" || meterVal === "free") {
    sec.numerator = null;
    sec.denominator = null;
  } else {
    const [n, d] = meterVal.split("/").map(Number);
    sec.numerator = n;
    sec.denominator = d;
  }
  sec.free_timing = meterVal === "free";

  const rule = buildSectionRuleFromInspector();
  const profileMeta=sectionProfileMetadata();
  if (Array.isArray(targetDifficulties) && targetDifficulties.length > 0) {
    if (!sec.difficulty_rules) sec.difficulty_rules = {};
    for (const d of targetDifficulties) {
      const tomRule = document.getElementById("secTomControls").dataset.dirty === "1" ? TaikoTomUI.pick(rule) : TaikoTomUI.pick(sec.difficulty_rules[d] || {});
      const priorMidi=TaikoSectionMidi.courseRule(sec,d,state.data.overrides)||{};
      const sourceAdjustment=secUnifiedDirty?readUnifiedSectionAdjustment():sec.difficulty_rules[d]?.source_adjustment||null;
      const midiRule=sectionMidiDirty?readSectionMidiRouting():{midi_routing_mode:priorMidi.midi_routing_mode||"inherit",midi_routing:priorMidi.midi_routing||null,midi_routing_adjustment:priorMidi.midi_routing_adjustment||null};
      const metadata={...profileMeta,profile_modified:profileMeta.profile_modified||Boolean(profileMeta.profile_key&&d!==document.getElementById("diffSelect").value)};
      if (!metadata.profile_key && !sectionMidiDirty && !sourceAdjustment && rule.groove_stream_density==null && rule.source_balloon_share==null && rule.pattern_pockets_per_bar==null && rule.stream_rate_limit==null && midiRule.midi_routing_mode==="inherit" && Object.values(tomRule).every(v=>v==null) && rule.follow_mode === "auto" && rule.drum_sensitivity === 1 && rule.vocal_sensitivity === 1 && !rule.max_nps && rule.enable_big_notes && rule.scroll_multiplier === 1 && rule.density_scale === 1 && !rule.invert_colors && !rule.gogo_time && !rule.barline_off && !rule.free_timing && rule.blend_style === "simultaneous" && rule.phrasing_lead === "auto" && !rule.groove_triple_style && !rule.groove_phrase_cadence && rule.groove_triple_density === null && rule.groove_double_density === null && rule.groove_quad_density === null && rule.snare_upbeat_triple_chance === null && rule.groove_syncopation_variety === null && rule.groove_don_kat_balance === null && rule.fill_roll_density === null && rule.breathing_room == null && rule.recovery_cadence == null && rule.kusudama_density === null && rule.big_note_threshold === null && rule.vocal_min_strength === null && rule.guitar_min_strength === null && rule.cymbal_sensitivity === null && !rule.ride_cymbal_mode && rule.quiet_guitar_rms_threshold === null && !rule.quiet_guitar_behavior && rule.groove_triple_complexity === null && rule.groove_triple_max_hits === null && rule.groove_triple_max_bpm === null && rule.rhythm_pulse_multiplier==null && rule.rhythm_speed_mode==null && rule.burst_speed_ceiling==null) {
        delete sec.difficulty_rules[d];
      } else {
        const priorSource = sec.difficulty_rules[d] || sec;
        sec.difficulty_rules[d] = document.getElementById("secFollow").dataset.sourceDirty === "1"
          ? {...rule,...tomRule,...midiRule,...metadata,source_adjustment:sourceAdjustment} : {...rule,...tomRule,...midiRule,...metadata,source_adjustment:sourceAdjustment, follow_mode:priorSource.follow_mode || "auto", source_policy:priorSource.source_policy || null};
      }
    }
    return;
  }

  Object.assign(sec,profileMeta);
  if(sectionMidiDirty)Object.assign(sec,readSectionMidiRouting());
  sec.follow_mode = rule.follow_mode;
  sec.source_policy = rule.source_policy;
  sec.drum_sensitivity = rule.drum_sensitivity;
  sec.vocal_sensitivity = rule.vocal_sensitivity;
  sec.max_nps = rule.max_nps;
  sec.enable_big_notes = rule.enable_big_notes;
  sec.fold_blasts_to_rolls = rule.fold_blasts_to_rolls;
  sec.blend_style = rule.blend_style;
  sec.phrasing_lead = rule.phrasing_lead;
  sec.scroll_multiplier = rule.scroll_multiplier;
  sec.density_scale = rule.density_scale;
  sec.big_note_threshold = rule.big_note_threshold;
  sec.vocal_min_strength = rule.vocal_min_strength;
  sec.guitar_min_strength = rule.guitar_min_strength;
  sec.cymbal_sensitivity = rule.cymbal_sensitivity;
  sec.ride_cymbal_mode = rule.ride_cymbal_mode;
  if(document.getElementById("secTomControls").dataset.dirty==="1") Object.assign(sec,TaikoTomUI.pick(rule));
  sec.quiet_guitar_rms_threshold = rule.quiet_guitar_rms_threshold;
  sec.quiet_guitar_behavior = rule.quiet_guitar_behavior;
  sec.groove_triple_style = rule.groove_triple_style || null;
  sec.groove_phrase_cadence = rule.groove_phrase_cadence || null;
  sec.groove_triple_density = rule.groove_triple_density;
  sec.groove_double_density = rule.groove_double_density;
  sec.groove_quad_density = rule.groove_quad_density;
  for(const k of ["groove_stream_density","source_balloon_share","pattern_pockets_per_bar","stream_rate_limit"])sec[k]=rule[k];
  if(secUnifiedDirty)sec.source_adjustment=readUnifiedSectionAdjustment();
  sec.snare_upbeat_triple_chance = rule.snare_upbeat_triple_chance;
  sec.groove_syncopation_variety = rule.groove_syncopation_variety;
  sec.groove_don_kat_balance = rule.groove_don_kat_balance;
  sec.groove_triple_complexity = rule.groove_triple_complexity;
  sec.groove_triple_max_hits = rule.groove_triple_max_hits;
  sec.groove_triple_max_bpm = rule.groove_triple_max_bpm;
  for(const k of ["rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling"])sec[k]=rule[k];
  sec.fill_roll_density = rule.fill_roll_density;
  sec.breathing_room = rule.breathing_room;
  sec.recovery_cadence = rule.recovery_cadence;
  sec.kusudama_density = rule.kusudama_density;
  sec.invert_colors = rule.invert_colors;
  sec.gogo_time = rule.gogo_time;
  sec.barline_off = rule.barline_off;
  sec.free_timing = rule.free_timing;
}

function applySectionHighwaySpeedOnly() {
  if (!state.data || state.importId) {
    showToast("Speed-only edits are currently supported for generated charts only.");
    return;
  }
  if (state.rebuildInFlight) {
    showToast("Wait for the current chart rebuild to finish before applying speed only.");
    return;
  }
  const sec = state.data.overrides.sections?.[state.selectedSectionIdx];
  const input = document.getElementById("secScrollMult");
  const multiplier = Number(input?.value);
  if (!sec || !Number.isFinite(multiplier) || multiplier < 0.10 || multiplier > 5.00) {
    showToast("Select a section and choose a valid highway speed multiplier.");
    return;
  }

  const diff = document.getElementById("diffSelect").value;
  const difficultyRule = sec.difficulty_rules?.[diff];
  const targetDifficulties = difficultyRule ? [diff] : null;
  const courses = state.data.chart?.courses || [];
  const affectedMeasures = courses.flatMap((course) => {
    if (targetDifficulties && !targetDifficulties.includes(course.difficulty)) return [];
    return course.measures.filter((measure) => {
      const midpoint = (Number(measure.start_sec) + Number(measure.end_sec)) / 2;
      return Number.isFinite(midpoint) && midpoint >= sec.start_sec && midpoint < sec.end_sec;
    }).map((measure) => ({ measure }));
  });
  if (!affectedMeasures.length) {
    showToast("No chart measures were found in the selected section.");
    return;
  }

  saveUndoPoint("Apply Section Highway Speed");
  const appliedMultiplier = Math.round(multiplier * 10000) / 10000;
  if (difficultyRule) {
    difficultyRule.scroll_multiplier = appliedMultiplier;
  } else {
    sec.scroll_multiplier = appliedMultiplier;
  }
  for (const { measure } of affectedMeasures) {
    measure.scroll = appliedMultiplier;
  }
  showToast(
    `Applied ${appliedMultiplier.toFixed(2)}x speed only to ${sec.label || `Part ${state.selectedSectionIdx + 1}`} (${targetDifficulties ? `${diff.toUpperCase()} only` : "all difficulties"}).`
  );
}

const COURSE_LABELS = {
  easy: "Easy",
  normal: "Normal",
  hard: "Hard",
  oni: "Oni",
  ura: "Ura / Edit",
};

const LANE_COURSE_COLORS = {easy:"#ed9c53", normal:"#91cf73", hard:"#86b8ff", oni:"#eb9de1", ura:"#d6a6ff"};
function syncLaneCourseTabs() {
  const host = document.getElementById("laneCourseTabs");
  const diff = document.getElementById("diffSelect").value;
  const courses = state.data?.chart?.courses || [];
  const keys = courses.map(c=>c.difficulty).join(",");
  if (host.dataset.courses !== keys) {
    host.dataset.courses = keys;
    host.replaceChildren();
    for (const course of courses) {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.course = course.difficulty;
      button.style.setProperty("--course-color", LANE_COURSE_COLORS[course.difficulty] || "#b8bcc4");
      button.textContent = COURSE_LABELS[course.difficulty] || course.difficulty;
      button.title = "Switch highway to " + button.textContent + " without rebuilding or changing playback position.";
      button.addEventListener("click", () => {
        if (chartBuilderDraft || editorBusy || state.rebuildInFlight || state.drag || state.tapArmed) return showToast("Finish the current operation before switching courses.");
        const select = document.getElementById("diffSelect");
        if (select.value === button.dataset.course) return;
        select.value = button.dataset.course;
        select.dispatchEvent(new Event("change", {bubbles:true}));
      });
      host.appendChild(button);
    }
  }
  for (const button of host.children) button.setAttribute("aria-pressed", String(button.dataset.course === diff));
  const top = document.getElementById("diffSelect");
  top.style.borderColor = LANE_COURSE_COLORS[diff] || "";
}
function syncCourseDropdown() {
  const courses = state.data?.chart?.courses || [];
  const sel = document.getElementById("diffSelect");
  const prev = sel.value;
  sel.innerHTML = "";
  for (const c of courses) {
    const opt = document.createElement("option");
    opt.value = c.difficulty;
    opt.textContent = COURSE_LABELS[c.difficulty] || c.difficulty;
    sel.appendChild(opt);
  }
  if (courses.some((c) => c.difficulty === prev)) {
    sel.value = prev;
  } else if (courses.length > 0) {
    sel.value = courses[courses.length - 1].difficulty;
  }
  const active = getActiveCourse();
  const starsInput = document.getElementById("courseStarsInput");
  if (starsInput && active) {
    starsInput.value = String(active.level_stars || 5);
  }
  syncLaneCourseTabs();
}

function refreshStartupPrerollStatus() {
  const status = document.getElementById("startupPrerollStatus");
  const apply = document.getElementById("btnApplyStartupPreroll");
  const remove = document.getElementById("btnRemoveStartupPreroll");
  if (!status || !apply || !remove) return;
  const summary = state.data?.analysis_summary || {};
  const saved = summary.startup_preroll_saved_sec;
  const exported = summary.startup_preroll_exported_sec;
  const ok = Boolean(state.data && !state.importId && state.songId && summary.simulator_dir && !state.activeProjectId);
  apply.disabled = !ok || state.rebuildInFlight || (saved === 2 && exported === 2);
  remove.disabled = !ok || state.rebuildInFlight || (saved !== 2 && exported !== 2);
  let label = "No workspace";
  if (state.importId) label = exported === 2 ? "Imported TJA: +2s applied" : "Imported TJA: no TaikoLab preroll marker";
  else if (state.data) {
    if (saved === 2 && exported === 2) label = "Saved +2s · export padded";
    else if (exported === 2) label = "Export padded · save setting";
    else if (saved === 2) label = "Saved +2s · export needs repair";
    else if (exported === null || exported === undefined) label = "No verified export";
    else label = "Not applied";
    if (state.activeProjectId) label += " · export draft first";
  }
  status.textContent = label;
  status.style.color = exported === 2 ? "#3ddc84" : "";
}

async function saveStartupPreroll(seconds) {
  if (!selectionOperationReady() || !state.songId || state.importId || state.activeProjectId) return;
  if (!state.data.analysis_summary?.simulator_dir) return showToast("Choose the simulator Songs folder in Auto Builder first.");
  if (!await labConfirm("Save audio startup preroll",
    (seconds ? "Add two seconds of silent audio to the simulator export." : "Remove the silent startup lead-in from the simulator export.") +
    " The workspace preference and CURRENT chart edits will be saved too. No chart rebuild or gridline shift. Existing video stays unchanged.",
    seconds ? "Apply and save" : "Remove and save")) return;
  // Existing guarded export backs up files and uses the accepted chart snapshot.
  await rebuildChart(true, null, seconds);
  refreshStartupPrerollStatus();
}

function renderDiagnostics() {
  refreshStartupPrerollStatus();
  window.invalidateChartDna?.();
  renderBackgroundInfo();
  syncCourseDropdown();
  const diff = document.getElementById("diffSelect").value;
  const d = (getVisibleChartBuilderPreview()?.diagnostics || state.data?.diagnostics || []).find((x) => x.difficulty === diff);
  const bar = document.getElementById("diagBar");
  if (!d) { bar.innerHTML = ""; return; }
  bar.innerHTML = `
    <span><strong>${d.difficulty.toUpperCase()} ${d.stars}★</strong></span>
    <span>Notes: ${d.total_notes} (Don=${d.don_count}, Kat=${d.kat_count}, Big=${d.big_count}, Rolls=${d.roll_count})</span>
    <span>Notes/second: avg ${d.avg_nps} / peak ${d.peak_nps}</span>
    <span>BPM: ${d.min_bpm}–${d.max_bpm}</span>
    <span>Meters: ${d.meters.join(", ")}</span>
  `;
}

// Keep project identity separate from TJA metadata and the workspace directory.
const editorField = id => document.getElementById(id);
let cleanEditor = "";
let editorSelection = "";
let afterDraftSave = null;
let editorBusy = false;

function editStamp() {
  if (!state.data) return "";
  return JSON.stringify([state.data.overrides, state.data.chart]);
}
function checkpoint() {
  editorSelection = editorField("songSelect").value;
  cleanEditor = editStamp();
  refreshSongInfo();
  updateSongModeBadge();
}
function hasPendingMatrixEdits() {
  const modal = document.getElementById("sectionMatrixModal");
  return Boolean(modal && !modal.classList.contains("hidden") &&
    modal.querySelector('#sectionMatrixBody tr[data-dirty="1"]'));
}
function markMatrixRowsApplied() {
  document.querySelectorAll('#sectionMatrixBody tr[data-dirty="1"]').forEach(row => {
    row.dataset.dirty = "0";
    row.dataset.sourceDirty = "0";
    row.dataset.tomDirty = "0";
    const tomSummary=row.querySelector(".matrix-tom-details summary");
    if(tomSummary) tomSummary.textContent="Tom voicing";
    row.classList.remove("matrix-row-dirty");
  });
}
function hasEdits() {
  if (chartBuilderDraft || hasPendingMatrixEdits()) return true;
  if (!state.data) return false;
  if (!state.importId && !editorField("songInfo").hidden) {
    const n=readName("matrixName"), old=currentName();
    if (n.base!==old.title || n.artist!==old.artist || n.tag!==old.tag) return true;
  }
  return editStamp() !== cleanEditor;
}
window.addEventListener("beforeunload", e => {
  if (hasEdits()) { e.preventDefault(); e.returnValue = ""; }
});
editorField("btnBackToBuilder").addEventListener("click", event => {
  if (!hasEdits()) return;
  event.preventDefault();
  switchEditor(() => {
    checkpoint();
    window.location.assign(editorField("btnBackToBuilder").href);
  });
});
async function switchEditor(action) {
  const select = editorField("songSelect");
  select.value = editorSelection;
  if (editorBusy || state.rebuildInFlight) return showToast("Wait for the current operation to finish.");
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes before switching songs.");
  if (state.tapArmed) return showToast("Finish recording downbeats before switching songs.");
  if (hasEdits()) {
    const answer = await labDialog("Unsaved chart changes","Save an editable project draft before switching? This does not export to YataiDON or overwrite the song workspace chart.",
      [["cancel","Cancel"],["discard","Discard edits","btn-warn"],["save","Save draft and continue","btn-accent"]]);
    if (answer === "save") {
      afterDraftSave = action;
      editorField("btnSaveProject").click();
      return;
    }
    if (answer !== "discard") return;
  }
  editorBusy = true;
  try { await action(); }
  finally { editorBusy = false; }
}

async function guardedWrite(url, options) {
  const first = await fetch(url, options);
  if (first.status !== 409) return first;
  const info = (await first.clone().json()).detail;
  if (!info?.token) return first;
  const approved = await labConfirm(info.action,[...info.paths,info.note,"Cancel leaves these files untouched."].join("\n\n"),
    options.method === "DELETE" ? "Move to backup" : "Back up and overwrite");
  if (!approved) return null;
  const retried = await fetch(url + (url.includes("?") ? "&" : "?") + "confirmation=" + encodeURIComponent(info.token), options);
  if (retried.status === 409) {
    labNotice("The destination changed during confirmation. Check the files and try again.");
    return null;
  }
  return retried;
}

function currentName() {
  const { overrides:o, chart:c, analysis_summary:a } = state.data;
  const isFolder = t => t && (t === state.songId || t === state.activeProjectId) && /[-_]/.test(t);
  const title = [o.title, c.title, a.title].find(t => t?.trim() && !isFolder(t)
    && !(t === state.activeProjectName && t !== a.title && /^[a-z0-9]+(?:[-_][a-z0-9]+){2,}$/.test(t))) || "";
  const tag = o.editor_append_tag || "";
  const tagged = tag && title.endsWith(" " + tag);
  return {title: tagged ? title.slice(0, -tag.length-1) : title,
          artist: o.artist || c.subtitle || a.artist || "", tag: tagged ? tag : ""};
}
function readName(prefix) {
  const value = suffix => editorField(prefix + suffix).value.trim();
  const base = value("TitleInput");
  const artist = value("Artist");
  const tag = editorField(prefix+"Append").checked ? value("Tag") : "";
  const title = tag && !base.endsWith(" "+tag) ? base+" "+tag : base;
  return {base, artist, title, tag};
}
function showName(prefix, source = currentName()) {
  const set = (key, val) => { editorField(prefix+key).value = val; };
  set("TitleInput", source.base ?? source.title);
  set("Artist", source.artist);
  set("Tag", source.tag);
  editorField(prefix+"Append").checked = !!source.tag;
  const redraw = () => {
    const n = readName(prefix);
    editorField(prefix+"Tag").disabled = !editorField(prefix+"Append").checked;
    editorField(prefix+"Preview").textContent = n.base ? [n.title, n.artist].filter(Boolean).join("  •  ") : "Enter the display title";
  };
  for (const key of ["TitleInput","Artist","Tag","Append"]) editorField(prefix+key).oninput = redraw;
  redraw();
}
function commitName(prefix) {
  const n = readName(prefix);
  if (!n.base) { labNotice("Enter a display title for the song."); return false; }
  n.artist ||= currentName().artist || "Unknown";
  Object.assign(state.data.overrides, {title:n.title, artist:n.artist, editor_append_tag:n.tag});
  Object.assign(state.data.chart, {title:n.title, subtitle:n.artist});
  if (prefix !== "matrixName") refreshSongInfo();
  return true;
}
function selectOpeningCourse() {
  const pref = ["oni","hard","normal","easy","ura"].find(d => state.data?.chart.courses.some(c => c.difficulty === d));
  syncCourseDropdown();
  if (pref) editorField("diffSelect").value = pref;
  syncCourseDropdown();
}
function refreshSongInfo() {
  const panel = editorField("songInfo");
  panel.hidden = !state.data || !!state.importId;
  if (!panel.hidden) showName("matrixName");
}
function renderBackgroundInfo() {
  const el = editorField("backgroundInfo");
  if (!el) return;
  const bg = state.data?.analysis_summary?.background;
  el.hidden = !state.data;
  el.replaceChildren();
  if (!bg || bg.status === "not_exported") {
    el.textContent = "Background video: no existing game chart";
    return;
  }
  if (bg.status === "error") {
    el.textContent = "Background metadata could not be checked: " + bg.message;
    return;
  }
  const title = document.createElement("strong");
  title.textContent = bg.inherited ? "Inherited background:" : "Background (game TJA):";
  el.append(title);
  if (!bg.assets.length) el.append(" No background assigned");
  for (const asset of bg.assets) {
    const row = document.createElement("span");
    row.className = "background-path";
    row.textContent = asset.key + ": " + asset.reference + (asset.exists ? " ✓" : " — file not found (reference retained)");
    row.title = asset.resolved;
    el.append(row);
  }
  el.title = bg.source_tja || "";
}
async function manageFiles() {
  if (!state.data || editorBusy || state.rebuildInFlight) return showToast("Wait for the current operation to finish.");
  if (state.importId) {
    const id = state.importId;
    const choices = [["cancel","Cancel"],["game","Review game TJA","btn-warn"]];
    if (state.activeProjectId) choices.push(["draft","Review draft","btn-warn"]);
    const action = await labDialog("Delete / Archive imported chart", "Archive the exact opened TJA from the configured Songs folder, or the saved draft. Other files stay untouched.\n" + (state.data.analysis_summary.source_tja_path || ""), choices);
    if (state.importId !== id || action === "cancel") return;
    if (action === "draft") return removeEditorItem(state.activeProjectId);
    if (hasEdits() && !await labConfirm("Unsaved changes","Discard unsaved edits if archiving succeeds?")) return;
    editorBusy = true;
    try {
      const res = await guardedWrite("/api/imported/" + encodeURIComponent(id) + "/archive", {method:"DELETE"});
      if (!res) return;
      if (!res.ok) return labNotice(String((await res.json()).detail));
      await labNotice("Game TJA archived.\n" + (await res.json()).backup);
      state.data = null; state.songId = state.activeProjectId = state.importId = null;
      if (wavesurfer) {wavesurfer.destroy(); wavesurfer = null;}
      window.location.replace("/console?empty=1");
    } finally {editorBusy = false;}
    return;
  }
  const id = state.songId;
  const response = await fetch("/api/editor/files/"+encodeURIComponent(id));
  if (!response.ok) return labNotice("Cannot locate this workspace song.");
  const info = await response.json();
  if (state.songId !== id) return;
  const choice = await labDialog("Delete / Archive • " + state.data.chart.title,
    "Choose one operation. Files move to backups; nothing is permanently deleted.",
    [["cancel","Cancel"],["review","Review archive","btn-warn"]], card => {
      card.classList.add("archive-card");
      const controls = [];
      const list = document.createElement("div");
      list.className = "archive-options";
      card.append(list);
      const gameOk = info.game.length === 1 && !info.game_problem;
      function option(value, title, detail, paths, available, tip) {
        const label = document.createElement("label");
        label.className = "archive-option";
        const radio = document.createElement("input");
        radio.type = "radio"; radio.name = "archive-operation"; radio.value = value;
        radio.disabled = !available;
        radio.title = tip;
        const body = document.createElement("div");
        const heading = document.createElement("strong"); heading.textContent = title;
        const description = document.createElement("small"); description.textContent = detail;
        body.append(heading, description);
        for (const path of paths) {
          const p = document.createElement("small"); p.className = "archive-path"; p.textContent = path;
          body.append(p);
        }
        label.append(radio, body);
        list.append(label);
        controls.push(radio);
      }
      option("game", "Archive YataiDON export", "Keep workspace and saved drafts.", info.game.length ? info.game : ["No matching export"], gameOk, "Move the matching game song folder only.");
      option("workspace", "Archive workspace", info.drafts.length ? "Linked drafts require the workspace. Use Archive entire project instead." : "Keep any game export.", info.workspace ? [info.workspace] : ["No workspace"], !!info.workspace && !info.drafts.length, "Move the analyzed song workspace.");
      for (const draft of info.drafts) {
        option("draft:" + draft.project_id, "Archive draft: " + draft.project_name, "Keep workspace and game export.", [draft.project_id], true, "Move this saved draft and its companion TJA.");
      }
      option("all", "Archive entire project", "Move the workspace, linked drafts and matching game export together.", [...(info.workspace ? [info.workspace] : []), ...info.game, ...info.drafts.map(d => "Draft: " + d.project_name)], !info.game_problem && (!!info.workspace || gameOk || !!info.drafts.length), "All listed project files move to backups. External background media is not followed.");
      if (info.game_problem) {
        const warning = document.createElement("div"); warning.className = "archive-warning";
        warning.textContent = info.game_problem; card.append(warning);
      }
      const backups = document.createElement("details");
      const summary = document.createElement("summary"); summary.textContent = "Backup locations";
      backups.append(summary); card.append(backups);
      for (const [name,path] of Object.entries(info.backups)) {
        const line = document.createElement("div"); line.className = "lab-file";
        const copy = document.createElement("button"); copy.type = "button"; copy.textContent = "Copy path";
        copy.title = "Copy the backup location to the clipboard.";
        copy.onclick = async () => {try {await navigator.clipboard.writeText(path); copy.textContent = "Copied";} catch {copy.textContent = "Select path below";}};
        const detail = document.createElement("small"); detail.textContent = path;
        line.append(name + " ",copy,detail); backups.append(line);
      }
      const hint = document.createElement("div"); hint.setAttribute("role","status"); card.append(hint);
      return () => {
        const selected = controls.find(r => r.checked && !r.disabled)?.value;
        if (!selected) {hint.textContent = "Select an archive operation."; return;}
        return selected.startsWith("draft:") ? {draft:selected.slice(6)} : {scope:selected};
      };
    });
  if (choice === "cancel" || state.songId !== id) return;
  if (choice.draft) return removeEditorItem(choice.draft);
  await removeEditorItem(null, null, choice.scope);
}

async function removeEditorItem(projectId = null, unlinkedId = null, scope = "both") {
  if (editorBusy || state.rebuildInFlight) return showToast("Wait for the current operation to finish.");
  const active = scope !== "game" && (unlinkedId ? state.songId === unlinkedId : (!projectId || state.activeProjectId === projectId));
  if (active && hasEdits() && !await labConfirm("Unsaved changes","Discard unsaved edits if removal succeeds?")) return;
  const key = projectId || unlinkedId || state.songId;
  if (!key || (!projectId && !unlinkedId && state.importId)) return;
  editorBusy = true;
  try {
    const url = "/api/" + (projectId ? "projects/" : "songs/") + encodeURIComponent(key) + (projectId ? "" : "?scope=" + scope);
    const res = await guardedWrite(url, {method:"DELETE"});
    if (!res) return;
    if (!res.ok) {
      const err = await res.json();
      if (res.status !== 404 || !await labConfirm("Missing entry",String(err.detail) + "\nRefresh this missing entry without deleting anything else?")) {
        labNotice(String(err.detail)); return;
      }
    }
    if (scope === "game") {
      if (res.ok) {
        const moved = await res.json();
        await labNotice("Game copy archived.\n" + moved.simulator_backup);
        if (unlinkedId) await refreshProjectList();
      }
      return;
    }
    if (res.ok && scope === "all") {
      const moved = await res.json();
      await labNotice("Project archived.\n" + [moved.workspace_backup, moved.simulator_backup, ...(moved.draft_backups || [])].filter(Boolean).join("\n"));
    }
    if (active) {
      state.data = null;
      state.songId = state.activeProjectId = state.importId = null;
      if (wavesurfer) { wavesurfer.destroy(); wavesurfer = null; }
      window.location.replace("/console?empty=1");
    } else {
      await refreshProjectList();
      if (!state.importId) {
        await refreshSongAndProjectDropdown(editorSelection);
        if (!state.data) editorField("songSelect").selectedIndex = -1;
      }
    }
  } finally { editorBusy = false; }
}

async function rebuildChart(exportToSim = false, locked = null, startupPreroll = null) {
  if (!state.data) return;
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes first.");
  if (state.rebuildInFlight) {
    state.pendingRebuild = {
      exportToSim: Boolean(state.pendingRebuild?.exportToSim || exportToSim),
      locked: state.pendingRebuild && !state.pendingRebuild.locked ? null : locked,
    };
    return;
  }

  state.rebuildInFlight = true;
  editorDiagnostic("rebuild",exportToSim?"Export requested":locked?"Grid-locked rebuild started":"Arrangement rebuild started (may update timing)");
  const chartBuilderCard = document.getElementById("chartControlsCard");
  if (chartBuilderCard) chartBuilderCard.inert = true;
  const laneSpeed = document.getElementById("laneHighwaySpeed");
  const oldLaneDisabled = laneSpeed?.disabled;
  if (laneSpeed) laneSpeed.disabled = true;
  const sentSeq = state.editSeq;
  if (!locked || state.importId || exportToSim) {
    state.data.overrides.preset = document.getElementById("presetSelect").value;
    state.data.overrides.global_offset_ms = parseFloat(document.getElementById("globalOffsetInput").value || "0");
    state.data.overrides.tap_latency_ms = parseFloat(document.getElementById("tapLatencyInput")?.value || "0");
  }
  const endpoint = exportToSim ? "export" : "arrange";
  const url = state.importId
    ? `/api/imported/${state.importId}/${endpoint}` + (exportToSim ? "?review=true" : "")
    : exportToSim
      ? `/api/songs/${state.songId}/export-editor`
      : locked
        ? `/api/songs/${state.songId}/rebuild-locked`
        : `/api/songs/${state.songId}/arrange?preview_only=true`;
  const requestBody = exportToSim
    ? (state.importId
      ? { ...state.data.overrides, chart_snapshot: state.data.chart }
      : { overrides: startupPreroll === null ? state.data.overrides :
          {...state.data.overrides, startup_preroll_sec: startupPreroll}, chart_snapshot: state.data.chart })
    : locked && !state.importId
      ? { overrides: state.data.overrides, chart_snapshot: state.data.chart,
          difficulties: locked.difficulties ?? null,
          keep_manual_edits: locked.keepManualEdits !== false,
          recovery: Boolean(locked.recovery) }
      : state.data.overrides;

  const prior = locked?.recovery ? cloneEditState("Rebuild chart") : null;
  const rollback = locked && !locked.recovery ? state.editUndo.at(-1) : null;
  function restoreFailedPreview() {
    if (rollback && sentSeq === state.editSeq && state.editUndo.at(-1) === rollback) {
      state.editUndo.pop();
      restoreEditState(rollback);
    }
  }
  try {
    const res = await guardedWrite(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(requestBody),
    });
    if (!res) return;
    if (!res.ok) {
      const body = await res.json();
      restoreFailedPreview();
      showToast(typeof body.detail === "string" ? body.detail : "Could not rebuild the chart");
      return;
    }
    const payload = await res.json();
    if(!exportToSim)window.TaikoDiagnostics?.report(payload,state.songId,locked?"Locked rebuild candidate":"Arrangement result");
    if (sentSeq === state.editSeq) {
      editorDiagnostic("rebuild",exportToSim?"Export response accepted":"Rebuild response accepted");
      const audioDuration=payload.analysis_summary?.audio_duration_report;
      if(exportToSim&&audioDuration)editorDiagnostic("editor","Audio duration guard: "+JSON.stringify(audioDuration));
      if (locked && !state.importId) {
        if (prior) pushUndoSnapshot(prior);
        state.data = {...state.data, chart:payload.chart, overrides:payload.overrides,
          diagnostics:payload.diagnostics};
        clearSelection();
        if (locked.recovery) {
          showToast("Chart rebuilt. Undo available; recovery saved to workspace backups.");
        }
      } else {
        state.data = payload;
        if(!exportToSim&&!state.importId)void loadInstrumentReferences(state.songId);
      }
      document.getElementById("globalOffsetInput").value = state.data.overrides.global_offset_ms || 0;
      updateTapStatusBadge();
      renderSectionList();
      populateInspector();
      renderRegions(false);
      refreshEditorAudio();
      renderDiagnostics();
      updateSelectionUI();
      populateChartControls();
      if (exportToSim && state.importId) {
        state.editUndo = [];
        state.editRedo = [];
      }
      updateUndoButtons();
      if (exportToSim && startupPreroll !== null && !state.importId) {
        // This is a published export setting, not an undoable note operation.
        // Earlier note history should never accidentally revert it.
        for (const snapshot of [...state.editUndo, ...state.editRedo]) {
          if (snapshot.overrides) snapshot.overrides.startup_preroll_sec = payload.overrides.startup_preroll_sec;
        }
        editorDiagnostic("editor", "Startup preroll saved: " + payload.overrides.startup_preroll_sec + "s; grid unchanged");
      }
      if (exportToSim && !state.activeProjectId) checkpoint();
      if (exportToSim) {
        const verb = state.importId ? "Saved" : "Exported";
        showToast(state.data.exported_path ? `${verb} -> ${state.data.exported_path}` : "Saved .tja");
      }
    }
  } catch (error) {
    restoreFailedPreview();
    showToast(error.message || "Chart rebuild failed.");
  } finally {
    state.rebuildInFlight = false;
    if (chartBuilderCard) chartBuilderCard.inert = false;
    if (laneSpeed) laneSpeed.disabled = oldLaneDisabled;
    refreshStartupPrerollStatus();
    if (state.pendingRebuild) {
      const next = state.pendingRebuild;
      state.pendingRebuild = null;
      await rebuildChart(next.exportToSim, next.exportToSim ? null : next.locked);
    }
  }
}

// --- Numpad-0 Tap Recording Logic ---
function toggleTapArm() {
  if((state.data?.overrides?.meter_pair_starts?.length || state.data?.overrides?.meter_pair_singletons?.length))return showToast("Tap recording is unavailable on paired grids. Undo pairing first.");
  if (!state.tapArmed && (!timingEditAllowed() || state.importId)) return;
  state.tapArmed = !state.tapArmed;
  const btn = document.getElementById("btnArmTap");
  btn.classList.toggle("armed", state.tapArmed);
  btn.blur();

  if (state.tapArmed) {
    ensureAudioCtx();
    state.sessionTaps = [];
    state.pendingRecordedTaps = null;
    state.punchStartToken = timingRequestStamp();
    state.punchStartBaseline = [...(state.data?.overrides?.custom_downbeats || [])];
    btn.textContent = "RECORDING [Tap Numpad 0] — Click to Finish";
    showToast("Tap Numpad 0 on Beat 1 of each bar!");
  } else {
    btn.textContent = "Record Downbeats [Numpad 0]";
    const taps = state.pendingRecordedTaps;
    state.pendingRecordedTaps = null;
    updateTapStatusBadge();
    renderRegions(true);
    if (state.sessionTaps.length >= 2 && taps && timingRequestCurrent(state.punchStartToken)) {
      deriveTimingGrid({custom_downbeats:taps,barline_times:[]}, "Record Downbeats").then(ok => {
        if (ok) showToast("Applied tapped downbeats (notes locked).");
      });
    }
  }
}

function recordNumpadTap() {
  if (chartBuilderDraft || !wavesurfer || !state.data) return;
  const rawT = getCurrentTimeSec();
  const flash = document.getElementById("tapFlash");
  flash.classList.add("active");
  setTimeout(() => flash.classList.remove("active"), 130);
  playTapTickSound();

  const latSec = parseFloat(document.getElementById("tapLatencyInput")?.value || "0") / 1000.0;
  const t = Math.max(0.0, Number((rawT + latSec).toFixed(4)));

  if (state.sessionTaps.length > 0 && (t - state.sessionTaps[state.sessionTaps.length - 1]) < 0.30) {
    return;
  }
  state.sessionTaps.push(t);

  const punchIn = document.getElementById("chkPunchIn").checked;
  let merged = [];
  if (punchIn && state.punchStartBaseline && state.punchStartBaseline.length > 0) {
    const tMin = state.sessionTaps[0] - 0.15;
    const tMax = state.sessionTaps[state.sessionTaps.length - 1] + 0.15;
    merged = state.punchStartBaseline.filter((m) => m.time_sec < tMin || m.time_sec > tMax);
  }
  for (const st of state.sessionTaps) {
    merged.push({ time_sec: st, numerator: null, denominator: null, locked: true });
  }
  merged.sort((a, b) => a.time_sec - b.time_sec);
  state.pendingRecordedTaps = merged;

  updateTapStatusBadge();
  renderRegions(false);
}

function populateStemAudioSelector(availableStems, hasAudio = true) {
  const select = document.getElementById("stemSelect");
  if (!select) return false;

  const stems = [...new Set((Array.isArray(availableStems) ? availableStems : ["mix"]).filter(Boolean))];
  select.innerHTML = "";
  stems.forEach((stem) => {
    const option = document.createElement("option");
    option.value = stem;
    option.textContent = stem === "mix" ? "Full Mix" : `Stem: ${stem}`;
    select.appendChild(option);
  });

  const hasMix = stems.includes("mix");
  select.disabled = !hasAudio || !hasMix || stems.length <= 1;
  return Boolean(hasAudio && hasMix);
}

async function loadSong(songId, { skipSessionRestore = false } = {}) {
  const res = await fetch(`/api/songs/${encodeURIComponent(songId)}`);
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    showToast(typeof error.detail === "string" ? error.detail : `Could not load workspace song: ${songId}. Use Open Project to manage orphaned drafts.`);
    return false;
  }
  const incoming = await res.json();
  editorDiagnostic("editor","Workspace opened (no arrangement requested)",songId);
  if (incoming.analysis_summary?.chart_source === "legacy_tja_grid") {
    showToast("Existing TJA notes loaded. Cached grid differs; inspect timing before rebuilding.");
  }
  setChartBuilderLiveEnabled(false);
  if (![...editorField("songSelect").options].some(o => o.value === songId)) await refreshSongAndProjectDropdown(songId);
  state.editSeq += 1;
  state.activeProjectId = null;
  scheduleEditorSliderSessionSave(true);
  editorField("songSelect").value = songId;
  state.importId = null;
  state.sourceTjaPath = null;
  state.activeProjectName = songId;
  state.lastRegionKey = "";
  state.viewTime = 0;
  state.gridAnchorIdx = null;
  state.gridPreviewTimes = null;
  document.body.classList.remove("imported-tja");
  document.getElementById("btnAttachTjaAudio")?.classList.add("hidden");
  document.getElementById("songSelect").disabled = false;
  document.getElementById("presetSelect").disabled = false;
  document.getElementById("btnExport").textContent = "Export to OpenTaiko / YataiDON";
  state.songId = songId;
  updateBuilderBackLink(songId);
  state.data = incoming;
  selectOpeningCourse();
  state.referenceHits = state.data.reference_hits || [];
  void loadInstrumentReferences(songId);
  state.editUndo = [];
  state.editRedo = [];
  clearSelection();
  updateUndoButtons();
  state.selectedSectionIdx = 0;

  const presetSelect = document.getElementById("presetSelect");
  if (presetSelect) {
    presetSelect.value = state.data.overrides.preset || "taiko_auto";
  }
  document.getElementById("globalOffsetInput").value = state.data.overrides.global_offset_ms || 0;
  if (document.getElementById("tapLatencyInput")) document.getElementById("tapLatencyInput").value = state.data.overrides.tap_latency_ms ?? -20;

  populateStemAudioSelector(state.data.analysis_summary.stems_available || ["mix"], true);

  updateTapStatusBadge();
  const laneScroll = document.getElementById("laneScroll");
  if (laneScroll) {
    laneScroll.max = String(getChartDuration() || 1);
    laneScroll.value = "0";
  }
  renderSectionList();
  populateInspector();
  renderDiagnostics();
  populateChartControls();
  updateSongModeBadge();
  initWaveSurfer(getEditorAudioUrl("mix"), {resetPosition:true});
  if (!skipSessionRestore) await restoreEditorSliderSession();
  checkpoint();
  return true;
}

async function loadImportedTja(importId, sourcePath = null) {
  const response = await fetch(`/api/imported/${importId}`);
  if (!response.ok) {
    showToast(`Could not load imported TJA: ${importId}`);
    return false;
  }
  const incoming = await response.json();
  setChartBuilderLiveEnabled(false);
  state.editSeq += 1;
  state.activeProjectId = null;
  scheduleEditorSliderSessionSave(true);
  state.importId = importId;
  state.songId = importId;
  updateBuilderBackLink(null);
  state.sourceTjaPath = sourcePath;
  state.lastRegionKey = "";
  state.viewTime = 0;
  state.gridAnchorIdx = null;
  state.gridPreviewTimes = null;
  document.body.classList.add("imported-tja");
  document.getElementById("btnAttachTjaAudio")?.classList.remove("hidden");
  state.data = incoming;
  state.sourceTjaPath = state.sourceTjaPath || state.data?.analysis_summary?.source_tja_path || null;
  state.activeProjectName = state.data?.analysis_summary?.title || "imported-chart";
  state.referenceHits = [];
  resetInstrumentReferences();
  state.editUndo = [];
  state.editRedo = [];
  clearSelection();
  state.selectedSectionIdx = 0;
  updateUndoButtons();

  const songSelect = document.getElementById("songSelect");
  songSelect.innerHTML = "";
  const option = document.createElement("option");
  option.value = importId;
  option.textContent = `${state.data.analysis_summary.title} (TJA)`;
  songSelect.appendChild(option);
  songSelect.value = importId;
  songSelect.disabled = true;
  document.getElementById("btnExport").textContent = state.data.analysis_summary.simulator_dir
    ? "Export to OpenTaiko / YataiDON"
    : "Save TJA";
  document.getElementById("presetSelect").disabled = true;
  const laneSpeedInpTja = document.getElementById("laneHighwaySpeed");
  const laneSpeedLblTja = document.getElementById("lblLaneSpeed");
  if (laneSpeedInpTja) laneSpeedInpTja.disabled = true;
  if (laneSpeedLblTja) laneSpeedLblTja.textContent = "--";
  document.getElementById("presetSelect").value = state.data.overrides.preset;
  setScenePresetControl(state.data.chart?.scene_preset || "");
  document.getElementById("globalOffsetInput").value = state.data.overrides.global_offset_ms || 0;
  if (document.getElementById("tapLatencyInput")) document.getElementById("tapLatencyInput").value = state.data.overrides.tap_latency_ms ?? 0;

  const difficultySelect = document.getElementById("diffSelect");
  const hasUra = state.data.chart.courses.some((course) => course.difficulty === "ura");
  let uraOption = [...difficultySelect.options].find((item) => item.value === "ura");
  if (hasUra && !uraOption) {
    uraOption = document.createElement("option");
    uraOption.value = "ura";
    uraOption.textContent = "Ura / Edit";
    difficultySelect.appendChild(uraOption);
  } else if (!hasUra && uraOption) {
    uraOption.remove();
  }
  selectOpeningCourse();

  const availableStems = state.data.analysis_summary.stems_available || ["mix"];
  const hasAudio = populateStemAudioSelector(availableStems, availableStems.includes("mix"));
  document.getElementById("btnPlay").disabled = !hasAudio;
  document.getElementById("btnLoopSec").disabled = !hasAudio;
  renderSectionList();
  populateInspector();
  renderDiagnostics();

  const scroll = document.getElementById("laneScroll");
  if (scroll) {
    scroll.max = String(getChartDuration() || 1);
    scroll.value = "0";
  }

  if (hasAudio) {
    initWaveSurfer(getEditorAudioUrl("mix"), {resetPosition:true});
  } else {
    if (wavesurfer) {
      wavesurfer.destroy();
      wavesurfer = null;
    }
    state.audioUrl = null;
    showToast("Chart opened. Its WAVE audio file was not found beside the TJA.");
  }
  await restoreEditorSliderSession();
  checkpoint();
  return true;
}

let _uiPrefSaveTimer = null;
function persistHitClickOffset(valMs, immediate = false) {
  const clamped = Math.max(-250, Math.min(250, Math.round(Number(valMs) || 0)));
  state.hitClickOffsetMs = clamped;
  try {
    localStorage.setItem("taikolab-hit-click-offset-ms", String(clamped));
  } catch (_e) {}
  const send = () => {
    fetch("/api/ui-preferences", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ hit_click_offset_ms: clamped }),
    }).catch(() => {});
  };
  clearTimeout(_uiPrefSaveTimer);
  if (immediate) send();
  else _uiPrefSaveTimer = setTimeout(send, 250);
}

function persistUndoHistoryLimit(limitVal) {
  const clamped = Math.max(5, Math.min(100, Math.round(Number(limitVal) || 50)));
  state.maxEditHistory = clamped;
  trimUndoHistory();
  updateUndoButtons();
  fetch("/api/ui-preferences", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ undo_history_limit: clamped }),
  }).catch(() => {});
}

function applyUiTheme() {
  document.body.dataset.theme = "taiko-dark";
  try { localStorage.setItem("taikolab-theme","taiko-dark"); } catch (_e) {}
}

let editorWebviewZoom = 1.0;
const MIN_EDITOR_WEBVIEW_ZOOM = 0.25;
const MAX_EDITOR_WEBVIEW_ZOOM = 5.0;
const EDITOR_WEBVIEW_ZOOM_STEP = 0.1;

function renderWebviewZoomControls() {
  const label = `${Math.round(editorWebviewZoom * 100)}%`;
  document.querySelectorAll(".webview-zoom-level").forEach((output) => {
    output.textContent = label;
  });
  document.querySelectorAll('[data-webview-zoom="out"]').forEach((button) => {
    button.disabled = editorWebviewZoom <= MIN_EDITOR_WEBVIEW_ZOOM;
  });
  document.querySelectorAll('[data-webview-zoom="in"]').forEach((button) => {
    button.disabled = editorWebviewZoom >= MAX_EDITOR_WEBVIEW_ZOOM;
  });
}

async function applyEditorWebviewZoom(factor, persist = true) {
  const numericFactor = Number(factor);
  if (!Number.isFinite(numericFactor)) {
    throw new TypeError("WebView zoom must be a finite number.");
  }
  const zoom = Math.max(
    MIN_EDITOR_WEBVIEW_ZOOM,
    Math.min(MAX_EDITOR_WEBVIEW_ZOOM, numericFactor),
  );
  if (typeof window.taikolabSetZoomFactor === "function") {
    const bridgeResponse = await window.taikolabSetZoomFactor(zoom);
    const result = Array.isArray(bridgeResponse) ? bridgeResponse[0] : bridgeResponse;
    if (!result || result.ok !== true) {
      throw new Error(result?.error || "The embedded WebView did not confirm the zoom change.");
    }
    document.documentElement.style.zoom = "";
  } else {
    document.documentElement.style.zoom = `${zoom * 100}%`;
  }
  editorWebviewZoom = zoom;
  try {
    localStorage.setItem("taikolab-editor-webview-zoom", String(zoom));
  } catch (error) {
    console.error("Could not save WebView zoom to local storage:", error);
  }
  renderWebviewZoomControls();
  if (persist) persistDisplayPreference({ ui_editor_webview_zoom: zoom });
}

document.querySelectorAll("[data-webview-zoom]").forEach((button) => {
  button.addEventListener("click", async () => {
    const action = button.dataset.webviewZoom;
    const nextZoom = action === "reset"
      ? 1.0
      : editorWebviewZoom + (action === "in" ? EDITOR_WEBVIEW_ZOOM_STEP : -EDITOR_WEBVIEW_ZOOM_STEP);
    try {
      await applyEditorWebviewZoom(nextZoom);
    } catch (error) {
      console.error("Could not change WebView zoom:", error);
      showToast(`Could not change WebView zoom: ${error.message || error}`);
    }
  });
});

function persistDisplayPreference(patch) {
  fetch("/api/ui-preferences", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  })
    .then((response) => {
      if (!response.ok) throw new Error(`Preference save failed (${response.status}).`);
    })
    .catch((error) => {
      console.error("Could not save UI preferences:", error);
    });
}

async function loadUiPreferences() {
  const inp = document.getElementById("hitClickOffsetMs");
  const histInp = document.getElementById("undoHistoryLimitInput");
  let val = 0;
  let histLimit = 50;
  let webviewZoom = 1.0;
  try {
    const cached = localStorage.getItem("taikolab-hit-click-offset-ms");
    if (cached !== null && cached !== "") val = Math.round(Number(cached) || 0);
  } catch (_e) {}
  try {
    const cachedZoom = Number(localStorage.getItem("taikolab-editor-webview-zoom") ?? localStorage.getItem("taikolab-webview-zoom"));
    if (Number.isFinite(cachedZoom) && cachedZoom > 0) webviewZoom = cachedZoom;
  } catch (_e) {}
  try {
    const res = await fetch("/api/ui-preferences");
    if (res.ok) {
      const data = await res.json();
      if (typeof data.hit_click_offset_ms === "number") {
        val = Math.round(data.hit_click_offset_ms);
      }
      if (typeof data.undo_history_limit === "number") {
        histLimit = Math.max(5, Math.min(100, Math.round(data.undo_history_limit)));
      }
      if (typeof (data.ui_editor_webview_zoom ?? data.ui_webview_zoom) === "number") webviewZoom = data.ui_editor_webview_zoom ?? data.ui_webview_zoom;
    }
  } catch (_e) {}
  val = Math.max(-250, Math.min(250, val));
  state.hitClickOffsetMs = val;
  state.maxEditHistory = histLimit;
  if (inp) inp.value = String(val);
  if (histInp) histInp.value = String(histLimit);
  applyUiTheme();
  try {
    await applyEditorWebviewZoom(webviewZoom, false);
  } catch (error) {
    console.error("Could not restore WebView zoom:", error);
    showToast(`Could not restore WebView zoom: ${error.message || error}`);
  }
  updateUndoButtons();
}


// --- Top Menu Bar Wiring ---
function closeAllMenus() {
  document.querySelectorAll(".menu-dropdown").forEach((m) => m.classList.add("hidden"));
  document.querySelectorAll(".menu-trigger").forEach((t) => t.classList.remove("open"));
}

document.querySelectorAll(".menu-trigger").forEach((trigger) => {
  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    const targetId = trigger.dataset.menu;
    const menu = document.getElementById(targetId);
    const wasHidden = menu.classList.contains("hidden");
    closeAllMenus();
    if (wasHidden) {
      menu.classList.remove("hidden");
      trigger.classList.add("open");
      if (targetId === "menuFile") {
        const mAttach = document.getElementById("menuAttachAudio");
        if (mAttach) mAttach.classList.toggle("hidden", !state.importId);
      }
    }
  });
});
document.querySelectorAll(".menu-settings-dropdown").forEach((d) => {
  d.addEventListener("click", (e) => e.stopPropagation());
});
document.addEventListener("click", closeAllMenus);

const wireMenuClick = (menuBtnId, targetBtnId, directFn = null) => {
  const el = document.getElementById(menuBtnId);
  if (!el) return;
  el.addEventListener("click", () => {
    closeAllMenus();
    if (directFn) directFn();
    else if (targetBtnId) document.getElementById(targetBtnId)?.click();
  });
};

wireMenuClick("menuSaveProject", "btnSaveProject");
wireMenuClick("menuOpenProject", "btnOpenProject");
wireMenuClick("menuOpenTja", null, () => document.getElementById("tjaFileInput")?.click());
wireMenuClick("menuRecovery", null, () => {
  if(editorBusy||state.rebuildInFlight||state.tapArmed)return showToast("Finish the current editor operation first.");
  wavesurfer?.pause();
  window.TaikoRecovery.open(()=>refreshSongAndProjectDropdown());
});
wireMenuClick("menuExportChart", "btnExport");
wireMenuClick("menuAttachAudio", "btnAttachTjaAudio");
wireMenuClick("menuDeleteChart", "btnDeleteSong");
wireMenuClick("menuUndo", null, undoEdit);
wireMenuClick("menuRedo", null, redoEdit);
wireMenuClick("menuCopy", "btnCopySelection");
wireMenuClick("menuPaste", "btnPasteSelection");
wireMenuClick("menuFlip", "btnFlipSelection");
wireMenuClick("menuDeleteSel", "btnDeleteSelection");
wireMenuClick("menuResetCourse", "btnResetEdits");
wireMenuClick("menuToggleSliders", "btnToggleChartControls");
wireMenuClick("menuSectionMatrix", "btnOpenSectionMatrix");
function editorNavigationMap(){
  const course=getActiveCourse();
  if(!course?.measures?.length)return null;
  const delta=state.importId?0:(state.data?.overrides?.global_offset_ms||0)/1000;
  const map=createLaneTimeMap(course,m=>m.start_sec+delta,m=>m.end_sec+delta,currentGlobalHighwaySpeed(),Boolean(state.importId));
  return TaikoNavigation.monotonic(map)?map:null;
}
function selectionFilterScope(kind,course){
  if(kind==="all")return {note:()=>true,roll:()=>true};
  if(kind==="selection")return {note:n=>state.selectedKeys.has(n.key),roll:r=>state.selectedRollKeys.has(r.startKey)};
  let range;
  if(kind==="section"){
    const sec=selectedSectionRange();if(!sec)return null;
    range=sec.map(t=>t+sectionDisplayOffset());
  }else{
    const map=state.laneTimeMap,canvas=document.getElementById("taikoCanvas");
    if(!TaikoNavigation.monotonic(map)||!map.zoom)return null;
    range=[0,canvas.clientWidth].map(x=>TaikoNavigation.timeAtDistance(map.originDistance+(x-map.hitX)*DEFAULT_HIGHWAY_SPEED/map.zoom,map));
  }
  if(!range||!range.every(Number.isFinite))return null;
  const [lo,hi]=range;
  return {note:n=>n.time>=lo-1e-8&&n.time<hi-1e-8,roll:r=>r.start<hi&&r.end>lo};
}
function applyAdvancedSelection(invert=false){
  if(!selectionOperationReady())return;
  const course=getActiveCourse();if(!course)return;
  const scopeName=document.getElementById("advancedSelectionScope").value;
  if(invert&&scopeName==="selection")return showToast("Choose course, section or visible range for inversion.");
  const scope=selectionFilterScope(scopeName,course);
  if(!scope)return showToast("Choose a valid selection range.");
  const {notes,rolls}=computeFlattenedEvents(course);
  const kind=document.getElementById("advancedSelectionKind").value;
  const subdivision=burstSelectionGrid();
  const nth=Number(document.getElementById("advancedSelectionNth").value)||2;
  const sourceFilter=!invert&&["addedHits","addedBursts","sourceHits"].includes(kind);
  let reference=null;
  if(sourceFilter){
    reference=TaikoNavigation.referenceClassification(notes,course.measures,state.data?.analysis_summary?.selection_source_spans,state.referenceHits,state.data?.overrides||{});
    if(reference.error)return showToast(reference.error+" Selection unchanged.");
    if(!reference.source.size)return showToast("No matching MIDI source anchors; classification unreliable. Selection unchanged.");
  }
  const matched=invert?notes.filter(n=>n.key&&!n.identityAmbiguous&&scope.note(n)&&!state.selectedKeys.has(n.key)):
    TaikoNavigation.matchingNotes(notes,scope.note,course.measures,rolls,kind,subdivision,nth,includeEighthBursts(),reference);
  const rollMatches=(invert||kind==="rolls"||kind==="all")?rolls.filter(r=>r.startKey&&!r.identityAmbiguous&&scope.roll(r)&&(!invert||!state.selectedRollKeys.has(r.startKey))):[];
  selectionOverwriteRange=null; // A filter is not a continuous overwrite span.
  state.selectedKeys=new Set(matched.map(n=>n.key));
  state.selectedRollKeys=new Set(rollMatches.map(r=>r.startKey));
  updateSelectionUI();
  showToast(`${state.selectedKeys.size} hit(s), ${state.selectedRollKeys.size} roll(s) selected. Chart unchanged.`+(sourceFilter?" Approximate MIDI comparison"+(reference.unknown?"; "+reference.unknown+" unclassified hits":"")+".":""));
}
function fitEditorLane(kind){
  if(!selectionOperationReady())return;
  const course=getActiveCourse(),map=editorNavigationMap();
  if(!course||!map)return showToast("Fit requires a forward-scrolling chart.");
  let start,end;
  if(kind==="song"){start=0;end=Math.max(getChartDuration(),map.segments.at(-1).end);}
  else if(kind==="section"){
    const sec=selectedSectionRange();if(!sec)return showToast("Choose a song section first.");
    [start,end]=sec.map(t=>t+sectionDisplayOffset());
  }else{
    const {notes,rolls}=computeFlattenedEvents(course);
    const selected=notes.filter(n=>state.selectedKeys.has(n.key));
    const selectedRolls=rolls.filter(r=>state.selectedRollKeys.has(r.startKey));
    const values=[...selected.map(n=>n.time),...selectedRolls.flatMap(r=>[r.start,r.end])];
    if(!values.length)return showToast("Select notes or rolls first.");
    start=Math.min(...values);end=Math.max(...values);
    // A single hit (or very short group) fits its enclosing measure.
    if(end-start<.10){
      const segment=map.segments[laneSegmentIndexAtTime(start,map)];
      if(segment){start=segment.start;end=segment.end;}
    }
  }
  start=Math.max(0,start);
  if(!(end>start))return showToast("Nothing to fit.");
  const zoom=document.getElementById("laneZoom"),canvas=document.getElementById("taikoCanvas");
  const distance=laneDistanceAtTime(end,map)-laneDistanceAtTime(start,map);
  const value=TaikoNavigation.fitZoom(distance,canvas.clientWidth,110,DEFAULT_HIGHWAY_SPEED,Number(zoom.min),Number(zoom.max),Number(zoom.step)||1);
  if(value===null)return showToast("Unable to fit the selected range.");
  if(wavesurfer?.isPlaying())wavesurfer.pause();
  zoom.value=String(value);
  seekToSec(start);
  scheduleEditorSliderSessionSave();
  showToast(value===Number(zoom.min)?"Fit at minimum zoom; long charts may extend past the viewport.":"Highway fit: "+kind+".");
}
function panEditorLane(event){
  const drag=state.drag;if(drag?.kind!=="pan"||drag.pointerId!==event.pointerId)return;
  const canvas=event.currentTarget,rect=canvas.getBoundingClientRect();
  drag.moved=drag.moved||Math.hypot(event.clientX-drag.startClientX,event.clientY-drag.startClientY)>5;
  if(!drag.moved)return;
  const dx=(event.clientX-drag.startClientX)*canvas.clientWidth/Math.max(1,rect.width);
  const target=TaikoNavigation.timeAtDistance(drag.originDistance-dx*DEFAULT_HIGHWAY_SPEED/drag.zoom,drag.map);
  if(!Number.isFinite(target))return;
  drag.target=Math.max(0,Math.min(getChartDuration(),target));
  if(!drag.frame)drag.frame=requestAnimationFrame(()=>{
    drag.frame=0;
    if(state.drag===drag&&drag.data===state.data)seekToSec(drag.target);
  });
  event.preventDefault();
}
function finishEditorPan(event,commit){
  const drag=state.drag;if(drag?.kind!=="pan")return false;
  if(event.pointerId!==drag.pointerId)return true;
  if(drag.frame)cancelAnimationFrame(drag.frame);
  state.drag=null;
  if(commit&&drag.data===state.data){
    const moved=drag.moved||Math.hypot(event.clientX-drag.startClientX,event.clientY-drag.startClientY)>5;
    if(moved&&drag.moved&&Number.isFinite(drag.target))seekToSec(drag.target);
    else if(!moved&&drag.hit&&drag.course===getActiveCourse()&&selectionOperationReady())eraseSingleHighwayHit(drag.hit);
  }
  event.currentTarget.style.cursor="default";
  event.preventDefault();
  return true;
}

function adjustLaneZoom(direction) {
  const zoom = document.getElementById("laneZoom");
  const step=Number(zoom.step)||1,old=Number(zoom.value);
  let next=Math.round(old*(direction>0?1.17:1/1.17)/step)*step;
  if(next===old)next=old+(direction>0?step:-step);
  zoom.value = String(Math.max(Number(zoom.min), Math.min(Number(zoom.max), next)));
  scheduleEditorSliderSessionSave();
}
wireMenuClick("menuZoomIn", null, () => adjustLaneZoom(1));
wireMenuClick("menuZoomOut", null, () => adjustLaneZoom(-1));
wireMenuClick("menuWaveFit", "btnWaveFit");
wireMenuClick("menuShortcuts", "btnHelp");

const undoHistInput = document.getElementById("undoHistoryLimitInput");
if (undoHistInput) {
  undoHistInput.addEventListener("change", (e) => {
    const clamped = Math.max(5, Math.min(100, Math.round(Number(e.target.value) || 50)));
    e.target.value = String(clamped);
    persistUndoHistoryLimit(clamped);
    showToast(`Undo history limit set to ${clamped}`);
  });
  undoHistInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") e.currentTarget.blur();
  });
}

const hitClickOffsetInput = document.getElementById("hitClickOffsetMs");
if (hitClickOffsetInput) {
  hitClickOffsetInput.addEventListener("input", (e) => {
    persistHitClickOffset(e.target.value, false);
  });
  hitClickOffsetInput.addEventListener("change", (e) => {
    const clamped = Math.max(-250, Math.min(250, Math.round(Number(e.target.value) || 0)));
    e.target.value = String(clamped);
    persistHitClickOffset(clamped, true);
  });
  hitClickOffsetInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") e.currentTarget.blur();
  });
}

async function init() {
  await loadUiPreferences();
  const importId = new URLSearchParams(window.location.search).get("import_id");
  if (importId) {
    await loadImportedTja(importId);
    requestAnimationFrame(drawLoop);
    return;
  }

  const songs = await refreshSongAndProjectDropdown();
  if (new URLSearchParams(window.location.search).has("empty")) {
    updateBuilderBackLink(null);
    editorField("songSelect").selectedIndex = -1;
    editorField("songModeBadge").textContent = "Choose a song";
    editorField("btnDeleteSong").disabled = true;
    requestAnimationFrame(drawLoop);
    return;
  }
  let requested = new URLSearchParams(window.location.search).get("song");
  if (!requested) {
    try { requested = localStorage.getItem(ACTIVE_WORKSPACE_KEY); } catch (_) {}
  }
  if (requested) {
    const songSelect = document.getElementById("songSelect");
    if ([...songSelect.options].some((option) => option.value === requested)) {
      songSelect.value = requested;
    }
    if (requested.startsWith("project:")) await loadSavedProject(requested.slice(8));
    else if (songs.some(s => s.song_id === requested)) await loadSong(requested);
    else {
      editorField("songSelect").selectedIndex = -1;
      updateBuilderBackLink(null);
      showToast(`Workspace unavailable: ${requested}. Choose a song.`);
    }
  } else if (songs.length > 0) {
    const preferred = songs.find((s) => s.song_id === "dumpweed")?.song_id || songs[0].song_id;
    document.getElementById("songSelect").value = preferred;
    await loadSong(preferred);
  }
  consumeArrangementStudioHandoff();
  requestAnimationFrame(drawLoop);
}

// --- 60fps Scrolling Taiko Playfield & WebAudio Hitsound Loop ---
// --- Lightweight development FPS HUD (toggle with F8) ---
const TAIKOLAB_DEV_FPS = (() => {
  let enabled = false;
  let overlay = null;
  let lastTimestamp = null;
  let lastReportTimestamp = 0;
  let drawStart = 0;
  let lastAudioTime = null;

  const samples = [];
  const drawSamples = [];
  const audioSamples = [];

  function addSample(list, timestamp, ms) {
    if (Number.isFinite(ms) && ms >= 0 && ms < 1000) {
      list.push({ at: timestamp, ms });
    }
  }

  function prune(list, cutoff) {
    while (list.length && list[0].at < cutoff) list.shift();
  }

  function stats(list) {
    if (!list.length) return null;

    const values = list.map(s => s.ms);
    const sorted = values.slice().sort((a, b) => a - b);

    return {
      avg: values.reduce((a, b) => a + b, 0) / values.length,
      max: sorted[sorted.length - 1],
      p95: sorted[Math.min(sorted.length - 1, Math.ceil(sorted.length * 0.95) - 1)],
      count: values.length,
      slow: values.filter(v => v > 8).length
    };
  }

  function getAudioTime() {
    try {
      return typeof getCurrentTimeSec === "function" ? getCurrentTimeSec() : null;
    } catch {
      return null;
    }
  }

  function isPlaying() {
    try {
      return !!wavesurfer?.isPlaying();
    } catch {
      return false;
    }
  }

  function collect() {
    return {
      raf: stats(samples),
      draw: stats(drawSamples),
      audio: stats(audioSamples)
    };
  }

  function buildDisplay() {
    const s = collect();

    if (!s.raf) return "F8 DIAGNOSTICS — measuring...";

    return [
      "rAF  " + (1000 / s.raf.avg).toFixed(1) +
        " FPS | avg " + s.raf.avg.toFixed(2) +
        " ms | p95 " + s.raf.p95.toFixed(2) + " ms",
      "Slow " + s.raf.slow + "/" + s.raf.count +
        " (>8ms) | max " + s.raf.max.toFixed(2) + " ms",
      "Draw " + (s.draw ? s.draw.avg.toFixed(2) : "--") +
        " ms avg | " + (s.draw ? s.draw.max.toFixed(2) : "--") + " ms max",
      "Audio Δ " + (s.audio ? s.audio.avg.toFixed(2) : "--") +
        " ms avg | " + (s.audio ? s.audio.max.toFixed(2) : "--") + " ms max",
      "F9 visual smoothing: " + (HIGHWAY_VISUAL_CLOCK.enabled ? "ON" : "OFF"),
      "CLICK: COPY | SHIFT+CLICK: TOGGLE SMOOTHING"
    ].join("\n");
  }

  function buildSnapshot() {
    const s = collect();
    const audioTime = getAudioTime();
    const speed = document.getElementById("speedSelect")?.value || "unknown";

    return [
      "TAIKOLAB HIGHWAY DIAGNOSTICS",
      "Timestamp: " + new Date().toISOString(),
      "Playback: " + (isPlaying() ? "Playing" : "Paused"),
      "Playback speed: " + speed,
      "Chart time: " + (Number.isFinite(audioTime) ? audioTime.toFixed(3) + "s" : "unavailable"),
      "Device pixel ratio: " + window.devicePixelRatio,
      "Highway visual smoothing: " + (HIGHWAY_VISUAL_CLOCK.enabled ? "ON" : "OFF"),
      "Raw audio clock unchanged reads: " + HIGHWAY_VISUAL_CLOCK.unchangedReads + "/" +
        HIGHWAY_VISUAL_CLOCK.rawSampleCount + " (" +
        (HIGHWAY_VISUAL_CLOCK.rawSampleCount
          ? (100 * HIGHWAY_VISUAL_CLOCK.unchangedReads / HIGHWAY_VISUAL_CLOCK.rawSampleCount).toFixed(1)
          : "0.0") + "%)",
      "Visual correction: " + HIGHWAY_VISUAL_CLOCK.lastCorrectionMs.toFixed(3) +
        " ms | phase error: " + HIGHWAY_VISUAL_CLOCK.lastErrorMs.toFixed(3) + " ms",
      "",
      "REQUEST ANIMATION FRAME",
      s.raf
        ? "FPS: " + (1000 / s.raf.avg).toFixed(2) +
          " | Average: " + s.raf.avg.toFixed(3) +
          " ms | P95: " + s.raf.p95.toFixed(3) +
          " ms | Max: " + s.raf.max.toFixed(3) +
          " ms | >8ms: " + s.raf.slow + "/" + s.raf.count
        : "Not enough samples",
      "",
      "DRAW LOOP EXECUTION",
      s.draw
        ? "Average: " + s.draw.avg.toFixed(3) +
          " ms | Max: " + s.draw.max.toFixed(3) +
          " ms | Samples: " + s.draw.count
        : "Not enough samples",
      "",
      "AUDIO CLOCK MOVEMENT",
      s.audio
        ? "Average: " + s.audio.avg.toFixed(3) +
          " ms | Max: " + s.audio.max.toFixed(3) +
          " ms | Samples: " + s.audio.count
        : "Not enough samples"
    ].join("\n");
  }

  function render() {
    if (overlay) overlay.textContent = buildDisplay();
  }

  async function copySnapshot() {
    const snapshot = buildSnapshot();

    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(snapshot);
      } else {
        throw new Error("Clipboard API unavailable");
      }
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = snapshot;
      textarea.style.cssText = "position:fixed;left:-9999px;top:0";
      document.body.appendChild(textarea);
      textarea.select();

      const copied = document.execCommand("copy");
      textarea.remove();

      if (!copied) {
        overlay.textContent = "COPY FAILED";
        return;
      }
    }

    overlay.textContent = "COPIED TO CLIPBOARD";
    setTimeout(render, 1000);
  }

  function toggle() {
    enabled = !enabled;
    lastTimestamp = null;
    lastReportTimestamp = 0;
    lastAudioTime = null;

    samples.length = 0;
    drawSamples.length = 0;
    audioSamples.length = 0;

    if (enabled) {
      overlay = document.createElement("div");
      overlay.id = "taikolab-dev-fps";
      overlay.style.cssText = [
        "position:fixed",
        "top:8px",
        "right:10px",
        "z-index:2147483647",
        "padding:8px 11px",
        "background:rgba(10,14,22,.94)",
        "border:1px solid #52627a",
        "border-radius:5px",
        "color:#8fffc0",
        "font:12px Consolas,monospace",
        "pointer-events:auto",
        "cursor:pointer",
        "white-space:pre",
        "line-height:1.5",
        "user-select:none",
        "box-shadow:0 2px 10px rgba(0,0,0,.4)"
      ].join(";");

      overlay.title = "Click to copy highway diagnostics";
      overlay.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();

        if (event.shiftKey) {
          toggleHighwayVisualSmoothing();
        } else {
          copySnapshot();
        }
      });
      overlay.textContent = "F8 DIAGNOSTICS — measuring...";
      document.body.appendChild(overlay);
    } else {
      overlay?.remove();
      overlay = null;
    }
  }

  function update(timestamp) {
    if (!enabled || !Number.isFinite(timestamp)) return;

    if (lastTimestamp !== null) {
      const interval = timestamp - lastTimestamp;
      if (interval > 0 && interval < 1000) {
        addSample(samples, timestamp, interval);
      }
    }

    lastTimestamp = timestamp;

    const playing = isPlaying();
    const audioTime = getAudioTime();

    if (playing && Number.isFinite(audioTime)) {
      if (lastAudioTime !== null) {
        const delta = (audioTime - lastAudioTime) * 1000;
        if (delta > 0 && delta <= 250) {
          addSample(audioSamples, timestamp, delta);
        }
      }
      lastAudioTime = audioTime;
    } else {
      lastAudioTime = null;
    }

    const cutoff = timestamp - 2000;
    prune(samples, cutoff);
    prune(drawSamples, cutoff);
    prune(audioSamples, cutoff);
  }

  function begin() {
    if (enabled) drawStart = performance.now();
  }

  function end() {
    if (!enabled || !drawStart) return;

    const now = performance.now();
    addSample(drawSamples, now, now - drawStart);
    drawStart = 0;

    if (now - lastReportTimestamp >= 500) {
      lastReportTimestamp = now;
      render();
    }
  }

  window.addEventListener("keydown", (event) => {
    if (editorShortcutBlocked(event) || (event.code !== "F8" && event.key !== "F8") || event.repeat) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    toggle();
  }, true);

  document.getElementById("menuFpsHud").addEventListener("click",()=>{closeAllMenus();toggle();});
  return { update, begin, end };
})();
// --- End development FPS HUD ---

function drawLoop(rafTimestamp) {
  TAIKOLAB_DEV_FPS.update(rafTimestamp);
  TAIKOLAB_DEV_FPS.begin();
  const canvas = document.getElementById("taikoCanvas");
  const ctx = canvas.getContext("2d");
  const W = canvas.clientWidth;
  const H = canvas.clientHeight;
  const pixelRatio = window.devicePixelRatio || 1;
  const pixelWidth = Math.round(W * pixelRatio);
  const pixelHeight = Math.round(H * pixelRatio);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }
  ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  const hitX = 110;
  const chartY = Math.round(H * 0.36);
  const ghostY = Math.round(H * 0.76);
  const laneZoom = parseFloat(document.getElementById("laneZoom").value || String(DEFAULT_LANE_ZOOM));

  const blackHighway = true;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = blackHighway ? "#111111" : "#161a22";
  ctx.fillRect(0, 32, W, H - 48);
  ctx.fillStyle = blackHighway ? "#090909" : "#121720";
  ctx.fillRect(0, ghostY - 28, W, H - ghostY + 4);
  ctx.strokeStyle = blackHighway ? "#303030" : "#2a303d";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, ghostY - 40);
  ctx.lineTo(W, ghostY - 40);
  ctx.stroke();

  ctx.strokeStyle = state.tapArmed ? "#e12d39" : (blackHighway ? "#676767" : "#5a657d");
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.arc(hitX, chartY, 32.5, 0, Math.PI * 2);
  ctx.stroke();

  const course = getVisibleChartBuilderPreview()?.chart?.courses.find(c => c.difficulty === document.getElementById("diffSelect").value) || getActiveCourse();
  if (!course) resetChartMetronome();
  const curT = getCurrentTimeSec();
  const highwayT = getHighwayDisplayTime(curT, rafTimestamp);
  const dur = getChartDuration();
  document.getElementById("timeReadout").textContent = `${fmtTime(curT)} / ${fmtTime(dur)}`;

  const speedHudEl = document.getElementById("lblActualSpeedHud");
  if (speedHudEl && course && course.measures.length > 0) {
    const offsetDeltaHud = state.importId ? 0.0 : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
    const curM = course.measures.find((m) => curT >= m.start_sec + offsetDeltaHud && curT < m.end_sec + offsetDeltaHud) || course.measures[0];
    const secMult = curM.scroll ?? 1.0;
    const effSpeed = effectiveHighwaySpeedForMeasure(
      curM,
      currentGlobalHighwaySpeed(),
      Boolean(state.importId)
    );
    const zoomPct = Math.round((laneZoom / DEFAULT_LANE_ZOOM) * 100);
    speedHudEl.textContent = `Eff: ${Math.round(effSpeed)} (${secMult.toFixed(2)}x | Zoom ${zoomPct}%)`;
  }

  const scroll = document.getElementById("laneScroll");
  if (scroll && !state.scrubbingLane) {
    const maxVal = Math.max(0.01, dur);
    if (Math.abs(Number(scroll.max) - maxVal) > 0.05) {
      scroll.max = String(maxVal);
    }
    scroll.value = String(Math.min(maxVal, curT));
  }

  if (state.loopSection && wavesurfer && wavesurfer.isPlaying()) {
    const sec = state.data?.overrides?.sections?.[state.selectedSectionIdx];
    const sectionEnd = sec ? Math.min(sec.end_sec, getSectionTrimLimitSec()) : 0;
    if (sec && curT >= sectionEnd) {
      seekToSec(sec.start_sec);
    }
  }

  state.hitScreenItems = [];
  state.slotScreenItems = [];
  state.rollScreenItems = [];
  state.measureScreenItems = [];
  state.barlineScreenItems = [];
  state.laneTimeMap = null;

  if (course) {

    const { notes, rolls } = getRenderFlattenedEvents(course);

    if (wavesurfer && wavesurfer.isPlaying()) {
      const prevT = state.lastPlayTime;
      const playbackRate = parseFloat(document.getElementById("speedSelect").value || "1") || 1;
      const clickOffsetSec = (state.hitClickOffsetMs || 0) / 1000.0;
      const lookaheadSec = 0.025 * playbackRate;

      if (curT < prevT || (curT - prevT) >= 0.15) {
        state.lastAudioSchedTime = curT;
      } else if (state.lastAudioSchedTime === null) {
        state.lastAudioSchedTime = prevT;
      }

      const winStart = state.lastAudioSchedTime;
      const winEnd = curT + lookaheadSec;
      if (winEnd > winStart) {
        if (document.getElementById("chkHitsounds").checked) {
          for (const n of notes) {
            const triggerT = n.time + clickOffsetSec;
            if (triggerT >= winStart && triggerT < winEnd) {
              const delaySec = Math.max(0, (triggerT - curT) / playbackRate);
              playTaikoSound(n.code, delaySec);
            }
          }
        }
        if (document.getElementById("chkReferenceClicks").checked && curT > prevT && (curT - prevT) < 0.15) {
          for (const hit of state.referenceHits) {
            if (hit.time_sec > prevT && hit.time_sec <= curT) {
              playReferenceSound(hit.drum_class);
            }
          }
        }
        state.lastAudioSchedTime = winEnd;
      }
    } else {
      state.lastAudioSchedTime = null;
    }
    state.lastPlayTime = curT;

    const offsetDelta = state.importId ? getImportedOffsetDeltaSec() : (state.data.overrides.global_offset_ms || 0) / 1000.0;
    const snapOn = document.getElementById("snapToggle").checked;
    const gridChoice = document.getElementById("editGrid").value;
    const previewTimes = state.gridPreviewTimes;

    const mStartAt = (m, idx) => {
      if (previewTimes && previewTimes.length === course.measures.length + 1) {
        return previewTimes[idx] + offsetDelta;
      }
      return state.importId ? m.start_sec : m.start_sec + offsetDelta;
    };
    const mEndAt = (m, idx) => {
      if (previewTimes && previewTimes.length === course.measures.length + 1) {
        return previewTimes[idx + 1] + offsetDelta;
      }
      return state.importId ? m.end_sec : m.end_sec + offsetDelta;
    };

    updateChartMetronome(course, mStartAt, mEndAt, offsetDelta);
    state.laneTimeMap = createLaneTimeMap(
      course,
      mStartAt,
      mEndAt,
      currentGlobalHighwaySpeed(),
      Boolean(state.importId)
    );
    state.laneTimeMap.currentTime = highwayT;
    state.laneTimeMap.zoom = laneZoom;
    state.laneTimeMap.hitX = hitX;
    state.laneTimeMap.originDistance = laneDistanceAtTime(highwayT, state.laneTimeMap);
    const xForTime = (time) => laneScreenXForTime(time, state.laneTimeMap);
    drawTimingReview(ctx,xForTime,W,ghostY);
    const isVisibleX = (x, margin = 30) => x >= -margin && x <= W + margin;
    const isVisibleSpan = (x1, x2, margin = 30) => (
      Math.max(x1, x2) >= -margin && Math.min(x1, x2) <= W + margin
    );
    const screenMeasures = new Map();
    let lastBarLabelEnd = -Infinity;
    const lockedAnchorBars=new Set(alignmentAnchors().map(a=>alignmentChartIndex(a)));

    for (let idx = 0; idx < course.measures.length; idx++) {
      const m = course.measures[idx];
      const mStart = mStartAt(m, idx);
      const mEnd = mEndAt(m, idx);

      const xBar = xForTime(mStart);
      const xEnd = xForTime(mEnd);
      if (!isVisibleSpan(xBar, xEnd)) continue;
      const screenMeasure = {
        mIdx: m.measure_idx,
        x1: xBar,
        x2: xEnd,
        start: mStart,
        end: mEnd,
        grid: m.notes.length,
        numerator: m.numerator,
        denominator: m.denominator,
        free_timing: Boolean(m.free_timing),
      };
      state.measureScreenItems.push(screenMeasure);
      screenMeasures.set(m.measure_idx, screenMeasure);

      const L = m.notes.length;
      const mDur = mEnd - mStart;
      const focus = state.historyFocus;
      if (focus && focus.data === state.data && focus.until > performance.now() && focus.difficulty === course.difficulty &&
          m.measure_idx >= focus.first && m.measure_idx <= focus.last) {
        ctx.fillStyle = "rgba(100, 190, 235, 0.16)";
        ctx.fillRect(Math.min(xBar,xEnd), 32, Math.abs(xEnd-xBar), ghostY-70);
        ctx.strokeStyle = "#76c4ed";
        ctx.strokeRect(Math.min(xBar,xEnd), 32, Math.abs(xEnd-xBar), ghostY-70);
      }
      if (snapOn && !m.free_timing) {
        const spec = TaikoEditorCorrectness.gridSpec(m, gridChoice);
        const subdivisions = spec ? spec.den : L;
        const stride = spec ? spec.step : 1;
        const stepPx = (xEnd - xBar) / subdivisions;

        if (Math.abs(stepPx * stride) >= 6) {
          for (let s = stride; s < subdivisions; s += stride) {
            const sx = xBar + s * stepPx;
            const isBeat = (s * m.numerator) % subdivisions === 0;
            ctx.strokeStyle = blackHighway ? (isBeat ? "#343434" : "#202020") : (isBeat ? "#2b3342" : "#1c222e");
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(sx, 42);
            ctx.lineTo(sx, ghostY - 38);
            ctx.stroke();
          }
        } else {
          const beatStepPx = (xEnd - xBar) / Math.max(1, m.numerator);
          for (let b = 1; Math.abs(beatStepPx) >= 5 && b < m.numerator; b++) {
            const bx = xBar + b * beatStepPx;
            ctx.strokeStyle = blackHighway ? "#343434" : "#2b3342";
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(bx, 42);
            ctx.lineTo(bx, ghostY - 38);
            ctx.stroke();
          }
        }
      }

      if (m.gogo) {
        ctx.fillStyle = "rgba(255, 140, 58, 0.08)";
        ctx.fillRect(Math.min(xBar, xEnd), 32, Math.max(1, Math.abs(xEnd - xBar)), ghostY - 72);
      }
      const isPinned = state.gridAnchorIdx === idx;
      const isLocked = lockedAnchorBars.has(idx);
      const isGridTool = state.activeTool === "grid";
      ctx.strokeStyle = isLocked ? "#76d5f1" : isPinned
        ? "#3ddc84"
        : isGridTool
          ? "#ffd06b"
          : m.barline_off
            ? "rgba(90, 100, 120, 0.35)"
            : (state.data.overrides.custom_downbeats?.length >= 2 || state.data.overrides.barline_times?.length)
              ? "#8a6d29"
              : (blackHighway ? "#4c4c4c" : "#3a4254");
      ctx.lineWidth = isPinned || isLocked ? 3 : 2;
      if (m.barline_off && !isPinned && !isLocked && !isGridTool) ctx.setLineDash([4, 6]);
      ctx.beginPath();
      ctx.moveTo(xBar, 32);
      ctx.lineTo(xBar, H - 12);
      ctx.stroke();
      ctx.setLineDash([]);

      // Ruler handles remain available in every placement tool.
      ctx.fillStyle = isPinned ? "#3ddc84" : isGridTool ? "#ffd06b" : "#85734a";
      ctx.fillRect(xBar - 4, 24, 8, 12);
      state.barlineScreenItems.push({ barIdx: idx, x: xBar, time: mStart });

      const displayBpm = previewTimes
        ? (240.0 * m.numerator) / (m.denominator * Math.max(0.05, mDur))
        : m.bpm;
      ctx.fillStyle = isLocked ? "#76d5f1" : isPinned ? "#3ddc84" : "#8b95a8";
      ctx.font = "11px monospace";
      const barLabel = Math.abs(xEnd-xBar) < 115
        ? `#${m.measure_idx}${isLocked ? " [LOCK]" : isPinned ? " [PIN]" : ""}`
        : `#${m.measure_idx} ${m.free_timing ? "FREE (OFF-GRID)" : `${Math.round(displayBpm)}bpm ${m.numerator}/${m.denominator}`}${isLocked ? " [LOCK]" : isPinned ? " [PIN]" : ""}`;
      if (xBar + 6 >= lastBarLabelEnd || isPinned || isLocked) {
        ctx.fillText(barLabel,xBar+6,18);
        lastBarLabelEnd = xBar+6+ctx.measureText(barLabel).width+8;
        /* STUDIO_SOURCE_TRACE_BEGIN */
        const roles=course.source_bar_trace?.[m.measure_idx];
        if(roles?.length){
          const short={drums:"DR",bass:"BASS",guitar:"GTR",keys:"KEYS",vocals:"VOX",percussion:"PERC",other:"OTHER",audio_fill:"AUDIO ROLL"};
          const tag="· "+roles.map(r=>short[r]||r).join("+");
          const width=ctx.measureText(tag).width;
          if(lastBarLabelEnd+width+8<=xEnd){
            ctx.fillStyle=roles.includes("audio_fill")?"#eab565":"#83c0e8";
            ctx.fillText(tag,lastBarLabelEnd,18);lastBarLabelEnd+=width+8;
          }
        }
        /* STUDIO_SOURCE_TRACE_END */
      }

      for (let s = 0; s < L; s++) {
        const st = mStart + (s / L) * mDur;
        const sx = xForTime(st);
        state.slotScreenItems.push({
          x: sx,
          y: chartY,
          mIdx: m.measure_idx,
          sIdx: s,
          grid: L,
          code: m.notes[s],
          key: editKey(m.measure_idx, s, L),
        });
      }
    }


    if (course.measures.length > 0) {
      const lastIdx = course.measures.length;
      const endT = mEndAt(course.measures[lastIdx - 1], lastIdx - 1);
      const xLast = xForTime(endT);
      if (isVisibleX(xLast)) {
        const isPinnedEnd = state.gridAnchorIdx === lastIdx;
        {
          ctx.strokeStyle = isPinnedEnd ? "#3ddc84" : state.activeTool==="grid" ? "#ffd06b" : "#85734a";
          ctx.lineWidth = isPinnedEnd ? 3 : state.activeTool==="grid" ? 2 : 1;
          ctx.beginPath();
          ctx.moveTo(xLast, 32);
          ctx.lineTo(xLast, H - 12);
          ctx.stroke();
          ctx.fillStyle = isPinnedEnd ? "#3ddc84" : state.activeTool==="grid" ? "#ffd06b" : "#85734a";
          ctx.fillRect(xLast - 4, 24, 8, 12);
        }
        state.barlineScreenItems.push({ barIdx: lastIdx, x: xLast, time: endT });
      }
    }

    const previewPos = (mIdx, sIdx, grid, origTime) => {
      if (!previewTimes || previewTimes.length !== course.measures.length + 1) return origTime;
      const start = previewTimes[mIdx] + offsetDelta;
      const end = previewTimes[mIdx + 1] + offsetDelta;
      return start + (sIdx / grid) * (end - start);
    };


    for (const r of rolls) {
      const rStart = previewPos(r.mIdx, r.sIdx, r.grid, r.start);
      const rEnd = previewPos(r.endMIdx, r.endSIdx, r.endGrid, r.end);
      const spans = laneScreenSpansBetween(rStart, rEnd, state.laneTimeMap);
      if (!spans.some((span) => isVisibleSpan(span.x1, span.x2, 40))) continue;
      const x1 = xForTime(rStart);
      const x2 = xForTime(rEnd);
      const isSelected = state.selectedRollKeys.has(r.startKey);
      const color = r.kusudama ? "#ff8c3a" : r.balloon ? "#be68ec" : "#f5b935";
      const barH = r.kusudama ? 36 : r.big ? 34 : 28;
      const barY = chartY - barH / 2;

      ctx.fillStyle = color;
      ctx.globalAlpha = isSelected ? 1 : 0.86;
      for (const span of spans) {
        const barW = Math.max(1, span.right - span.left);
        ctx.fillRect(span.left, barY, barW, barH);
        if (r.kusudama) {
          ctx.strokeStyle = "#ffe066";
          ctx.lineWidth = 2;
          ctx.strokeRect(span.left + 2, barY + 2, Math.max(1, barW - 4), barH - 4);
        }
      }
      ctx.globalAlpha = 1;
      if (isSelected) {
        ctx.strokeStyle = "#3ddc84";
        ctx.lineWidth = 2.5;
        for (const span of spans) {
          ctx.strokeRect(span.left, barY, Math.max(1, span.right - span.left), barH);
        }
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(x1 - 2, barY - 2, 4, barH + 4);
        ctx.fillRect(x2 - 2, barY - 2, 4, barH + 4);
      }
      ctx.fillStyle = blackHighway ? "#101010" : "#101319";
      ctx.font = "bold 11px sans-serif";
      ctx.fillText(
        r.kusudama ? "BALL (9)" : r.balloon ? "BALLOON" : r.big ? "BIG ROLL" : "ROLL",
        Math.min(x1, x2) + 6,
        chartY + 4
      );

      state.rollScreenItems.push({
        x1,
        x2,
        spans,
        y: chartY,
        startKey: r.startKey,
        endKey: r.endKey,
        roll: r,
      });
    }


    for (let i = notes.length - 1; i >= 0; i--) {
      const n = notes[i];
      const nTime = previewPos(n.mIdx, n.sIdx, n.grid, n.time);
      const measure = screenMeasures.get(n.mIdx);
      if (!measure) continue;
      const x = measure.x1 + (n.sIdx / n.grid) * (measure.x2 - measure.x1);
      if (!isVisibleX(x, 40)) continue;
      const isBig = n.code === 3 || n.code === 4;
      const rad = Math.max(isBig ? 3 : 2, (isBig ? 25 : 18.75) * Math.min(1,laneZoom/180));
      const isSelected = state.selectedKeys.has(n.key);

      ctx.fillStyle = NOTE_COLORS[n.code];
      ctx.beginPath();
      ctx.arc(x, chartY, rad, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = isSelected ? "#3ddc84" : "#ffffff";
      ctx.lineWidth = isSelected ? Math.min(4,rad) : Math.min(2.5,rad*.5);
      ctx.stroke();

      if (isSelected) {
        ctx.strokeStyle = "rgba(61, 220, 132, 0.55)";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, chartY, rad + 5, 0, Math.PI * 2);
        ctx.stroke();
      }

      state.hitScreenItems.push({
        x,
        y: chartY,
        r: rad + Math.min(7,rad),
        time: nTime,
        mIdx: n.mIdx,
        sIdx: n.sIdx,
        grid: n.grid,
        code: n.code,
        key: n.key,
      });
    }


    ctx.fillStyle = snapOn ? "#b5c1d3" : "#F74828";
    ctx.font = "bold 11px sans-serif";
    ctx.fillText(snapOn ? "PLAYABLE CHART" : "PLAYABLE CHART — OFF-GRID (FREE PLACEMENT)", 12, 45);
    if (!snapOn && state.hoverX !== null && state.hoverY !== null && state.hoverY >= 32 && state.hoverY <= ghostY - 38 && !state.drag && !["select", "erase", "grid"].includes(state.activeTool)) {
      const hp = pointFromPointer(state.hoverX);
      if (hp) {
        const hx = xForTime(hp.time);
        ctx.strokeStyle = "rgba(104, 192, 192, 0.75)";
        ctx.lineWidth = 1.5;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, 38);
        ctx.lineTo(hx, ghostY - 38);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }
    ctx.fillStyle = "#8895a8";
    const referenceTrack=instrumentReferenceTracks.find(t=>t.id===instrumentReferenceId);
    ctx.fillText(instrumentReferenceId==="off"?"MIDI REFERENCE OFF":referenceTrack?("MIDI · "+referenceTrack.name.toUpperCase()):"MIDI GHOST REFERENCE",12,ghostY-30);
    drawDifficultyGhost(ctx,xForTime,W,H,ghostY);
    if(instrumentReferenceId!=="drums")drawInstrumentReference(ctx,xForTime,W,ghostY,laneZoom);
    if(instrumentReferenceId==="drums")for (const hit of state.referenceHits) {
      const x = xForTime(hit.time_sec);
      if (!isVisibleX(x, 10)) continue;
      const kick = hit.drum_class === "kick";
      const snare = hit.drum_class === "snare";
      ctx.fillStyle = kick ? "#72c8a4" : snare ? "#d29cff" : "#8792a3";
      ctx.globalAlpha = 0.90;
      const ghostRadius = Math.max(2,9*Math.min(1,laneZoom/180));
      ctx.beginPath();
      if (kick) {
        ctx.arc(x, ghostY, ghostRadius, 0, Math.PI * 2);
      } else {
        ctx.moveTo(x, ghostY - ghostRadius);
        ctx.lineTo(x + ghostRadius, ghostY);
        ctx.lineTo(x, ghostY + ghostRadius);
        ctx.lineTo(x - ghostRadius, ghostY);
        ctx.closePath();
      }
      ctx.fill();
      ctx.globalAlpha = 1;
    }
    if (instrumentReferenceId==="drums" && state.referenceHits.length === 0) {
      ctx.fillStyle = "#707b8d";
      ctx.fillText("No aligned MIDI drum events are available for this song.", 190, ghostY + 4);
    }

    if (state.drag) {
      const drag = state.drag;
      if (drag.kind === "barline" && state.gridStatusText) {
        ctx.fillStyle = "rgba(17, 22, 28, 0.92)";
        ctx.strokeStyle = "#ffd06b";
        ctx.lineWidth = 1;
        const bx = Math.min(W - 250, Math.max(12, drag.currentX + 12));
        ctx.fillRect(bx, 42, 236, 24);
        ctx.strokeRect(bx, 42, 236, 24);
        ctx.fillStyle = "#ffd06b";
        ctx.font = "11px monospace";
        ctx.fillText(state.gridStatusText, bx + 8, 58);
      } else if (drag.kind === "marquee" && drag.moved) {
        const mx1 = Math.min(drag.startX, drag.currentX);
        const mx2 = Math.max(drag.startX, drag.currentX);
        const my1 = Math.max(34, Math.min(drag.startY, drag.currentY));
        const my2 = Math.min(ghostY - 40, Math.max(drag.startY, drag.currentY, my1 + 24));
        ctx.fillStyle = "rgba(44, 168, 232, 0.16)";
        ctx.fillRect(mx1, my1, mx2 - mx1, my2 - my1);
        ctx.strokeStyle = "#2ca8e8";
        ctx.lineWidth = 1.5;
        ctx.setLineDash([4, 3]);
        ctx.strokeRect(mx1, my1, mx2 - mx1, my2 - my1);
        ctx.setLineDash([]);
      } else if (drag.kind === "group-move" && drag.moved && drag.currentPoint) {
        const delta = groupDragStepDelta(drag.startPoint, drag.currentPoint);
        const course = getActiveCourse();
        ctx.save();
        ctx.strokeStyle = "#3ddc84";
        ctx.lineWidth = 2;
        ctx.setLineDash([4, 3]);
        if (delta && Math.abs(delta) <= 256) {
          for (const n of state.hitScreenItems) {
            if (!state.selectedKeys.has(n.key)) continue;
            const dest = shiftCoursePosition(course, n.mIdx, n.sIdx, n.grid, delta);
            if (!dest) continue;
            ctx.beginPath();
            ctx.arc(xForTime(dest.time), n.y, Math.max(3, n.r - 2), 0, Math.PI * 2);
            ctx.stroke();
          }
          for (const r of state.rollScreenItems) {
            if (!state.selectedRollKeys.has(r.startKey)) continue;
            const v = r.roll;
            const a = shiftCoursePosition(course, v.mIdx, v.sIdx, v.grid, delta);
            const b = shiftCoursePosition(course, v.endMIdx, v.endSIdx, v.endGrid, delta);
            if (!a || !b) continue;
            for (const span of laneScreenSpansBetween(a.time, b.time, state.laneTimeMap))
              ctx.strokeRect(span.left, chartY - 14, Math.max(1, span.right - span.left), 28);
          }
        }
        ctx.restore();
      } else if (drag.currentPoint) {
        const point = drag.currentPoint;
        const x = xForTime(point.time);
        if (
          (drag.kind === "add" && ["5", "6", "7", "9"].includes(state.activeTool)) ||
          drag.kind === "roll-resize"
        ) {
          const startT = drag.kind === "roll-resize"
            ? (drag.edge === "start" ? point.time : drag.roll.roll.start)
            : drag.startPoint.time;
          const endT = drag.kind === "roll-resize"
            ? (drag.edge === "end" ? point.time : drag.roll.roll.end)
            : point.time;
          const spans = laneScreenSpansBetween(startT, endT, state.laneTimeMap);
          const isKusudama = drag.kind === "roll-resize" ? drag.roll.roll.kusudama : state.activeTool === "9";
          const isBalloon = drag.kind === "roll-resize" ? drag.roll.roll.balloon : state.activeTool === "7";
          ctx.fillStyle = isKusudama ? "rgba(255, 140, 58, 0.40)" : isBalloon ? "rgba(190, 104, 236, 0.35)" : "rgba(245, 185, 53, 0.35)";
          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 1.5;
          for (const span of spans) {
            ctx.fillRect(span.left, chartY - 14, Math.max(1, span.right - span.left), 28);
            ctx.strokeRect(span.left, chartY - 14, Math.max(1, span.right - span.left), 28);
          }
        } else {
          ctx.strokeStyle = "#ffffff";
          ctx.setLineDash([5, 4]);
          ctx.beginPath();
          ctx.moveTo(x, 42);
          ctx.lineTo(x, ghostY - 38);
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }
    }
  }

  TAIKOLAB_DEV_FPS.end();
  requestAnimationFrame(drawLoop);
}

function subdivisionsForMeasure(measure) {
  const snap = document.getElementById("snapToggle").checked;
  const gridValue = document.getElementById("editGrid").value;
  if (!snap || measure.free_timing) return 240;
  return TaikoEditorCorrectness.gridSpec(measure, gridValue)?.den || 16;
}

function editGridStride(measure) {
  if (!document.getElementById("snapToggle").checked || measure.free_timing) return 1;
  return TaikoEditorCorrectness.gridSpec(measure, document.getElementById("editGrid").value)?.step || 1;
}
function pointFromPointer(x, referenceTime = getCurrentTimeSec()) {
  const measures = state.measureScreenItems;
  const result = laneMeasureAtX(x, referenceTime);
  if (!result) return null;
  let { measure } = result;
  const position = result.position;
  let subdivisions = subdivisionsForMeasure(measure);
  let stride = editGridStride(measure);
  let numerator = Math.round(position * subdivisions / stride) * stride;

  if (numerator >= subdivisions) {
    const nextMeasure = measures.find((item) => item.mIdx === measure.mIdx + 1);
    if (nextMeasure) {
      measure = nextMeasure;
      subdivisions = subdivisionsForMeasure(measure);
      numerator = 0;
    } else {
      numerator = Math.floor((subdivisions - 1) / stride) * stride;
    }
  }
  numerator = Math.max(0, numerator);
  const snappedPosition = numerator / subdivisions;
  const time = measure.start + snappedPosition * (measure.end - measure.start);
  return {
    mIdx: measure.mIdx,
    numerator,
    denominator: subdivisions,
    position: snappedPosition,
    time,
    key: editKey(measure.mIdx, numerator, subdivisions),
  };
}

function pointForTime(time) {
  const course = getActiveCourse();
  if (!course || !course.measures.length) return null;
  const offset = state.importId ? 0.0 : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
  const measure = course.measures.find(
    (m) => time >= m.start_sec + offset && time < m.end_sec + offset
  );
  if (!measure) return null;
  const start = measure.start_sec + offset;
  const end = measure.end_sec + offset;
  const position = (time - start) / (end - start);
  const subdivisions = subdivisionsForMeasure(measure);
  const stride = editGridStride(measure);
  const numerator = Math.max(0, Math.min(Math.floor((subdivisions-1)/stride)*stride,
    Math.round(position * subdivisions / stride)*stride));
  const snappedPosition = numerator / subdivisions;
  return {
    mIdx: measure.measure_idx,
    numerator,
    denominator: subdivisions,
    position: snappedPosition,
    time: start + snappedPosition * (end - start),
    key: editKey(measure.measure_idx, numerator, subdivisions),
  };
}

function endpointFromRoll(rollItem, isEnd) {
  const r = rollItem.roll;
  const mIdx = isEnd ? r.endMIdx : r.mIdx;
  const sIdx = isEnd ? r.endSIdx : r.sIdx;
  const grid = isEnd ? r.endGrid : r.grid;
  const time = isEnd ? r.end : r.start;
  return {
    mIdx,
    numerator: sIdx,
    denominator: grid,
    position: sIdx / grid,
    time,
    key: editKey(mIdx, sIdx, grid),
  };
}

function shiftCoursePosition(course, mIdx, sIdx, grid, stepDelta) {
  if (!course || !course.measures[mIdx] || stepDelta === 0) return null;
  const offset = state.importId ? 0.0 : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
  let curM = mIdx;
  let curNum = sIdx;
  let curDen = grid;
  const steps = Math.abs(stepDelta);
  const dir = stepDelta > 0 ? 1 : -1;

  for (let step = 0; step < steps; step++) {
    const measure = course.measures[curM];
    const stepDen = subdivisionsForMeasure(measure);
    let workDen = lcm(curDen, stepDen);
    if (workDen > 256) {
      curNum = Math.round((curNum / curDen) * 64);
      curDen = 64;
      workDen = lcm(curDen, stepDen);
      if (workDen > 256) workDen = stepDen;
    }
    const curSlot = Math.round((curNum / curDen) * workDen);
    const deltaSlots = dir * Math.max(1, Math.round(workDen * editGridStride(measure) / stepDen));
    const nextSlot = curSlot + deltaSlots;

    if (nextSlot >= 0 && nextSlot < workDen) {
      curNum = nextSlot;
      curDen = workDen;
    } else if (nextSlot >= workDen) {
      if (curM + 1 >= course.measures.length) return null;
      const remFrac = (nextSlot - workDen) / workDen;
      curM += 1;
      const nextStepDen = subdivisionsForMeasure(course.measures[curM]);
      const nextDen = lcm(workDen, nextStepDen) <= 256 ? lcm(workDen, nextStepDen) : nextStepDen;
      curDen = nextDen;
      curNum = Math.min(nextDen - 1, Math.max(0, Math.round(remFrac * nextDen)));
    } else {
      if (curM - 1 < 0) return null;
      const remFrac = 1 + nextSlot / workDen;
      curM -= 1;
      const prevStepDen = subdivisionsForMeasure(course.measures[curM]);
      const prevDen = lcm(workDen, prevStepDen) <= 256 ? lcm(workDen, prevStepDen) : prevStepDen;
      curDen = prevDen;
      curNum = Math.min(prevDen - 1, Math.max(0, Math.round(remFrac * prevDen)));
    }
  }

  const d = gcd(curNum, curDen);
  const finalNum = curNum / d;
  const finalDen = curDen / d;
  const targetM = course.measures[curM];
  const mStart = targetM.start_sec + offset;
  const mEnd = targetM.end_sec + offset;
  const position = finalNum / finalDen;
  return {
    mIdx: curM,
    numerator: finalNum,
    denominator: finalDen,
    position,
    time: mStart + position * (mEnd - mStart),
    key: editKey(curM, finalNum, finalDen),
  };
}

function findBarlineAt(x) {
  let line=null, best=BARLINE_HIT_PX;
  for (const item of state.barlineScreenItems) {
    const distance=Math.abs(item.x-x);
    if (distance<=best) {line=item;best=distance;}
  }
  return line;
}

// Keep the playable note band available for placement, even on a downbeat.
function gridBarlineAt(x,y,height,note,roll) {
  if(note||roll||y<0||y>height)return null;
  const chartY=Math.round(height*.36);
  const gridTarget=state.activeTool==="grid" || y<=36 || Math.abs(y-chartY)>36;
  return gridTarget ? findBarlineAt(x) : null;
}
function pinHighwayBar(index) {
  if(!timingEditAllowed())return;
  state.gridAnchorIdx=index;
  document.getElementById("alignmentBarNumber").value=String(index);
  updateGridUI();
  const time=getBaseBarlinesForCourse(getActiveCourse())[index];
  if(getSharedTailTrimCutoffs().some(t=>Math.abs(t-time)<=.025)){
    chooseHighwayTailCutoff();
    tailChoiceManual=true;
  }
}
function handleBarlineDoubleClick(event) {
  if(event.button!==0||event.ctrlKey||event.metaKey||!selectionOperationReady())return;
  const rect=event.currentTarget.getBoundingClientRect();
  const x=event.clientX-rect.left,y=event.clientY-rect.top;
  const note=findNoteAt(x,y),roll=note?null:findRollAt(x,y);
  const line=gridBarlineAt(x,y,rect.height,note,roll);
  if(!line)return;
  event.preventDefault();
  pinHighwayBar(line.barIdx);
}

function findNoteAt(x, y) {
  // Larger notes can overlap at slow highway speeds. Use the closest
  // visible center, not array order; ties favor the last-painted note.
  let item=null,best=Infinity;
  for(const candidate of state.hitScreenItems){
    const distance=Math.hypot(candidate.x-x,candidate.y-y);
    if(distance<=candidate.r&&distance<=best){item=candidate;best=distance;}
  }
  if (!item) return null;
  const identity = resolveRenderedEditIdentity(item.mIdx, item.sIdx, item.grid, item.code);
  return { ...item, key: identity.key, identityAmbiguous: identity.ambiguous };
}

function findRollAt(x, y) {
  const item = state.rollScreenItems.find((candidate) => (
    y >= candidate.y - 20 && y <= candidate.y + 20
      && candidate.spans.some((span) => x >= span.left - 6 && x <= span.right + 6)
  ));
  if (!item?.roll) return item || null;
  const roll = item.roll;
  const startCode = roll.kusudama ? 9 : roll.balloon ? 7 : roll.big ? 6 : 5;
  const startIdentity = resolveRenderedEditIdentity(roll.mIdx, roll.sIdx, roll.grid, startCode);
  const endIdentity = resolveRenderedEditIdentity(roll.endMIdx, roll.endSIdx, roll.endGrid, 8);
  return {
    ...item,
    startKey: startIdentity.key,
    endKey: endIdentity.key,
    identityAmbiguous: startIdentity.ambiguous || endIdentity.ambiguous,
  };
}

function sameNoteEditPosition(item, point) {
  const itemGrid = Number(item?.grid);
  const pointNumerator = Number(point?.numerator);
  const pointDenominator = Number(point?.denominator);
  return Boolean(
    item && point &&
    item.mIdx === point.mIdx &&
    Number.isInteger(item.sIdx) &&
    Number.isInteger(itemGrid) && itemGrid > 0 &&
    Number.isInteger(pointNumerator) &&
    Number.isInteger(pointDenominator) && pointDenominator > 0 &&
    item.sIdx * pointDenominator === pointNumerator * itemGrid
  );
}
function setSingleEdit(point, code, sourceKey = null) {
  if (!state.data || !point) return;
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }
  const existing = state.hitScreenItems.find((item) => sameNoteEditPosition(item, point));
  let existingIdentity = null;
  if (existing) {
    existingIdentity = resolveRenderedEditIdentity(existing.mIdx, existing.sIdx, existing.grid, existing.code);
    if (existingIdentity.ambiguous) {
      showToast("Multiple manual note positions collapse onto this display slot. Rebuild the chart before editing it.");
      return;
    }
    if (existingIdentity.key !== sourceKey && code !== 0 && sourceKey) {
      showToast("That chart position already has a note.");
      return;
    }
  }
  saveUndoPoint(code === 0 ? "Erase Note" : "Place Note");
  const patch = {};
  if (sourceKey && sourceKey !== point.key) {
    patch[sourceKey] = 0;
  }
  if (existingIdentity?.key && existingIdentity.key !== point.key && !sourceKey) {
    patch[existingIdentity.key] = 0;
  }
  patch[point.key] = code;
  Object.assign(state.data.overrides.note_edits, patch);
  applyOptimisticNotePatch(patch);
  if (code === 0) {
    clearSelection();
  } else {
    setSingleNoteSelection(point.key);
  }
  finishLocalNoteEdit();
}

function setRollSpan(start, end, code, existingRoll = null) {
  if (!state.data || !start || !end) return;
  if (end.time < start.time) [start, end] = [end, start];
  if (end.time - start.time < 0.03) {
    showToast("A roll needs a visible start and end. Drag across at least one grid step.");
    return;
  }
  if (start.key === end.key) {
    showToast("Roll start and end must land on different grid slots.");
    return;
  }
  const course = getActiveCourse();
  const { rolls } = computeFlattenedEvents(course);
  const offset = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000;
  const overlaps = rolls.some((roll) => {
    if (
      existingRoll &&
      roll.mIdx === existingRoll.roll.mIdx &&
      roll.sIdx === existingRoll.roll.sIdx
    ) return false;
    return start.time < roll.end && end.time > roll.start;
  });
  if (overlaps) {
    showToast("Rolls cannot overlap. Move the new span outside the existing roll.");
    return;
  }

  saveUndoPoint("Edit Roll");
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }
  const patch = {};
  // Explicitly erase any notes between start and end (including endpoints)
  for (const measure of course.measures) {
    const measureStart = measure.start_sec + offset;
    const duration = measure.end_sec - measure.start_sec;
    for (let slot = 0; slot < measure.notes.length; slot++) {
      const time = measureStart + (slot / measure.notes.length) * duration;
      if (time >= start.time - 0.005 && time <= end.time + 0.005) {
        patch[editKey(measure.measure_idx, slot, measure.notes.length)] = 0;
      }
    }
  }
  if (existingRoll) {
    patch[existingRoll.startKey] = 0;
    patch[existingRoll.endKey] = 0;
  }
  patch[start.key] = code;
  patch[end.key] = 8;
  Object.assign(state.data.overrides.note_edits, patch);
  applyOptimisticNotePatch(patch);

  const difficulty = document.getElementById("diffSelect").value;
  const isPopRoll = (r) => Boolean(r.balloon || r.kusudama);
  if (code === 7 || code === 9) {
    if (!state.data.overrides.balloon_counts_by_course) {
      state.data.overrides.balloon_counts_by_course = {};
    }
    const counts = getEffectiveBalloonCounts(course, difficulty);
    if (!existingRoll) {
      const insertIdx = rolls.filter((roll) => isPopRoll(roll) && roll.start < start.time - 1e-6).length;
      const countInput = document.getElementById("balloonCount");
      const rawCount = Number(countInput.value || "10");
      const balloonCount = Number.isFinite(rawCount)
        ? Math.max(1, Math.min(1000, Math.round(rawCount)))
        : 10;
      countInput.value = String(balloonCount);
      counts.splice(insertIdx, 0, balloonCount);
      state.data.overrides.balloon_counts_by_course[difficulty] = counts;
    } else if (isPopRoll(existingRoll.roll)) {
      const oldIdx = orderedBalloonKeys(course).indexOf(existingRoll.startKey);
      const otherBalloons = rolls.filter(
        (roll) => isPopRoll(roll) && !(roll.mIdx === existingRoll.roll.mIdx && roll.sIdx === existingRoll.roll.sIdx)
      );
      const newIdx = otherBalloons.filter((roll) => roll.start < start.time - 1e-6).length;
      if (oldIdx >= 0 && oldIdx < counts.length && oldIdx !== newIdx) {
        const [movedCount] = counts.splice(oldIdx, 1);
        counts.splice(newIdx, 0, movedCount);
        state.data.overrides.balloon_counts_by_course[difficulty] = counts;
      }
    }
  }
  setSingleRollSelection(start.key);
  finishLocalNoteEdit();
}

function removeRoll(item) {
  if (!state.data || !item) return;
  saveUndoPoint("Delete Roll");
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }
  const courseBeforeRemoval = getActiveCourse();
  const balloonIndexBeforeRemoval = (item.roll.balloon || item.roll.kusudama) ? orderedBalloonKeys(courseBeforeRemoval).indexOf(item.startKey) : -1;
  const patch = {
    [item.startKey]: 0,
    [item.endKey]: 0,
  };
  Object.assign(state.data.overrides.note_edits, patch);
  applyOptimisticNotePatch(patch);
  if (item.roll.balloon || item.roll.kusudama) {
    const course = getActiveCourse();
    const difficulty = document.getElementById("diffSelect").value;
    if (!state.data.overrides.balloon_counts_by_course) {
      state.data.overrides.balloon_counts_by_course = {};
    }
    const counts = getEffectiveBalloonCounts(course, difficulty);
    const index = balloonIndexBeforeRemoval;
    if (index >= 0 && index < counts.length) counts.splice(index, 1);
    state.data.overrides.balloon_counts_by_course[difficulty] = counts;
  }
  clearSelection();
  finishLocalNoteEdit();
}

function deleteSelection() {
  if (!state.data || !hasSelection()) return;
  const course = getActiveCourse();
  if (!course) return;
  const { notes, rolls } = computeFlattenedEvents(course);
  const selectedNotes = notes.filter((n) => state.selectedKeys.has(n.key));
  const selectedRolls = rolls.filter((r) => state.selectedRollKeys.has(r.startKey));
  if (selectedNotes.some((n) => n.identityAmbiguous) || selectedRolls.some((r) => r.identityAmbiguous)) {
    showToast("Multiple manual note positions collapse onto this display slot. Rebuild the chart before editing it.");
    return;
  }
  if (selectedNotes.length === 0 && selectedRolls.length === 0) {
    clearSelection();
    return;
  }

  saveUndoPoint("Delete Selection");
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }
  const patch = {};
  for (const n of selectedNotes) {
    patch[n.key] = 0;
  }
  for (const r of selectedRolls) {
    patch[r.startKey] = 0;
    patch[r.endKey] = 0;
  }

  const deletedBalloons = selectedRolls.filter((r) => r.balloon || r.kusudama);
  if (deletedBalloons.length > 0) {
    const difficulty = document.getElementById("diffSelect").value;
    if (!state.data.overrides.balloon_counts_by_course) {
      state.data.overrides.balloon_counts_by_course = {};
    }
    const counts = getEffectiveBalloonCounts(course, difficulty);
    const balloonOrder = orderedBalloonKeys(course);
    const removeIndices = deletedBalloons
      .map((r) => balloonOrder.indexOf(r.startKey))
      .filter((idx) => idx >= 0)
      .sort((a, b) => b - a);
    for (const idx of removeIndices) {
      if (idx < counts.length) counts.splice(idx, 1);
    }
    state.data.overrides.balloon_counts_by_course[difficulty] = counts;
  }

  Object.assign(state.data.overrides.note_edits, patch);
  applyOptimisticNotePatch(patch);
  clearSelection();
  finishLocalNoteEdit();
}

function copySelection() {
  if (!state.data || !hasSelection()) return;
  const course = getActiveCourse();
  if (!course) return;
  const { notes, rolls } = computeFlattenedEvents(course);
  const selectedNotes = notes.filter((n) => state.selectedKeys.has(n.key));
  const selectedRolls = rolls.filter((r) => state.selectedRollKeys.has(r.startKey));
  if (selectedNotes.some((n) => n.identityAmbiguous) || selectedRolls.some((r) => r.identityAmbiguous)) {
    showToast("Cannot copy a display slot containing multiple manual positions.");
    return;
  }
  if (!selectedNotes.length && !selectedRolls.length) return;

  const anchorUnits = Math.min(
    ...selectedNotes.map((n) => n.mIdx + n.sIdx / n.grid),
    ...selectedRolls.map((r) => r.mIdx + r.sIdx / r.grid)
  );
  const difficulty = document.getElementById("diffSelect").value;
  const counts = getEffectiveBalloonCounts(course, difficulty);
  const balloonOrder = orderedBalloonKeys(course);

  state.clipboard = {
    notes: selectedNotes.map((n) => ({
      relUnit: n.mIdx + n.sIdx / n.grid - anchorUnits,
      code: n.code,
      grid: n.grid,
    })),
    rolls: selectedRolls.map((r) => {
      const hasPop = Boolean(r.balloon || r.kusudama);
      const bIdx = hasPop ? balloonOrder.indexOf(r.startKey) : -1;
      return {
        relStart: r.mIdx + r.sIdx / r.grid - anchorUnits,
        relEnd: r.endMIdx + r.endSIdx / r.endGrid - anchorUnits,
        code: r.kusudama ? 9 : r.balloon ? 7 : r.big ? 6 : 5,
        grid: r.grid,
        balloonCount: bIdx >= 0 ? (counts[bIdx] ?? 10) : 10,
      };
    }),
  };
  updateSelectionUI();
  showToast(`Copied ${selectedNotes.length} note(s) and ${selectedRolls.length} roll(s)`);
}

function unitToMeasureFraction(course, totalUnit, preferredGrid) {
  const mIdx = Math.floor(totalUnit + 1e-7);
  if (mIdx < 0 || mIdx >= course.measures.length) return null;
  let frac = totalUnit - mIdx;
  if (frac < 0) frac = 0;
  const m = course.measures[mIdx];
  const snapGrid = subdivisionsForMeasure(m);
  const denom = Math.min(256, Math.max(snapGrid, preferredGrid || snapGrid));
  let num = Math.round(frac * denom);
  let targetM = mIdx;
  if (num >= denom) {
    targetM += 1;
    num = 0;
  }
  if (targetM >= course.measures.length) return null;
  const d = gcd(num, denom);
  const rn = num / d;
  const rd = denom / d;
  const destM = course.measures[targetM];
  const offset = state.importId ? 0.0 : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
  const start = destM.start_sec + offset;
  const end = destM.end_sec + offset;
  return {
    mIdx: targetM,
    numerator: rn,
    denominator: rd,
    time: start + (rn / rd) * (end - start),
    key: editKey(targetM, rn, rd),
  };
}

function pasteSelection() {
  if (!state.data || !state.clipboard) return;
  const course = getActiveCourse();
  if (!course || !course.measures.length) return;
  const curT = getCurrentTimeSec();
  let anchorPt = pointForTime(curT);
  if (!anchorPt) {
    const offset = state.importId ? 0.0 : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
    const firstStart = course.measures[0].start_sec + offset;
    const mIdx = curT <= firstStart ? 0 : course.measures.length - 1;
    anchorPt = { mIdx, numerator: 0, denominator: 16, position: 0 };
  }
  const baseUnit = anchorPt.mIdx + anchorPt.position;

  const patch = {};
  const newNoteKeys = new Set();
  const newRollKeys = new Set();
  const pastedBalloons = [];
  let truncated = 0;

  for (const item of state.clipboard.notes) {
    const pos = unitToMeasureFraction(course, baseUnit + item.relUnit, item.grid);
    if (!pos) {
      truncated += 1;
      continue;
    }
    patch[pos.key] = item.code;
    newNoteKeys.add(pos.key);
  }

  for (const r of state.clipboard.rolls) {
    const pStart = unitToMeasureFraction(course, baseUnit + r.relStart, r.grid);
    const pEnd = unitToMeasureFraction(course, baseUnit + r.relEnd, r.grid);
    if (!pStart || !pEnd || pEnd.time <= pStart.time) {
      truncated += 1;
      continue;
    }
    patch[pStart.key] = r.code;
    patch[pEnd.key] = 8;
    newRollKeys.add(pStart.key);
    if (r.code === 7 || r.code === 9) {
      pastedBalloons.push({ time: pStart.time, count: r.balloonCount });
    }
  }

  if (!Object.keys(patch).length) {
    showToast("Paste target is outside the chart.");
    return;
  }

  saveUndoPoint("Paste Selection");
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }
  Object.assign(state.data.overrides.note_edits, patch);
  const { rolls: rollsBeforePaste } = computeFlattenedEvents(course);
  applyOptimisticNotePatch(patch);

  if (pastedBalloons.length > 0) {
    const difficulty = document.getElementById("diffSelect").value;
    if (!state.data.overrides.balloon_counts_by_course) {
      state.data.overrides.balloon_counts_by_course = {};
    }
    const existingCounts = getEffectiveBalloonCounts(course, difficulty);
    const rolls = rollsBeforePaste;
    const existingBalloons = rolls.filter((r) => r.balloon || r.kusudama);
    const merged = existingBalloons.map((r, idx) => ({
      time: r.start,
      count: existingCounts[idx] ?? 10,
      isNew: false,
    }));
    for (const pb of pastedBalloons) {
      merged.push({ time: pb.time, count: pb.count, isNew: true });
    }
    merged.sort((a, b) => a.time - b.time);
    state.data.overrides.balloon_counts_by_course[difficulty] = merged.map((item) => item.count);
  }

  state.selectedKeys = newNoteKeys;
  state.selectedRollKeys = newRollKeys;
  updateSelectionUI();
  finishLocalNoteEdit();
  showToast(truncated ? `Pasted selection (${truncated} item(s) past song end skipped)` : "Pasted selection");
}

function straightenGridRange() {
  if (!state.data) return;
  const course = getActiveCourse();
  if (!course || !course.measures.length) return;
  const barlines = getBaseBarlinesForCourse(course);

  let startBar = null;
  let endBar = null;
  if (state.gridAnchorIdx !== null) {
    const offset = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000.0;
    const playAudioT = getCurrentTimeSec() - offset;
    let nearestBar = 0;
    let bestDist = Infinity;
    for (let i = 0; i < barlines.length; i++) {
      const d = Math.abs(barlines[i] - playAudioT);
      if (d < bestDist) {
        bestDist = d;
        nearestBar = i;
      }
    }
    startBar = Math.min(state.gridAnchorIdx, nearestBar);
    endBar = Math.max(state.gridAnchorIdx, nearestBar);
  } else if (hasSelection()) {
    const { notes, rolls } = computeFlattenedEvents(course);
    const indices = [];
    for (const n of notes) if (state.selectedKeys.has(n.key)) indices.push(n.mIdx);
    for (const r of rolls) if (state.selectedRollKeys.has(r.startKey)) indices.push(r.mIdx, r.endMIdx);
    if (indices.length) {
      startBar = Math.min(...indices);
      endBar = Math.max(...indices) + 1;
    }
  }

  if (startBar === null || endBar === null || endBar - startBar < 2) {
    showToast("Pin a barline and move playhead across at least 2 bars (or select >= 2 bars).");
    return;
  }

  const spanStart = barlines[startBar];
  const spanEnd = barlines[endBar];
  const totalSpan = spanEnd - spanStart;
  const weights = [];
  let totalWeight = 0.0;
  for (let i = startBar; i < endBar; i++) {
    const m = course.measures[i];
    const w = m.numerator / m.denominator;
    weights.push(w);
    totalWeight += w;
  }

  let acc = 0.0;
  for (let offset = 0; offset < weights.length - 1; offset++) {
    acc += weights[offset];
    barlines[startBar + 1 + offset] = Number(
      (spanStart + (acc / totalWeight) * totalSpan).toFixed(4)
    );
  }
  if (!applyTimingBarlines(barlines, "Straighten Grid Range")) return;
  const bpm = ((240.0 * totalWeight) / totalSpan).toFixed(1);
  showToast(`Straightened bars #${startBar}–#${endBar - 1} to ${bpm} BPM`);
}

function quantizeSelectedNotes() {
  if (!state.data || !state.selectedKeys.size) return;
  if (chartBuilderDraft || state.rebuildInFlight || editorBusy || state.drag || state.tapArmed)
    return showToast("Finish the current operation first.");
  if (!document.getElementById("snapToggle").checked)
    return showToast("Enable Snap and choose a subdivision first.");
  if (state.selectedRollKeys.size) return showToast("Quantize ordinary notes separately from rolls.");
  const course = getActiveCourse();
  const {notes, rolls} = computeFlattenedEvents(course);
  const selected = notes.filter(n => state.selectedKeys.has(n.key));
  if (selected.length !== state.selectedKeys.size || selected.some(n => n.identityAmbiguous || !n.key))
    return showToast("Selection contains ambiguous or stale note positions.");
  const choice = document.getElementById("editGrid").value;
  const result = TaikoEditorCorrectness.quantizePlan(course.measures, notes, rolls, selected, choice,
    document.getElementById("diffSelect").value);
  if (result.error) return showToast(result.error);
  if (!Object.keys(result.patch).length) return showToast("Selected notes already follow this grid.");
  saveUndoPoint("Quantize notes");
  Object.assign(state.data.overrides.note_edits ||= {}, result.patch);
  applyOptimisticNotePatch(result.patch);
  state.selectedKeys = new Set(result.keys);
  finishLocalNoteEdit();
  showToast(`Quantized ${result.moved} note(s) to ${choice === "chart" ? "Auto" : "1/"+choice}. Timing unchanged.`);
}
document.getElementById("btnQuantizeNotes").addEventListener("click", quantizeSelectedNotes);

function planRemoveBigNotes(courses, range, getBarlines, resolveIdentity) {
  const changes = [], patch = {};
  for (const course of courses) {
    const times = range ? getBarlines(course) : null;
    if (range && times.length !== course.measures.length + 1) return {error:"Section timing unavailable."};
    for (const [idx,m] of course.measures.entries()) {
      const grid = m.notes.length;
      for (let slot=0; slot<grid; slot++) {
        const code = m.notes[slot];
        if (code !== 3 && code !== 4) continue;
        if (range) {
          const t = times[idx] + (times[idx+1]-times[idx])*slot/grid;
          if (t < range[0]-1e-7 || t >= range[1]-1e-7) continue;
        }
        const identity = resolveIdentity(m.measure_idx, slot, grid, code, course.difficulty);
        if (!identity.key || identity.ambiguous || Object.hasOwn(patch,identity.key)) {
          return {error:`Ambiguous note position in ${course.difficulty}, bar ${m.measure_idx}; no notes changed.`};
        }
        patch[identity.key] = code-2;
        changes.push({m,slot,code:code-2});
      }
    }
  }
  return {changes,patch};
}
async function removeBigNotes(difficulties, section = null) {
  if (!state.data || chartBuilderDraft || state.rebuildInFlight || editorBusy || state.drag || state.tapArmed) return showToast("Finish the current chart operation first.");
  if (hasPendingMatrixEdits()) return showToast("Apply or discard pending Matrix settings before removing big notes.");
  const courses = state.data.chart.courses.filter(c=>difficulties.includes(c.difficulty));
  if (!courses.length) return showToast("Select at least one difficulty.");
  const range = section ? [section.start_sec, Math.min(section.end_sec,getSectionTrimLimitSec())] : null;
  if (range && range[1]<=range[0]) return showToast("Select a valid section.");
  const plan = planRemoveBigNotes(courses,range,getBaseBarlinesForCourse,resolveRenderedEditIdentity);
  if (plan.error) return showToast(plan.error);
  if (!plan.changes.length) return showToast("No big Don/Ka in this scope.");
  const scope = courses.map(c=>COURSE_LABELS[c.difficulty] || c.difficulty).join(", ");
  const where = section ? (section.label || "Selected section") : "Whole song";
  const data = state.data, sequence = state.editSeq;
  if (!await labConfirm("Remove Big Notes?", `${where} · ${scope}: convert ${plan.changes.length} big hits to small hits. Timing, colors, rolls and balloons stay unchanged. This edits the current chart, not future generation settings.`, "Remove big notes")) return;
  if (state.data !== data || state.editSeq !== sequence || chartBuilderDraft || state.rebuildInFlight || editorBusy || hasPendingMatrixEdits()) return showToast("Chart changed; try again.");
  saveUndoPoint(`Remove Big Notes (${where} · ${scope})`);
  Object.assign(data.overrides.note_edits ||= {},plan.patch);
  // Only change existing slots; no new grid, no position rounding, no roll mutations.
  for (const item of plan.changes) item.m.notes[item.slot] = item.code;
  state.editSeq += 1;
  state.pendingRebuild = null;
  refreshLocalCourseDiagnostics();
  updateSelectionUI();
  updateUndoButtons();
  showToast(`Converted ${plan.changes.length} big hits to small hits.`);
}
function selectionOperationReady() {
  if (!state.data || chartBuilderDraft || state.rebuildInFlight || editorBusy || state.drag || state.tapArmed || hasPendingMatrixEdits()) {
    showToast("Finish or apply the current chart operation first.");
    return false;
  }
  return true;
}
function activeSelectedNotes() {
  const course=getActiveCourse();
  if(!course) return null;
  const {notes}=computeFlattenedEvents(course);
  const selected=notes.filter(n=>state.selectedKeys.has(n.key));
  if(selected.length!==state.selectedKeys.size||selected.some(n=>!n.key||n.identityAmbiguous)){
    showToast("Selection contains stale or ambiguous note positions.");return null;
  }
  return {course,selected};
}
function applySelectionColorAdjustments(shuffle=false,smallOnly=false,bigOnly=false) {
  if(!selectionOperationReady())return;
  const active=activeSelectedNotes();if(!active||!active.selected.length)return;
  const {course,selected}=active;
  const changes=smallOnly?selected.filter(n=>n.code===3||n.code===4).map(n=>({...n,newCode:n.code-2})):
    bigOnly?selected.filter(n=>n.code===1||n.code===2).map(n=>({...n,newCode:n.code+2})):
    TaikoSelectionTools.colorPlan(selected,Number(document.getElementById("selectionKa").value),shuffle,shuffle?Math.floor(Math.random()*0xffffffff):0);
  if(!changes.length)return showToast("Selection already matches this color/size setting.");
  saveUndoPoint(smallOnly?"Make selected notes small":bigOnly?"Make selected notes big":shuffle?"Shuffle selected colors":"Apply selected Ka balance");
  const ledger=state.data.overrides.note_edits ||= {};
  for(const n of changes){ledger[n.key]=n.newCode;course.measures[n.mIdx].notes[n.sIdx]=n.newCode;}
  finishLocalNoteEdit();
  showToast(`Changed ${changes.length} selected hit(s). Timing unchanged.`);
}
function applySelectionRhythm() {
  if(!selectionOperationReady())return;
  const active=activeSelectedNotes();if(!active||!active.selected.length)return;
  const {course,selected}=active;
  const choice=document.getElementById("editGrid").value;
  const amount=Number(document.getElementById("selectionComplexity").value);
  if(amount===50)return showToast("50% is neutral. Move left to simplify or right to enrich.");
  const keys=new Set(selected.map(n=>TaikoSelectionTools.key(course.difficulty,n.mIdx,n.sIdx,n.grid)));
  const finer=document.getElementById("selectionFinerGrid").checked;
  const enrichmentGrids=m=>{
    const spec=value=>TaikoEditorCorrectness.gridSpec(m,value);
    if(!finer)return [spec(choice)];
    const compound=m.denominator===8&&m.numerator>=6&&m.numerator%3===0;
    const base=choice==="chart"?(compound?24:16):Number(choice);
    const preferred=choice==="chart"&&m.notes.length>48?spec(String(base)):spec(choice);
    return [preferred,spec(String(base)),...([base*2,base*4].filter(v=>v<=64).map(v=>spec(String(v))))];
  };
  const plan=TaikoSelectionTools.complexityPlan(course,keys,amount,m=>TaikoEditorCorrectness.gridSpec(m,choice),state.data.overrides.note_edits,{enrichmentGrids});
  if(plan.error)return showToast(plan.error);
  if(!plan.changed)return showToast(amount>50?"No safe gaps between selected notes. Select a wider passage or allow finer subdivisions.":"No removable interior hits at this grid.");
  saveUndoPoint(amount<50?"Simplify selection":"Enrich selection");
  Object.assign(state.data.overrides.note_edits ||= {},plan.patch);
  for(const [i,notes] of plan.arrays)course.measures[i].notes=notes;
  for(const [key,code] of Object.entries(plan.patch)) {
    if(code)state.selectedKeys.add(key);else state.selectedKeys.delete(key);
  }
  finishLocalNoteEdit();
  showToast(`${amount<50?"Removed":"Added"} ${plan.changed} hit(s); other notes unchanged.`);
}
async function sendChartRange(section=null) {
  if(!selectionOperationReady())return;
  const source=getActiveCourse(), data=state.data, seq=state.editSeq;
  if(!source)return;
  const api=TaikoSelectionTools;
  let range, selected=null, where="Selected range";
  if(section){
    const times=getBaseBarlinesForCourse(source);
    if(times.length!==source.measures.length+1)return showToast("Section timing unavailable.");
    range={lo:api.timeUnit(times,section.start_sec),hi:api.timeUnit(times,Math.min(section.end_sec,getSectionTrimLimitSec())),inclusive:false};
    where=section.label||"Section";
    if(range.hi<=range.lo)return showToast("Section is outside the playable chart.");
  } else {
    const {notes,rolls}=computeFlattenedEvents(source);
    const hits=notes.filter(n=>state.selectedKeys.has(n.key));
    const spans=rolls.filter(r=>state.selectedRollKeys.has(r.startKey));
    if(hits.length!==state.selectedKeys.size||spans.length!==state.selectedRollKeys.size||hits.some(n=>n.identityAmbiguous)||spans.some(r=>r.identityAmbiguous))
      return showToast("Selection contains stale or ambiguous positions.");
    selected=new Set();
    const positions=[];
    const add=(m,n,d)=>{selected.add(api.key(source.difficulty,m,n,d));positions.push(m+n/d);};
    for(const n of hits)add(n.mIdx,n.sIdx,n.grid);
    for(const r of spans){add(r.mIdx,r.sIdx,r.grid);add(r.endMIdx,r.endSIdx,r.endGrid);}
    if(!positions.length)return showToast("Select notes or rolls first.");
    range={lo:Math.min(...positions),hi:Math.max(...positions),inclusive:true};
  }
  const destinations=data.chart.courses.filter(c=>c.difficulty!==source.difficulty);
  if(!destinations.length)return showToast("No other difficulty is available.");
  const chosen=await labDialog("Send to difficulty",`From ${COURSE_LABELS[source.difficulty]||source.difficulty} · ${where}. Choose the destination to overwrite at the original positions.`,
    [["cancel","Cancel"],...destinations.map(c=>[c.difficulty,COURSE_LABELS[c.difficulty]||c.difficulty,"btn-accent"])]);
  const target=destinations.find(c=>c.difficulty===chosen);
  if(!target||state.data!==data||state.editSeq!==seq||getActiveCourse()!==source||!selectionOperationReady())return;
  const plan=api.planTransfer(source,target,range,selected,data.overrides.note_edits,
    getEffectiveBalloonCounts(source,source.difficulty),getEffectiveBalloonCounts(target,target.difficulty));
  if(plan.error)return showToast(plan.error);
  if(!plan.arrays.size)return showToast("No notes to change in this range.");
  if(!await labConfirm("Replace destination notes?",
    `${where}: ${COURSE_LABELS[source.difficulty]||source.difficulty} → ${COURSE_LABELS[target.difficulty]||target.difficulty}. Replace ${plan.removed} existing ordinary hit(s) with ${plan.copied} selected/source hit(s), including rolls and rests. Other ranges and the source course are unchanged.`,
    "Replace range"))return;
  if(state.data!==data||state.editSeq!==seq||getActiveCourse()!==source||!selectionOperationReady())return;
  const snapshot=cloneEditState(`Send ${where} to ${target.difficulty.toUpperCase()}`);
  snapshot.activeDifficulty=target.difficulty;
  snapshot.selectedKeys=[];snapshot.selectedRollKeys=[];
  pushUndoSnapshot(snapshot);
  Object.assign(data.overrides.note_edits ||= {},plan.patch);
  for(const [i,notes] of plan.arrays)target.measures[i].notes=notes;
  (data.overrides.balloon_counts_by_course ||= {})[target.difficulty]=plan.counts;
  target.balloon_counts=[...plan.counts];
  finishLocalNoteEdit();
  showToast(`Replaced range in ${COURSE_LABELS[target.difficulty]||target.difficulty}. Source still selected.`);
}
function setSelectionColor(color, big = false) {
  if (!state.data || !state.selectedKeys.size || !["don", "ka"].includes(color)) return;
  if (chartBuilderDraft || state.rebuildInFlight || editorBusy || state.drag || state.tapArmed) {
    showToast("Finish the current chart operation before editing notes.");
    return;
  }
  const course = getActiveCourse();
  if (!course) return;
  const { notes } = computeFlattenedEvents(course);
  const selected = notes.filter(n => state.selectedKeys.has(n.key));
  if (selected.some(n => n.identityAmbiguous || !n.key)) {
    showToast("Cannot recolor ambiguous note positions.");
    return;
  }
  const patch = {};
  for (const n of selected) {
    if (![1, 2, 3, 4].includes(n.code)) continue;
    const code = (color === "don" ? 1 : 2) + (big ? 2 : 0);
    if (code !== n.code) patch[n.key] = code;
  }
  if (!Object.keys(patch).length) return;
  saveUndoPoint("Set " + (big ? "Big " : "") + (color === "don" ? "Don" : "Ka"));
  Object.assign(state.data.overrides.note_edits ||= {}, patch);
  applyOptimisticNotePatch(patch);
  finishLocalNoteEdit();
}

function flipSelectionColors() {
  if (!state.data || state.selectedKeys.size === 0) return;
  const course = getActiveCourse();
  if (!course) return;
  const { notes } = computeFlattenedEvents(course);
  const swap = { 1: 2, 2: 1, 3: 4, 4: 3 };
  const selectedNotes = notes.filter((n) => state.selectedKeys.has(n.key) && swap[n.code]);
  if (selectedNotes.some((n) => n.identityAmbiguous)) {
    showToast("Cannot flip notes where multiple manual positions share one display slot.");
    return;
  }
  if (selectedNotes.length === 0) return;

  saveUndoPoint("Flip Don/Ka");
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }
  const patch = {};
  for (const n of selectedNotes) {
    patch[n.key] = swap[n.code];
  }
  Object.assign(state.data.overrides.note_edits, patch);
  applyOptimisticNotePatch(patch);
  finishLocalNoteEdit();
}

function nudgeSelection(stepDelta) {
  if (!state.data || !hasSelection() || stepDelta === 0) return;
  const course = getActiveCourse();
  if (!course) return;

  const { notes, rolls } = computeFlattenedEvents(course);
  const selectedNotes = notes.filter((n) => state.selectedKeys.has(n.key));
  const selectedRolls = rolls.filter((r) => state.selectedRollKeys.has(r.startKey));
  if (selectedNotes.some((n) => n.identityAmbiguous) || selectedRolls.some((r) => r.identityAmbiguous)) {
    showToast("Cannot move notes where multiple manual positions share one display slot.");
    return;
  }
  if (selectedNotes.length !== state.selectedKeys.size || selectedRolls.length !== state.selectedRollKeys.size) {
    showToast("Selection changed; reselect the notes before moving.");
    return;
  }
  if (selectedNotes.length === 0 && selectedRolls.length === 0) return;

  const movedNotes = [];
  for (const n of selectedNotes) {
    const dest = shiftCoursePosition(course, n.mIdx, n.sIdx, n.grid, stepDelta);
    if (!dest) {
      showToast("Cannot move selection past the start or end of the chart.");
      return;
    }
    movedNotes.push({ orig: n, dest });
  }

  const movedRolls = [];
  for (const r of selectedRolls) {
    const newStart = shiftCoursePosition(course, r.mIdx, r.sIdx, r.grid, stepDelta);
    const newEnd = shiftCoursePosition(course, r.endMIdx, r.endSIdx, r.endGrid, stepDelta);
    if (!newStart || !newEnd || newEnd.time <= newStart.time) {
      showToast("Cannot move roll past the start or end of the chart.");
      return;
    }
    movedRolls.push({
      orig: r,
      newStart,
      newEnd,
      code: r.kusudama ? 9 : r.balloon ? 7 : r.big ? 6 : 5,
    });
  }

  const targetKeys = new Set();
  for (const item of movedNotes) {
    if (targetKeys.has(item.dest.key)) {
      showToast("Selection spacing is finer than the current grid; switch Grid to 1/32 or 1/64.");
      return;
    }
    targetKeys.add(item.dest.key);
  }

  const unselectedNotes = notes.filter((n) => !state.selectedKeys.has(n.key));
  for (const item of movedNotes) {
    const hitsUnselected = unselectedNotes.some(
      (u) => u.mIdx === item.dest.mIdx && Math.abs(u.sIdx / u.grid - item.dest.position) < 0.0001
    );
    if (hitsUnselected) {
      showToast("Target slot already contains an unselected note.");
      return;
    }
  }

  const unselectedRolls = rolls.filter((r) => !state.selectedRollKeys.has(r.startKey));
  for (const mr of movedRolls) {
    const overlapsUnselected = unselectedRolls.some(
      (ur) => mr.newStart.time < ur.end && mr.newEnd.time > ur.start
    );
    if (overlapsUnselected) {
      showToast("Moved roll would overlap an existing unselected roll.");
      return;
    }
    const overlapsNote = unselectedNotes.some(
      (un) => un.time > mr.newStart.time && un.time < mr.newEnd.time
    );
    if (overlapsNote) {
      showToast("Moved roll would cover an unselected note.");
      return;
    }
  }

  for (const item of movedNotes) {
    if (unselectedRolls.some(r => item.dest.time >= r.start - 1e-7 && item.dest.time <= r.end + 1e-7)) {
      showToast("Target note would overlap an unselected roll.");
      return;
    }
  }
  for (const mr of movedRolls) {
    for (const point of [mr.newStart, mr.newEnd]) {
      if (targetKeys.has(point.key) || unselectedNotes.some(n => Math.abs(n.time - point.time) < 1e-7)) {
        showToast("Moved roll endpoint would overwrite a note or another roll.");
        return;
      }
      targetKeys.add(point.key);
    }
  }
  saveUndoPoint("Move Selection");
  if (!state.data.overrides.note_edits) {
    state.data.overrides.note_edits = {};
  }

  const patch = {};
  for (const item of movedNotes) {
    patch[item.orig.key] = 0;
  }
  for (const mr of movedRolls) {
    patch[mr.orig.startKey] = 0;
    patch[mr.orig.endKey] = 0;
  }
  for (const item of movedNotes) {
    patch[item.dest.key] = item.orig.code;
  }
  for (const mr of movedRolls) {
    patch[mr.newStart.key] = mr.code;
    patch[mr.newEnd.key] = 8;
  }

  const anyBalloonMoved = movedRolls.some((mr) => mr.orig.balloon || mr.orig.kusudama);
  if (anyBalloonMoved) {
    const difficulty = document.getElementById("diffSelect").value;
    const oldOrder = orderedBalloonKeys(course);
    const oldCounts = getEffectiveBalloonCounts(course, difficulty);
    const pairs = [];
    const movedByStart = new Map(movedRolls.map((mr) => [mr.orig.startKey, mr]));
    for (let i = 0; i < oldOrder.length; i++) {
      const k = oldOrder[i];
      const count = oldCounts[i] ?? 10;
      const moved = movedByStart.get(k);
      const time = moved ? moved.newStart.time : rolls.find((r) => r.startKey === k)?.start ?? 0;
      pairs.push({ time, count });
    }
    pairs.sort((a, b) => a.time - b.time);
    if (!state.data.overrides.balloon_counts_by_course) {
      state.data.overrides.balloon_counts_by_course = {};
    }
    state.data.overrides.balloon_counts_by_course[difficulty] = pairs.map((p) => p.count);
  }

  Object.assign(state.data.overrides.note_edits, patch);
  applyOptimisticNotePatch(patch);

  state.selectedKeys = new Set(movedNotes.map((item) => item.dest.key));
  state.selectedRollKeys = new Set(movedRolls.map((mr) => mr.newStart.key));
  updateSelectionUI();

  finishLocalNoteEdit();
}

function selectMarqueeBox(x1, x2, additive) {
  const minX=Math.min(x1,x2),maxX=Math.max(x1,x2);
  const course=getActiveCourse();
  if(!course)return;
  // Only use the current visible frame. Resolve identity against current course
  // rather than trusting stale keys from a preceding undo or song.
  const prior=additive?getOverwriteRange(course):null;
  const nextNotes=new Set(additive?state.selectedKeys:[]);
  const nextRolls=new Set(additive?state.selectedRollKeys:[]);
  const {notes,rolls}=computeFlattenedEvents(course);
  const current=new Set(notes.filter(n=>n.key&&!n.identityAmbiguous).map(n=>n.key));
  const currentRolls=new Set(rolls.filter(r=>r.startKey&&!r.identityAmbiguous).map(r=>r.startKey));
  const a=laneMeasureAtX(minX),b=laneMeasureAtX(maxX);
  const u=a&&a.measure.mIdx+a.position,v=b&&b.measure.mIdx+b.position;
  const span=Number.isFinite(u)&&Number.isFinite(v)&&Math.abs(u-v)>1e-8?
    {lo:Math.min(u,v),hi:Math.max(u,v),inclusive:true}:null;
  for(const note of state.hitScreenItems)
    if(note.key&&current.has(note.key)&&note.x>=minX&&note.x<=maxX)nextNotes.add(note.key);
  for(const roll of state.rollScreenItems)
    if(roll.startKey&&currentRolls.has(roll.startKey)&&roll.spans.some(s=>s.right>=minX&&s.left<=maxX))nextRolls.add(roll.startKey);
  // Strip stale identities left by a recalculated chart or an undo.
  state.selectedKeys=new Set([...nextNotes].filter(k=>current.has(k)));
  state.selectedRollKeys=new Set([...nextRolls].filter(k=>currentRolls.has(k)));
  let exact=span;
  if(additive){
    if(prior&&span&&span.lo<=prior.hi+1e-8&&span.hi>=prior.lo-1e-8)
      exact={lo:Math.min(prior.lo,span.lo),hi:Math.max(prior.hi,span.hi),inclusive:true};
    else exact=null;
  }
  // Preserve a range only if its ordinary-note membership matches (avoid
  // silently overwriting unselected notes with reverse-scroll or ambiguous grids).
  if(exact){
    const inSpan=n=>{const pos=n.mIdx+n.sIdx/n.grid;return pos>=exact.lo-1e-8&&pos<=(exact.hi+1e-8);};
    if(notes.some(n=>inSpan(n)!==state.selectedKeys.has(n.key)))exact=null;
  }
  rememberOverwriteRange(exact,course);
  updateSelectionUI();
}

// Count actual grid steps through each crossed measure instead of deriving
// a displacement from seconds in the starting measure (wrong at tempo changes
// and on fine/off-grid subdivisions).
function groupDragStepDelta(start, end) {
  const course = getActiveCourse();
  if (!course || !start || !end) return 0;
  const a = start.mIdx, b = end.mIdx;
  if (!course.measures[a] || !course.measures[b]) return 0;
  const stepCount = m => subdivisionsForMeasure(m) / editGridStride(m);
  const slot = (p, m) => Math.round(p.position * stepCount(m));
  if (a === b) return slot(end, course.measures[b]) - slot(start, course.measures[a]);
  if (a > b) return -groupDragStepDelta(end, start);
  let count = Math.ceil(stepCount(course.measures[a])) - slot(start, course.measures[a]);
  for (let i = a + 1; i < b; i++) count += Math.ceil(stepCount(course.measures[i]));
  return count + slot(end, course.measures[b]);
}

function finishCanvasEdit(event) {
  if(finishEditorPan(event,true))return;
  const drag = state.drag;
  if (!drag) return;
  const rect = event.currentTarget.getBoundingClientRect();
  const x = event.clientX - rect.left;
  const pointReferenceTime = drag.currentPoint?.time
    ?? drag.startPoint?.time
    ?? drag.note?.time
    ?? getCurrentTimeSec();
  state.drag = null;

  if (drag.kind === "barline") {
    const preview = state.gridPreviewTimes;
    state.gridPreviewTimes = null;
    state.gridStatusText = "";
    if (!drag.moved) {
      // A double-click pins; a plain click never changes the anchor.
      updateGridUI();
      return;
    }
    if (preview && preview.length === drag.origTimes.length) {
      applyTimingBarlines(preview, "Drag Barline", {}, null, drag.barIdx === drag.course.measures.length);
    }
    return;
  }

  const point = pointFromPointer(x, pointReferenceTime);

  if (drag.kind === "marquee") {
    if (drag.moved) {
      selectMarqueeBox(drag.startX, x, drag.additive);
    } else if (!drag.additive) {
      clearSelection();
    }
    return;
  }

  if (!point) return;
  const tool = state.activeTool;

  if (drag.kind === "group-move") {
    event.currentTarget.style.cursor = "grab";
    if (!drag.moved) return;
    const stepDelta = groupDragStepDelta(drag.startPoint, point);
    if (stepDelta !== 0) {
      nudgeSelection(stepDelta);
    }
    return;
  }

  if (drag.kind === "note") {
    if (drag.moved) {
      setSingleEdit(point, drag.note.code, drag.note.key);
      return;
    }
    if (["1", "2", "3", "4"].includes(tool)) {
      const targetCode = Number(tool);
      if (targetCode !== drag.note.code) {
        setSingleEdit(
          { mIdx: drag.note.mIdx, numerator: drag.note.sIdx, denominator: drag.note.grid, position: drag.note.sIdx / drag.note.grid, key: drag.note.key },
          targetCode,
          drag.note.key
        );
      } else {
        setSingleNoteSelection(drag.note.key);
      }
      return;
    }
  if (tool === "5" || tool === "6" || tool === "7" || tool === "9") {
      setSingleNoteSelection(drag.note.key);
      showToast("Click and drag on an empty chart position to draw a roll or balloon.");
      return;
    }
    setSingleNoteSelection(drag.note.key);
    return;
  }

  if (drag.kind === "roll-resize") {
    if (!drag.moved) {
      setSingleRollSelection(drag.roll.startKey);
      return;
    }
    const startPt = drag.edge === "start" ? point : endpointFromRoll(drag.roll, false);
    const endPt = drag.edge === "end" ? point : endpointFromRoll(drag.roll, true);
    const code = drag.roll.roll.kusudama ? 9 : drag.roll.roll.balloon ? 7 : drag.roll.roll.big ? 6 : 5;
    setRollSpan(startPt, endPt, code, drag.roll);
    return;
  }

  if (drag.kind === "roll") {
    if (!drag.moved) {
      setSingleRollSelection(drag.roll.startKey);
      return;
    }
    const delta = point.time - drag.startPoint.time;
    const start = pointForTime(drag.roll.roll.start + delta);
    const end = pointForTime(drag.roll.roll.end + delta);
    setRollSpan(start, end, drag.roll.roll.kusudama ? 9 : drag.roll.roll.balloon ? 7 : drag.roll.roll.big ? 6 : 5, drag.roll);
    return;
  }

  if (["1", "2", "3", "4"].includes(tool)) {
    setSingleEdit(point, Number(tool));
  } else if (tool === "5" || tool === "6" || tool === "7" || tool === "9") {
    if (!drag.moved) {
      showToast("Click and drag on the chart lane to draw a roll or balloon span.");
      return;
    }
    setRollSpan(drag.startPoint, point, Number(tool));
  } else if (tool === "select") {
    clearSelection();
  }
}

function handleCanvasPointerDown(event) {
  if(event.button===1){
    event.preventDefault();
    if(!selectionOperationReady())return;
    const map=editorNavigationMap();
    if(!map)return;
    const rect=event.currentTarget.getBoundingClientRect();
    const hit=findNoteAt(event.clientX-rect.left,event.clientY-rect.top);
    event.currentTarget.focus({preventScroll:true});
    hideLaneContextMenu();cancelLaneWheel();
    if(wavesurfer?.isPlaying())wavesurfer.pause();
    const now=getCurrentTimeSec();
    state.drag={kind:"pan",pointerId:event.pointerId,data:state.data,map,startClientX:event.clientX,startClientY:event.clientY,moved:false,hit,course:getActiveCourse(),
      originDistance:laneDistanceAtTime(now,map),zoom:Number(document.getElementById("laneZoom").value)||DEFAULT_LANE_ZOOM,target:now,frame:0};
    event.currentTarget.setPointerCapture(event.pointerId);
    event.currentTarget.style.cursor="grabbing";
    return;
  }
  if (event.button !== 0 || !selectionOperationReady()) return;
  event.currentTarget.focus({preventScroll:true});
  cancelLaneWheel();
  const canvas = document.getElementById("taikoCanvas");
  const rect = canvas.getBoundingClientRect();
  const x = event.clientX - rect.left;
  const y = event.clientY - rect.top;

  if (wavesurfer?.isPlaying()) wavesurfer.pause();

  if (event.ctrlKey || event.metaKey) {
    const additive = Boolean(state.selectedKeys.size || state.selectedRollKeys.size || getOverwriteRange());
    state.drag = {kind:"marquee",startX:x,startY:y,currentX:x,currentY:y,additive,moved:false};
    canvas.setPointerCapture(event.pointerId);
    event.preventDefault();
    return;
  }
  const note = findNoteAt(x, y), roll = note ? null : findRollAt(x, y);
  const barline = gridBarlineAt(x,y,rect.height,note,roll);
  if (!note && !roll && (barline || state.activeTool==="grid" || y<=36)) {
    if (!barline || !timingEditAllowed()) return;
    const course = getActiveCourse();
    const origTimes = getBaseBarlinesForCourse(course);
    if (!origTimes.length) return;
    state.drag = {
      kind: "barline",
      barIdx: barline.barIdx,
      startX: x,
      currentX: x,
      startTime: barline.time,
      currentTime: barline.time,
      origTimes,
      course,
      finalMeasureScreen: barline.barIdx === course.measures.length
        ? state.measureScreenItems.find(
          (measure) => measure.mIdx === course.measures[course.measures.length - 1].measure_idx
        )
        : null,
      firstMeasureScreen: barline.barIdx === 0
        ? state.measureScreenItems.find((measure) => measure.mIdx === course.measures[0].measure_idx)
        : null,
      moved: false,
    };
    canvas.setPointerCapture(event.pointerId);
    event.preventDefault();
    return;
  }

  if (note?.identityAmbiguous || roll?.identityAmbiguous) {
    showToast("Multiple manual note positions collapse onto this display slot. Rebuild the chart before editing it.");
    return;
  }
  const point = pointFromPointer(x, note?.time ?? roll?.roll.start ?? getCurrentTimeSec());
  if (!point) return;

  if (state.activeTool === "erase") {
    if (note) {
      setSingleEdit(
        { mIdx: note.mIdx, numerator: note.sIdx, denominator: note.grid, position: note.sIdx / note.grid, key: note.key },
        0,
        note.key
      );
    } else if (roll) {
      removeRoll(roll);
    }
    return;
  }

  if (event.shiftKey && state.activeTool === "select") {
    if (note) {
      if (state.selectedKeys.has(note.key)) state.selectedKeys.delete(note.key);
      else state.selectedKeys.add(note.key);
      updateSelectionUI();
      return;
    }
    if (roll) {
      if (state.selectedRollKeys.has(roll.startKey)) state.selectedRollKeys.delete(roll.startKey);
      else state.selectedRollKeys.add(roll.startKey);
      updateSelectionUI();
      return;
    }
  }

  const totalSel = state.selectedKeys.size + state.selectedRollKeys.size;
  const selectedTarget = note
    ? state.selectedKeys.has(note.key)
    : roll && state.selectedRollKeys.has(roll.startKey);
  // Grid barlines and Erase have already returned. Dragging a selected ordinary
  // note in Grid mode moves its selection, not the barline underneath.
  if (selectedTarget && totalSel > 1) {
    state.drag = { kind: "group-move", startPoint: point, startX: x, currentPoint: point, moved: false };
    canvas.setPointerCapture(event.pointerId);
    canvas.style.cursor = "grabbing";
    event.preventDefault();
    return;
  }

  if (note) {
    setSingleNoteSelection(note.key);
    state.drag = { kind: "note", note, startX: x, startY: y, currentPoint: point, moved: false };
  } else if (roll) {
    setSingleRollSelection(roll.startKey);
    if (Math.abs(x - roll.x1) <= ROLL_EDGE_HIT_PX) {
      state.drag = { kind: "roll-resize", edge: "start", roll, startX: x, currentPoint: point, moved: false };
    } else if (Math.abs(x - roll.x2) <= ROLL_EDGE_HIT_PX) {
      state.drag = { kind: "roll-resize", edge: "end", roll, startX: x, currentPoint: point, moved: false };
    } else {
      state.drag = { kind: "roll", roll, startPoint: point, startX: x, currentPoint: point, moved: false };
    }
  } else if (y < (canvas.clientHeight * 0.57)) {
    if (state.activeTool === "select") {
      state.drag = {
        kind: "marquee",
        startX: x,
        startY: y,
        currentX: x,
        currentY: y,
        additive: event.shiftKey,
        moved: false,
      };
    } else {
      clearSelection();
      state.drag = { kind: "add", startPoint: point, startX: x, currentPoint: point, moved: false };
    }
  } else {
    return;
  }
  canvas.setPointerCapture(event.pointerId);
  event.preventDefault();
}

function handleCanvasPointerMove(event) {
  if(state.drag?.kind==="pan"){panEditorLane(event);return;}
  const canvas = event.currentTarget;
  const rect = canvas.getBoundingClientRect();
  const x = event.clientX - rect.left;
  const y = event.clientY - rect.top;
  state.hoverX = x;
  state.hoverY = y;

  if (!state.drag) {
    if (event.ctrlKey || event.metaKey) {
      canvas.style.cursor = "crosshair";
    } else if (gridBarlineAt(x,y,rect.height,findNoteAt(x,y),findRollAt(x,y))) {
      canvas.style.cursor = "ew-resize";
    } else if (state.activeTool === "grid") {
      canvas.style.cursor = findNoteAt(x,y) || findRollAt(x,y) ? "grab" : findBarlineAt(x) ? "ew-resize" : "default";
    } else if (state.activeTool === "select") {
      const roll = findRollAt(x, y);
      if (roll && (Math.abs(x - roll.x1) <= ROLL_EDGE_HIT_PX || Math.abs(x - roll.x2) <= ROLL_EDGE_HIT_PX)) {
        canvas.style.cursor = "ew-resize";
      } else if (findNoteAt(x, y) || roll) {
        canvas.style.cursor = "grab";
      } else {
        canvas.style.cursor = "default";
      }
    } else {
      canvas.style.cursor = state.activeTool==="erase" ? "not-allowed" : "crosshair";
    }
    return;
  }

  if (state.drag.kind === "barline") {
    state.drag.currentX = x;
    state.drag.moved = state.drag.moved || Math.abs(x - state.drag.startX) > 3;
    if (state.drag.moved) {
      const offsetDelta = state.importId ? getImportedOffsetDeltaSec() : (state.data?.overrides?.global_offset_ms || 0) / 1000.0;
      const isFinalBarline = state.drag.barIdx === state.drag.course.measures.length;
      const displayTargetTime = laneTimeAtX(
        x,
        state.drag.currentTime ?? state.drag.startTime,
        isFinalBarline ? state.drag.finalMeasureScreen : null,
        state.drag.barIdx === 0 ? state.drag.firstMeasureScreen : null
      );
      if (displayTargetTime === null) return;
      state.drag.currentTime = displayTargetTime;
      let rawTargetTime = displayTargetTime - offsetDelta;
      if (isFinalBarline) {
        const songDuration = hasWaveAudio()
          ? wavesurfer.getDuration()
          : Number(state.data?.analysis_summary?.duration_sec);
        if (Number.isFinite(songDuration) && songDuration > 0) {
          const currentEnd = state.drag.origTimes[state.drag.barIdx];
          rawTargetTime = Math.min(rawTargetTime, Math.max(currentEnd, songDuration - offsetDelta));
        }
      }
      const shiftFollowing = document.getElementById("chkShiftFollowing").checked || event.altKey;
      const res = computeBarlineDragResult(
        state.drag.origTimes,
        state.drag.course,
        state.drag.barIdx,
        rawTargetTime,
        state.gridAnchorIdx,
        shiftFollowing
      );
      state.gridPreviewTimes = res.times;
      state.gridStatusText = res.status;
    }
    return;
  }

  if (state.drag.kind === "marquee") {
    state.drag.currentX = x;
    state.drag.currentY = y;
    state.drag.moved = state.drag.moved || Math.abs(x - state.drag.startX) > 4 || Math.abs(y - state.drag.startY) > 4;
    return;
  }

  const point = pointFromPointer(
    x,
    state.drag.currentPoint?.time
      ?? state.drag.startPoint?.time
      ?? state.drag.note?.time
      ?? getCurrentTimeSec()
  );
  if (!point) return;
  state.drag.currentPoint = point;
  state.drag.moved = state.drag.moved || Math.abs(x - state.drag.startX) > 4;
}

function hideLaneContextMenu() {
  document.getElementById("laneContextMenu").hidden=true;
  globalThis.TaikoRhythmPrinterUI?.hideSub();
}
function eraseSingleHighwayHit(note){
  if(note?.identityAmbiguous)return showToast("Ambiguous note position.");
  if(!note?.key)return;
  const course=getActiveCourse(),m=course?.measures[note.mIdx];
  if(!m||![1,2,3,4].includes(m.notes[note.sIdx]))return;
  const identity=resolveRenderedEditIdentity(note.mIdx,note.sIdx,note.grid,m.notes[note.sIdx]);
  if(identity.ambiguous||identity.key!==note.key)return showToast("Note position changed.");
  saveUndoPoint("Delete Note");
  (state.data.overrides.note_edits ||= {})[note.key]=0;
  m.notes[note.sIdx]=0;
  state.selectedKeys.delete(note.key);
  finishLocalNoteEdit();
}
let laneBarContext=null;
function handleCanvasContextMenu(event) {
  event.preventDefault();
  if(!selectionOperationReady())return;
  const rect=event.currentTarget.getBoundingClientRect(),x=event.clientX-rect.left,y=event.clientY-rect.top;
  const note=findNoteAt(x,y), roll=note?null:findRollAt(x,y);
  if(note?.identityAmbiguous||roll?.identityAmbiguous)return showToast("Ambiguous note position.");
  if(event.ctrlKey||event.metaKey){
    hideLaneContextMenu();
    eraseSingleHighwayHit(note);
    return;
  }
  const line=gridBarlineAt(x,y,rect.height,note,roll);
  laneBarContext=line?{data:state.data,course:getActiveCourse(),index:line.barIdx}:null;
  const barActions=document.getElementById("laneBarActions");
  barActions.hidden=!laneBarContext;
  document.getElementById("laneUnpinBar").disabled=!laneBarContext||state.gridAnchorIdx!==line?.barIdx;
  const preserveSelection=state.selectedKeys.size>0||state.selectedRollKeys.size>0||!!getOverwriteRange();
  if(!preserveSelection&&note?.key)setSingleNoteSelection(note.key);
  else if(!preserveSelection&&roll?.startKey)setSingleRollSelection(roll.startKey);
  const menu=document.getElementById("laneContextMenu");
  for(const button of menu.querySelectorAll("[data-lane-action]")){
    const id=button.dataset.laneAction, target=document.getElementById(id);
    button.disabled=id==="advanced-selection"?false:id==="selection-adjustments"?state.selectedKeys.size===0:!target||target.disabled;
    if(target?.title)button.title=target.title;
  }
  globalThis.TaikoRhythmPrinterUI?.refresh();
  menu.hidden=false;
  menu.style.left="0px";menu.style.top="0px";
  const w=menu.offsetWidth,h=menu.offsetHeight;
  menu.style.left=Math.max(4,Math.min(event.clientX,window.innerWidth-w-4))+"px";
  menu.style.top=Math.max(4,Math.min(event.clientY,window.innerHeight-h-4))+"px";
  menu.querySelector("button:not(:disabled)")?.focus({preventScroll:true});
}
const laneContextMenu = document.getElementById("laneContextMenu");
laneContextMenu.addEventListener("click",event=>{
  const barButton=event.target.closest("[data-bar-action]");
  if(barButton){
    const bar=laneBarContext;hideLaneContextMenu();
    if(!bar||bar.data!==state.data||bar.course!==getActiveCourse()||!timingEditAllowed())return;
    if(barButton.dataset.barAction==="pin")pinHighwayBar(bar.index);
    else if(barButton.dataset.barAction==="unpin"&&state.gridAnchorIdx===bar.index)state.gridAnchorIdx=null;
    if(state.gridAnchorIdx!==null)document.getElementById("alignmentBarNumber").value=String(state.gridAnchorIdx);
    updateGridUI();document.getElementById("taikoCanvas").focus({preventScroll:true});return;
  }
  const button=event.target.closest("[data-lane-action]");
  if(!button||button.disabled)return;
  hideLaneContextMenu();
  const id=button.dataset.laneAction;
  if(id==="advanced-selection"){
    window.TaikoSidePanels?.open("selection");
    document.getElementById("advancedSelectionScope").focus({preventScroll:true});
  }else if(id==="selection-adjustments"){
    window.TaikoSidePanels?.open("selection");
    document.getElementById("selectionKa").focus({preventScroll:true});
  }else document.getElementById(id)?.click();
});
document.addEventListener("pointerdown",event=>{if(!laneContextMenu.contains(event.target))hideLaneContextMenu();},true);
window.addEventListener("resize",hideLaneContextMenu);
window.addEventListener("scroll",event=>{if(!laneContextMenu.contains(event.target instanceof Node?event.target:null))hideLaneContextMenu();},true);
window.addEventListener("keydown",event=>{
  if(laneContextMenu.hidden)return;
  if(event.code==="Tab"){hideLaneContextMenu();return;}
  if(event.code==="Escape"){event.preventDefault();event.stopImmediatePropagation();hideLaneContextMenu();return;}
  if(["ArrowDown","ArrowUp"].includes(event.code)){
    event.preventDefault();event.stopImmediatePropagation();
    const buttons=[...laneContextMenu.querySelectorAll("button:not(:disabled)")].filter(b=>!b.closest("[hidden]"));
    const idx=buttons.indexOf(document.activeElement);
    if(buttons.length)buttons[(idx+(event.code==="ArrowDown"?1:-1)+buttons.length)%buttons.length].focus();
  }else if(event.code==="Enter"||event.code==="Space"){
    event.preventDefault();event.stopImmediatePropagation();if(laneContextMenu.contains(document.activeElement))document.activeElement?.click();
  }
},true);
document.getElementById("diffSelect").addEventListener("change",hideLaneContextMenu);
document.getElementById("songSelect").addEventListener("change",hideLaneContextMenu);

// --- Event Listeners ---
const shiftFollowingSide = document.getElementById("chkShiftFollowing");
const shiftAllButton = document.getElementById("btnShiftAll");
shiftFollowingSide.addEventListener("change", syncShiftAllButton);
shiftAllButton.addEventListener("click", () => {
  if (shiftAllButton.disabled || !state.data) return;
  shiftFollowingSide.checked = !shiftFollowingSide.checked;
  shiftFollowingSide.dispatchEvent(new Event("change", {bubbles:true}));
  syncShiftAllButton();
});
syncShiftAllButton();
const taikoCanvas = document.getElementById("taikoCanvas");
taikoCanvas.addEventListener("pointerdown", handleCanvasPointerDown);
taikoCanvas.addEventListener("pointermove", handleCanvasPointerMove);
taikoCanvas.addEventListener("pointerleave", () => { state.hoverX = null; state.hoverY = null; });
taikoCanvas.addEventListener("pointerup", finishCanvasEdit);
taikoCanvas.addEventListener("dblclick", handleBarlineDoubleClick);
taikoCanvas.addEventListener("auxclick",event=>{if(event.button===1)event.preventDefault();});
taikoCanvas.addEventListener("lostpointercapture",event=>{if(state.drag?.kind==="pan")finishEditorPan(event,false);});
taikoCanvas.addEventListener("pointercancel", (event) => {
  if(finishEditorPan(event,false))return;
  taikoCanvas.style.cursor = "default";
  state.drag = null;
  state.gridPreviewTimes = null;
  state.gridStatusText = "";
});
taikoCanvas.addEventListener("contextmenu", handleCanvasContextMenu);
taikoCanvas.addEventListener("wheel", (e) => {
  hideLaneContextMenu();
  if (!state.data) return;
  e.preventDefault();
  if (state.drag) return;
  const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
  if (!delta) return;
  if (e.ctrlKey || e.metaKey) {
    adjustLaneZoom(delta < 0 ? 1 : -1);
    return;
  }
  const laneZoom = Number(document.getElementById("laneZoom").value) || DEFAULT_LANE_ZOOM;
  const pixels = delta * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? taikoCanvas.clientWidth : 1);
  const data=state.data;
  const base=pendingLaneWheel?.data===data?pendingLaneWheel.time:getCurrentTimeSec();
  const map=state.laneTimeMap;
  const distanceDelta=pixels*DEFAULT_HIGHWAY_SPEED/laneZoom*.75;
  const target=TaikoNavigation.monotonic(map)?TaikoNavigation.timeAtDistance(laneDistanceAtTime(base,map)+distanceDelta,map):
    base+pixels/Math.max(45,Math.abs(laneZoom*laneSpeedAtTime(base)/DEFAULT_HIGHWAY_SPEED))*.75;
  if(!Number.isFinite(target))return;
  const deltaSec=Math.max(-30,Math.min(30,target-base));
  pendingLaneWheel={data,time:Math.max(0,Math.min(getChartDuration(),base+deltaSec))};
  if (!laneWheelFrame) laneWheelFrame = requestAnimationFrame(() => {
    const pending = pendingLaneWheel;
    laneWheelFrame = 0; pendingLaneWheel = null;
    if (pending?.data === state.data && !state.drag) seekToSec(pending.time);
  });
}, { passive: false });

for(const [id,kind] of [["btnFitSelection","selection"],["btnFitSection","section"],["btnFitSong","song"],["btnFitSongQuick","song"]])
  document.getElementById(id).addEventListener("click",()=>fitEditorLane(kind));
document.getElementById("btnAdvancedSelect").addEventListener("click",()=>applyAdvancedSelection(false));
var comparisonCache=null;
var comparisonGhosts=new Map();
var motifPreviewStamp="";
var motifPreviewData=null,motifPreviewCourse=null;
var motifSourceStamp="";
function comparisonSelectionSignature(){
  return JSON.stringify([[...(state.selectedKeys||[])].sort(),[...(state.selectedRollKeys||[])].sort()]);
}
function comparisonSelectionRange(course){
  return typeof getOverwriteRange==="function"?getOverwriteRange(course):null;
}
function burstSelectionGrid(){
  return document.getElementById("advancedSelectionSubdivision")?.value||"auto";
}
function includeEighthBursts(){
  return !!document.getElementById("advancedSelectionEighth")?.checked;
}
function ghostChoice(){
  const key=String(state.songId||"")+"/"+String(state.importId||"");
  if(!comparisonGhosts)comparisonGhosts=new Map();
  if(!comparisonGhosts.has(key))comparisonGhosts.set(key,{course:null,enabled:false});
  return comparisonGhosts.get(key);
}
function refreshGhostControls(){
  const courses=state.data?.chart?.courses||[],choice=ghostChoice(),active=getActiveCourse();
  if(!courses.some(c=>c.difficulty===choice.course)){
    choice.course=courses.find(c=>c.difficulty!==active?.difficulty)?.difficulty||courses[0]?.difficulty||null;
    if(!choice.course)choice.enabled=false;
  }
  const signature=courses.map(c=>c.difficulty).join("/");
  for(const id of ["difficultyGhost","difficultyGhostQuick"]){
    const select=document.getElementById(id);if(!select)continue;
    if(select.dataset.signature!==signature||!select.options.length){
      select.replaceChildren(...courses.map(c=>new Option(c.difficulty==="ura"?"Ura":COURSE_LABELS[c.difficulty]||c.difficulty,c.difficulty)));
      select.dataset.signature=signature;
    }
    select.value=choice.course||"";select.disabled=!courses.length;
  }
  for(const id of ["btnDifficultyGhost","btnDifficultyGhostQuick"]){
    const button=document.getElementById(id);if(!button)continue;
    button.disabled=!courses.length;button.setAttribute("aria-pressed",String(choice.enabled));
    button.style.background=choice.enabled?"#245967":"";
    button.style.borderColor=choice.enabled?"#61b8cb":"";
    button.style.color=choice.enabled?"#b3f3ff":"";
    button.title=choice.enabled?"Ghost ON — click to hide. The same difficulty can be displayed.":"Ghost OFF — click to show the selected course.";
  }
}
function selectGhostCourse(value){
  const choice=ghostChoice();
  if(!state.data?.chart?.courses?.some(c=>c.difficulty===value))return;
  choice.course=value;choice.enabled=true;refreshGhostControls();
}
function toggleDifficultyGhost(){
  const choice=ghostChoice();if(!choice.course)return;
  choice.enabled=!choice.enabled;refreshGhostControls();
}
function motifPlayheadBar(course){
  const times=getBaseBarlinesForCourse(course);
  if(times.length<2)return -1;
  const t=getCurrentTimeSec()-sectionDisplayOffset();
  if(t<times[0]-.001||t>=times.at(-1)-1e-7)return -1;
  return Math.floor(TaikoSelectionTools.timeUnit(times,t)+1e-7);
}
function motifInputs(course,selected){
  const range=comparisonSelectionRange(course);
  const bounds=TaikoComparison.motifBounds(selected.map(n=>n.mIdx),range,course.measures.length);
  if(bounds.error)return bounds;
  const mode=document.getElementById("motifDestinationMode").value;
  const field=document.getElementById("motifDestination");
  const target=mode==="playhead"?motifPlayheadBar(course):mode==="specific"?(field.value.trim()===""?NaN:Number(field.value)):bounds.last;
  const count=Number(document.getElementById("motifCopies").value);
  return {...TaikoComparison.motifDestination(bounds,target,count,course.measures.length),range,count,
    variation:Number(document.getElementById("motifVariation").value),overwrite:document.getElementById("motifOverwrite").checked};
}
function refreshMotifPreview(){
  const label=document.getElementById("motifPreview"),button=document.getElementById("btnRepeatMotif"),mode=document.getElementById("motifDestinationMode"),field=document.getElementById("motifDestination");
  if(!label||!button||!mode||!field)return;
  const course=getActiveCourse(),source=JSON.stringify([state.songId,state.importId,course?.difficulty,comparisonSelectionSignature()]);
  if(source!==motifSourceStamp){
    if(mode.value==="specific"){mode.value="next";field.value="";}
    motifSourceStamp=source;
  }
  field.disabled=mode.value!=="specific";field.max=String(Math.max(0,(course?.measures.length||1)-1));
  const stamp=JSON.stringify([source,state.editSeq,comparisonSelectionRange(course),mode.value,field.value,
    document.getElementById("motifCopies").value,document.getElementById("motifVariation").value,document.getElementById("motifOverwrite").checked,
    course&&mode.value==="playhead"?motifPlayheadBar(course):null]);
  if(stamp===motifPreviewStamp&&motifPreviewData===state.data&&motifPreviewCourse===course)return;
  motifPreviewStamp=stamp;motifPreviewData=state.data;motifPreviewCourse=course;button.disabled=true;
  const fail=m=>{label.textContent=m;label.style.color="#d9a167";};
  if(!course||!state.selectedKeys?.size)return fail("Select ordinary notes to define the source bars.");
  if(state.selectedRollKeys?.size)return fail("Motif repetition supports ordinary hits only.");
  const {notes,rolls}=computeFlattenedEvents(course);
  const selected=notes.filter(n=>state.selectedKeys.has(n.key));
  if(selected.length!==state.selectedKeys.size||selected.some(n=>n.identityAmbiguous||!n.key))return fail("Selection contains stale or ambiguous note positions.");
  const plan=motifInputs(course,selected);
  if(plan.error)return fail(plan.error);
  const {first,last,width,target,stop}=plan;
  const text="Source #"+first+"–#"+(last-1)+" ("+width+" bars) → Target #"+target+"–#"+(stop-1)+". ";
  for(let i=0;i<stop-target;i++){
    const a=course.measures[first+i%width],b=course.measures[target+i];
    if(a.free_timing||b.free_timing||a.numerator!==b.numerator||a.denominator!==b.denominator)return fail(text+"Meter mismatch or free timing at #"+(target+i)+".");
  }
  const overlaps=(a,z)=>rolls.some(r=>r.mIdx<z&&r.endMIdx>=a);
  if(overlaps(first,last)||overlaps(target,stop))return fail(text+"A roll/balloon touches source or target.");
  const old=notes.filter(n=>n.mIdx>=target&&n.mIdx<stop).length;
  if(old&&!plan.overwrite)return fail(text+old+" existing hits; enable Replace target bars.");
  label.textContent=text+selected.length*plan.count+" copied hits; "+old+" replaced. Exact grid checked on Apply.";
  label.style.color="#8fd1a1";button.disabled=false;
}
function refreshComparisonControls(){
  refreshGhostControls();refreshMotifPreview();
  const result=document.getElementById("selectionDnaResult");if(!result)return;
  const active=getActiveCourse();
  const stamp=JSON.stringify([state.songId,state.importId,active?.difficulty,state.editSeq,comparisonSelectionSignature(),burstSelectionGrid(),includeEighthBursts()]);
  if(result.dataset.stamp!==stamp){result.textContent="Analyze selected notes and rolls.";result.dataset.stamp=stamp;}
}
// Sprint 15B: visual-only instrument lanes. The original drum data is never replaced.
const midiFamilyLabels={drums:"Drums",guitar:"All Guitars",bass:"All Bass",keys:"All Keys / Synth",vocals:"All Vocals",percussion:"All Percussion",other:"All Other"};
let instrumentReferenceData=null;
function combinedInstrumentTracks(tracks){
  const groups=[];
  for(const role of ["guitar","bass","keys","vocals","percussion","other"]){
    const members=tracks.filter(t=>t.role===role);
    if(!members.length)continue;
    const events=members.flatMap(t=>t.events).slice().sort((a,b)=>a.time_sec-b.time_sec);
    const merged=[];
    for(const event of events){
      const previous=merged[merged.length-1];
      // A family overlay represents coincident attacks once, preserving the
      // longest actual note-off and strongest attack.
      if(previous&&Math.abs(event.time_sec-previous.time_sec)<=0.008){
        previous.duration_sec=Math.max(previous.duration_sec,event.time_sec+event.duration_sec-previous.time_sec);
        previous.velocity=Math.max(previous.velocity,event.velocity);
      }else merged.push({...event});
    }
    groups.push({id:"family:"+role,role,name:midiFamilyLabels[role],events:merged});
  }
  return groups;
}

function midiDevelopmentControls(prefix,spec,disabled){TaikoProfiles.midiDevelopmentControls(prefix,spec,disabled);}
function bindMidiDevelopment(prefix,handler){TaikoProfiles.bindMidiDevelopment(prefix,handler);}

function quickSourceContext(ov=chartBuilderDraft?.overrides||state.data?.overrides){
  return TaikoStudioSource.quickContext(ov,instrumentReferenceData);
}
function paintQuickStudioSource(ov,ctx,disabled){
  const host=document.getElementById("cbStudioSource");
  if(!host)return;
  host.replaceChildren();
  const {options,route,inventory}=ctx, unified=options.engine==="unified";
  const locked=disabled||!!options.unsupported;
  const add=(name,values,value,tip,change,off=locked)=>{
    const label=document.createElement("label"),select=document.createElement("select");
    label.textContent=name+" ";select.title=tip;select.setAttribute("aria-label",name);
    for(const [v,text] of values)select.append(new Option(text,v));
    if(!Array.from(select.options).some(o=>o.value===value))select.append(new Option(value+" (review)",value));
    select.value=value;select.disabled=off;
    select.addEventListener("change",()=>change(select.value));label.append(select);host.append(label);
  };
  add("Arrangement engine",[["current","Current"],["unified","Source-guided"]],options.engine,
    "Source-guided uses selected MIDI sources with the shared rhythm pattern engine.",async engine=>{
      if(engine==="current"){
        if(!await labConfirm("Switch arrangement engine?","Remove source-guided settings from this staged rebuild?","Switch engine"))return paintQuickMidiRouting(ov);
        stageQuickMidiRouting(null,TaikoStudioSource.defaults());return;
      }
      const initial=route||quickMidiPreset("drums");
      if(initial)stageQuickMidiRouting(initial,{...TaikoStudioSource.defaults(),engine:"unified"});
      else paintQuickMidiRouting(ov);
    });
  if(options.unsupported){
    const msg=document.createElement("div");msg.textContent=options.unsupported;host.append(msg);
  }
  if(unified&&!options.unsupported){
    const active=TaikoStudioSource.activeRoles(route,inventory);
    const change=(key,value)=>stageQuickMidiRouting(route,{...options,[key]:value});
    add("Rhythm fidelity",[["preserve","Preserve rhythm"],["revoice","Revoice colors"],["develop","Develop patterns"]],options.fidelity,
      "Controls whether eligible patterns can recolor or add source-anchored notes.",v=>change("fidelity",v));
    add("Lead family",[["auto","Auto"],...active.map(r=>[r,midiFamilyLabels[r]||r])],options.lead,
      "Preferred source family within the song selection.",v=>change("lead",v));
    add("Other sources",[["blend","Blend selected"],["only","Priority only"],["fallback","Fallback on gaps"]],options.primary,
      "Priority only excludes other families. Fallback permits them in gaps.",v=>change("primary",v));
    add("Vocal hold priority",[["off","Off"],["on","Prefer sustained vocals"]],options.vocalSustainPriority?"on":"off",
      "Active only with Develop, Simultaneous blend, sustain rolls, and no strict primary source. Other selected attacks yield during actual selected vocal holds.",v=>change("vocalSustainPriority",v==="on"));
    add("Audio fill rolls",[["off","MIDI only"],["on","Allow in empty MIDI bars"]],options.audioFillRolls?"on":"off",
      "Requires saved CPU drum evidence, authorized drums, Develop and nonzero rolls. No alignment change.",v=>change("audioFillRolls",v==="on"));
    const course=document.getElementById("diffSelect").value;
    const choices=[["inherit","Song default"],["all","All selected"]];
    for(const r of active){
      const name=midiFamilyLabels[r]||r;
      choices.push([r+":only",name+" only"],[r+":prefer",name+" preferred"]);
      if(active.length>1)choices.push([r+":fallback",name+" first"]);
    }
    add(course.toUpperCase()+" source focus",choices,options.courseFocus?.[course]||"inherit",
      "Override this course's focus; all courses rebuild together because shared source settings are staged.",v=>{
        const focus={...(options.courseFocus||{})};
        if(v==="inherit")delete focus[course];else focus[course]=v;
        change("courseFocus",focus);
      });
  }
  const inactive=(id,off)=>{
    const el=document.getElementById(id);if(!el)return;
    if(off&&!el.disabled){el.disabled=true;el.dataset.studioSourceDisabled="1";}
    if(!off&&el.dataset.studioSourceDisabled){el.disabled=false;delete el.dataset.studioSourceDisabled;}
  };
  for(const id of ["ctrlCourseFollow","ctrlCoursePolicy","ctrlDefaultBlendStyle","ctrlDefaultPhrasingLead","ctrlHonorSectionSources",
    "ctrlSelectivePhraseParts","ctrlTripleStyle","ctrlPhraseCadence","ctrlTripleRamp","ctrlSyncopation","ctrlSnareUpbeat","ctrlRecoveryCadence"])inactive(id,unified);
  for(const id of ["ctrlCourseRolls","ctrlBreathingRoom"])inactive(id,unified&&options.fidelity!=="develop");
  inactive("ctrlSourceBalloonShare",!unified||options.fidelity!=="develop"||locked);
  for(const id of ["ctrlCourseDoubles","ctrlCourseTriples","ctrlCourseQuads","ctrlCourseStreams"])inactive(id,unified&&options.fidelity==="preserve");
  inactive("ctrlPatternPockets",!unified||options.fidelity!=="develop"||locked);
  inactive("ctrlStreamRate",!unified||options.fidelity!=="develop"||locked);
}
function paintQuickMidiRouting(ov){
  const panel=document.getElementById("cbMidiRows"),status=document.getElementById("cbMidiStatus");
  if(!panel||!status)return;
  const tracksOpen=panel.querySelector("details")?.open||false;
  panel.replaceChildren();
  const enabled=document.getElementById("cbMidiEnabled"),preset=document.getElementById("cbMidiPreset"),
        blend=document.getElementById("cbMidiBlend"),ctx=quickSourceContext(ov),data=ctx.inventory;
  const spec=ctx.route,unified=ctx.options.engine==="unified";
  enabled.checked=!!spec;blend.value=spec?.blend_mode||"simultaneous";
  const disabled=!state.data||!!state.importId||!data||!!chartBuilderDraft?.applying;
  paintQuickStudioSource(ov,ctx,disabled);
  enabled.disabled=disabled||unified;preset.disabled=disabled||!!ctx.options.unsupported;blend.disabled=disabled||!!ctx.options.unsupported;
  midiDevelopmentControls("cbMidi",spec,disabled||!!(spec&&spec.sha256!==data?.sha256));
  if(disabled||ctx.options.unsupported){status.textContent=ctx.options.unsupported||"Verified MIDI inventory required for song-wide routing.";return;}
  if(spec&&spec.sha256!==data.sha256){
    status.textContent="Saved routing belongs to another MIDI. Choose a routing preset or turn it off.";
    blend.disabled=true;return;
  }
  const draft=structuredClone(spec||{sha256:data.sha256,selected_ids:data.tracks.map(t=>t.id),
    role_weights:Object.fromEntries(Object.keys(midiFamilyLabels).map(r=>[r,r==="drums"?100:0])),
    track_weights:{},blend_mode:"simultaneous"});
  status.textContent=unified?"Source-guided · "+ctx.options.fidelity+" · source focus and shared pattern controls active.":spec?"Song-wide MIDI routing · explicit section rules take precedence.":"Legacy sources active · adjust a weight to enable MIDI routing.";
  if(unified&&ctx.options.fidelity!=="develop")for(const suffix of ["Development","Phrasing","Sustain"]){const el=document.getElementById("cbMidi"+suffix);if(el)el.disabled=true;}
  const commit=()=>stageQuickMidiRouting(draft);
  const control=(value,change,title)=>{
    const wrap=document.createElement("span"),input=document.createElement("input"),n=document.createElement("span");
    wrap.style.cssText="display:flex;gap:5px;align-items:center";
    input.type="range";input.min=0;input.max=100;input.step=5;input.value=value;input.style.width="90px";input.title=title;input.setAttribute("aria-label",title);
    n.textContent=value+"%";input.addEventListener("input",()=>{n.textContent=input.value+"%";});
    input.addEventListener("change",()=>{change(+input.value);commit();});wrap.append(input,n);return wrap;
  };
  const line=(name,members,value,change,title)=>{
    const row=document.createElement("div"),label=document.createElement("label"),cb=document.createElement("input");
    row.style.cssText="display:flex;justify-content:space-between;gap:7px;align-items:center";
    cb.type="checkbox";cb.title="Include selected tracks; zero weight excludes the family or track.";cb.checked=members.every(t=>draft.selected_ids.includes(t.id));
    cb.indeterminate=!cb.checked&&members.some(t=>draft.selected_ids.includes(t.id));
    cb.addEventListener("change",()=>{const ids=new Set(draft.selected_ids);for(const t of members)cb.checked?ids.add(t.id):ids.delete(t.id);
      draft.selected_ids=[...ids];commit();});
    label.append(cb,document.createTextNode(" "+name));row.append(label,control(value,change,title));return row;
  };
  for(const role of Object.keys(midiFamilyLabels)){
    const members=data.tracks.filter(t=>t.role===role);
    if(members.length)panel.append(line(midiFamilyLabels[role]+" ("+members.length+")",members,draft.role_weights[role]??100,v=>draft.role_weights[role]=v,"Family inclusion after combining duplicate attacks. 0 excludes this family."));
  }
  const detail=document.createElement("details"),summary=document.createElement("summary");summary.textContent="Individual tracks";detail.open=tracksOpen;detail.append(summary);
  for(const t of data.tracks)detail.append(line(instrumentReferenceLabel(t),[t],draft.track_weights[t.id]??100,v=>draft.track_weights[t.id]=v,"Individual track inclusion before family weighting. 0 excludes this track."));
  panel.append(detail);
}
function stageQuickMidiRouting(spec,options=null){
  const current=chartBuilderDraft?.overrides||state.data?.overrides;
  const ctx=quickSourceContext(current),opts=options||ctx.options;
  let arrangement;
  try{
    if(ctx.options.unsupported)throw Error(ctx.options.unsupported);
    if(opts.engine==="unified"&&!spec)throw Error("Choose the Current engine to turn off source-guided routing.");
    arrangement=TaikoStudioSource.quickCompile(spec,instrumentReferenceData,opts,current);
  }catch(error){showToast(error.message);paintQuickMidiRouting(current);return;}
  const draft=beginChartBuilderDraft();
  if(!draft||draft.applying)return;
  setChartBuilderLiveEnabled(false);
  draft.overrides.source_arrangement=arrangement;
  draft.overrides.midi_routing=structuredClone(spec);draft.routingChanged=true;draft.arrangementChanged=true;
  paintQuickMidiRouting(draft.overrides);invalidateChartBuilderPreview();
  updateChartBuilderStatus("Song-wide source changes staged — all existing courses will rebuild.");
}
function quickMidiPreset(value){
  try{return TaikoProfiles.midiPreset(value,quickSourceContext().inventory);}
  catch(error){showToast(error.message);return undefined;}
}
bindMidiDevelopment("cbMidi",(field,value)=>{
  const spec=structuredClone(quickSourceContext().route||quickMidiPreset("drums"));
  if(!spec)return;spec[field]=value;stageQuickMidiRouting(spec);
});
document.getElementById("cbMidiEnabled").addEventListener("change",e=>{
  if(!e.target.checked)stageQuickMidiRouting(null);
  else {const spec=quickMidiPreset("drums");if(spec!==undefined)stageQuickMidiRouting(spec);else paintQuickMidiRouting(chartBuilderDraft?.overrides||state.data?.overrides);}
});
document.getElementById("cbMidiPreset").addEventListener("change",e=>{
  const value=e.target.value;e.target.value="";
  if(!value)return;
  const spec=quickMidiPreset(value);
  if(spec!==undefined)stageQuickMidiRouting(spec);
});
document.getElementById("cbMidiBlend").addEventListener("change",e=>{
  const spec=structuredClone(quickSourceContext().route||quickMidiPreset("drums"));
  if(!spec)return;spec.blend_mode=e.target.value;stageQuickMidiRouting(spec);
});

let sectionMidiDraft=null, sectionMidiAdjustment=null, sectionMidiInherited=null;
let sectionMidiDirty=false, sectionMidiKey="", sectionMidiOwner=null;
let secUnifiedDirty=false,secUnifiedWeights={role_weights:{},track_weights:{}};
const unifiedSectionFields=["secUnifiedFocus","secUnifiedFidelity","secUnifiedDevelopment","secUnifiedSustain","secUnifiedBlend","secUnifiedPhrase","secUnifiedSupport","secUnifiedVocalPriority","secUnifiedAudioFillRolls"];
function readUnifiedSectionAdjustment(){
  const arrangement=state.data?.overrides?.source_arrangement;
  if(!arrangement)return null;
  const [focus,fidelity,development,sustain,blend,phrase,support,vocalPriority,audioFill]=unifiedSectionFields.map(id=>document.getElementById(id).value);
  const a={expected_source_sha256:arrangement.song.authorization.midi.sha256};
  if(focus){
    const [role,policy]=focus.split(":");
    a.primary_roles=focus==="all"||policy==="prefer"?[]:[role];
    a.lead_roles=focus==="all"?[]:[role];
    a.fallback=policy==="fallback"?"when_primary_absent":"never";
  }
  for(const [field,key] of [["role_weights","role"],["track_weights","track_id"]]){
    const entries=Object.entries(secUnifiedWeights[field]);
    if(entries.length)a[field]=entries.map(([id,percent])=>({[key]:id,percent}));
  }
  if(fidelity)a.fidelity=fidelity;
  if(development!=="")a.development_strength=Number(development);
  if(sustain!=="")a.sustain_rolls=Number(sustain);
  if(blend)a.blend=blend;
  if(phrase!=="")a.phrase_awareness=Number(phrase);
  if(support!=="")a.handoff_support=Number(support);
  if(vocalPriority)a.vocal_sustain_priority=vocalPriority==="on";
  if(audioFill)a.audio_fill_rolls=audioFill==="on";
  if((Number(development)>0||Number(sustain)>0||Number(phrase)>0)&&fidelity!=="develop")
    a.fidelity="develop";
  return Object.keys(a).length>1?a:null;
}
function paintUnifiedSection(reset=false,staged=null){
  const ov=state.data?.overrides,arr=ov?.source_arrangement,sec=ov?.sections?.[state.selectedSectionIdx];
  const isUnified=!!arr;
  document.getElementById("secUnifiedSource").hidden=!isUnified;
  document.getElementById("secTraditionalMidi").hidden=isUnified;
  document.getElementById("secAggregateSources").hidden=isUnified;
  document.getElementById("secUnifiedTracks").hidden=!isUnified;
  if(!isUnified)return false;
  const diff=document.getElementById("diffSelect").value,song=arr.song;
  const local=staged||sec?.difficulty_rules?.[diff]?.source_adjustment||sec?.source_adjustment;
  const external=(arr.sections||[]).some(x=>x.section_index===state.selectedSectionIdx);
  const unsupported=!!local&&Object.entries(local).some(([k,v])=>v!=null&&!["expected_source_sha256","primary_roles","lead_roles","fallback","fidelity","development_strength","sustain_rolls","role_weights","track_weights","blend","phrase_awareness","handoff_support","vocal_sustain_priority","audio_fill_rolls"].includes(k));
  const active=song.authorization.roles||[];
  if(reset){
    secUnifiedWeights={role_weights:Object.fromEntries((local?.role_weights||[]).map(w=>[w.role,w.percent])),
      track_weights:Object.fromEntries((local?.track_weights||[]).map(w=>[w.track_id,w.percent]))};
    const select=document.getElementById("secUnifiedFocus");
    select.replaceChildren(new Option("Inherit course",""),new Option("All authorized sources","all"));
    for(const role of active){
      const label=midiFamilyLabels[role]||role;
      for(const [policy,title] of [["only","only"],["prefer","preferred on collisions"],["fallback","first; fallback on silence"]]){
        if(policy==="fallback"&&active.length<2)continue;
        select.add(new Option(label+" · "+title,role+":"+policy));
      }
    }
    const p=local?.primary_roles,l=local?.lead_roles;
    const focus=p==null?"":p.length===0?(l?.length?l[0]+":prefer":"all"):p[0]+(local.fallback==="when_primary_absent"?":fallback":":only");
    select.value=focus;
    document.getElementById("secUnifiedFidelity").value=local?.fidelity||"";
    document.getElementById("secUnifiedBlend").value=local?.blend||"";
    document.getElementById("secUnifiedVocalPriority").value=local?.vocal_sustain_priority==null?"":local.vocal_sustain_priority?"on":"off";
    document.getElementById("secUnifiedAudioFillRolls").value=local?.audio_fill_rolls==null?"":local.audio_fill_rolls?"on":"off";
    for(const [id,key] of [["secUnifiedDevelopment","development_strength"],["secUnifiedSustain","sustain_rolls"],["secUnifiedPhrase","phrase_awareness"],["secUnifiedSupport","handoff_support"]]){
      const el=document.getElementById(id),v=local?.[key];
      if(v!=null&&!Array.from(el.options).some(o=>o.value===String(v)))el.add(new Option(v+"%",String(v)));
      el.value=v==null?"":String(v);
    }
  }
  const course=arr.course_rules?.[diff]?.adjustment;
  const disabled=!sec||!!state.importId||external||unsupported||!song.authorization.midi;
  const tracks=document.getElementById("secUnifiedTracks");
  const tracksOpen=tracks.querySelector("details")?.open||false;
  tracks.replaceChildren();
  const ids=song.authorization.midi?.track_ids||[];
  const inventory=instrumentReferenceData;
  const renderWeight=(parent,field,key,title,inherited)=>{
    const row=document.createElement("div");row.className="sec-unified-track";
    const label=document.createElement("label"),slider=document.createElement("input"),value=document.createElement("span"),reset=document.createElement("button");
    label.textContent=title;slider.type="range";slider.min=0;slider.max=100;slider.step=5;
    slider.title=title+" inclusion for this section; zero excludes the source.";slider.setAttribute("aria-label",slider.title);
    slider.value=secUnifiedWeights[field][key]??inherited;slider.disabled=disabled;
    value.textContent=slider.value+"%"+(Object.hasOwn(secUnifiedWeights[field],key)?" *":"");
    reset.textContent="↺";reset.type="button";reset.title="Inherit song/course weight";reset.disabled=disabled||!Object.hasOwn(secUnifiedWeights[field],key);
    slider.addEventListener("input",()=>{value.textContent=slider.value+"%";});
    slider.addEventListener("change",()=>{secUnifiedWeights[field][key]=Number(slider.value);secUnifiedDirty=true;value.textContent=slider.value+"% *";reset.disabled=false;});
    reset.addEventListener("click",()=>{delete secUnifiedWeights[field][key];secUnifiedDirty=true;markSectionProfileModified();paintUnifiedSection();});
    const controls=document.createElement("div");controls.className="sec-unified-weight";controls.append(slider,value,reset);row.append(label,controls);parent.append(row);
  };
  for(const role of song.authorization.roles||[]){
    const inherited=(course?.role_weights||[]).find(w=>w.role===role)?.percent??(song.role_weights||[]).find(w=>w.role===role)?.percent??100;
    renderWeight(tracks,"role_weights",role,midiFamilyLabels[role]||role,inherited);
  }
  const details=document.createElement("details"),summary=document.createElement("summary");summary.textContent="Individual authorized MIDI tracks";details.open=tracksOpen;details.append(summary);
  for(const t of (inventory?.sha256===song.authorization.midi?.sha256?inventory.tracks:[])){
    if(!ids.includes(t.id))continue;
    const inherited=(course?.track_weights||[]).find(w=>w.track_id===t.id)?.percent??(song.track_weights||[]).find(w=>w.track_id===t.id)?.percent??100;
    renderWeight(details,"track_weights",t.id,t.name||t.id,inherited);
  }
  if(details.children.length>1)tracks.append(details);
  if(!tracks.children.length)tracks.textContent="Verified MIDI inventory not available.";
  for(const id of unifiedSectionFields)document.getElementById(id).disabled=disabled;
  const effective=course?.primary_roles?.length?course.primary_roles.join(", "):song.primary_roles?.length?song.primary_roles.join(", "):"all authorized families";
  document.getElementById("secUnifiedSummary").textContent=external||unsupported?"Existing advanced source scope — retained, not editable here.":("Course focus: "+effective+" · Authorized: "+active.join(", ")+(secUnifiedDirty?" · Staged: Rebuild Section to apply.":""));
  return true;
}
for(const id of unifiedSectionFields)document.getElementById(id).addEventListener("change",()=>{
  const f=document.getElementById("secUnifiedFidelity");
  const blend=document.getElementById("secUnifiedBlend"),support=document.getElementById("secUnifiedSupport");
  if(id==="secUnifiedSupport"&&Number(support.value)>0)blend.value="adaptive_handoff";
  if(id==="secUnifiedBlend"&&blend.value!=="adaptive_handoff")support.value="0";
  if(f.value==="preserve"||f.value==="revoice"){
    if(id==="secUnifiedFidelity"){document.getElementById("secUnifiedDevelopment").value="0";document.getElementById("secUnifiedSustain").value="0";document.getElementById("secUnifiedPhrase").value="0";}
    else if(id==="secUnifiedDevelopment"||id==="secUnifiedSustain"||id==="secUnifiedPhrase")f.value="develop";
  }
  secUnifiedDirty=true;paintUnifiedSection();
});

const sectionMidiMode=()=>document.getElementById("secMidiMode");
function sectionMidiContext(){
  const overrides=state.data?.overrides;
  const sec=overrides?.sections?.[state.selectedSectionIdx];
  const diff=document.getElementById("diffSelect").value;
  return {sec,diff,local:TaikoSectionMidi.courseRule(sec,diff,overrides),global:overrides?.midi_routing};
}
function populateSectionMidiRouting(force=false){
  const mode=sectionMidiMode();if(!mode)return;
  const {sec,diff,local,global}=sectionMidiContext();
  const key=(state.songId||"")+":"+state.selectedSectionIdx+":"+diff;
  if((sectionMidiDirty||secUnifiedDirty)&&sectionMidiKey===key&&sectionMidiOwner===sec){paintSectionMidiRouting();return;}
  sectionMidiKey=key;sectionMidiOwner=sec;sectionMidiDirty=false;secUnifiedDirty=false;
  if(paintUnifiedSection(true)){sectionMidiDraft=null;sectionMidiAdjustment=null;sectionMidiInherited=null;mode.value="inherit";return;}
  mode.disabled=!sec||!!state.importId;
  mode.value=local?.midi_routing_mode||"inherit";
  sectionMidiAdjustment=local?.midi_routing_adjustment?structuredClone(local.midi_routing_adjustment):null;
  sectionMidiInherited=null;sectionMidiDraft=null;
  try{
    sectionMidiInherited=TaikoSectionMidi.resolve(sec,global);
    sectionMidiDraft=TaikoSectionMidi.resolve(local,sectionMidiInherited);
  }catch(error){
    // Do not quietly replace a stale or unresolved override on load.
    if(mode.value==="tracks")sectionMidiDraft=structuredClone(local?.midi_routing||null);
  }
  paintSectionMidiRouting();
}
function newSectionMidiDraft(){
  const data=instrumentReferenceData;
  if(!data)return false;
  if(!sectionMidiDraft||sectionMidiDraft.sha256!==data.sha256){
    sectionMidiDraft={sha256:data.sha256,selected_ids:data.tracks.map(t=>t.id),
      role_weights:Object.fromEntries(Object.keys(midiFamilyLabels).map(r=>[r,r==="drums"?100:0])),track_weights:{},blend_mode:"simultaneous"};
  }
  return true;
}
function readSectionMidiRouting(){
  const mode=sectionMidiMode()?.value||"inherit";
  return {midi_routing_mode:mode,
    midi_routing:mode==="tracks"?structuredClone(sectionMidiDraft):null,
    midi_routing_adjustment:mode==="adjust"?structuredClone(sectionMidiAdjustment):null};
}
function setSectionMidiValue(field,value,key=null){
  if(!sectionMidiDraft)return;
  if(sectionMidiMode().value==="adjust"){
    if(!sectionMidiAdjustment||!sectionMidiInherited)return;
    TaikoSectionMidi.set(sectionMidiAdjustment,field,value,key);
    sectionMidiDraft=TaikoSectionMidi.resolvePatch(sectionMidiInherited,sectionMidiAdjustment);
  }else{
    if(key!=null)sectionMidiDraft[field][key]=value;
    else sectionMidiDraft[field]=structuredClone(value);
  }
  sectionMidiDirty=true;
  document.getElementById("secMidiStatus").textContent="Routing changes staged · Rebuild Section to apply.";
}
function paintSectionMidiRouting(){
  if(paintUnifiedSection())return;
  const mode=sectionMidiMode(),data=instrumentReferenceData;
  if(!mode)return;
  const panel=document.getElementById("secMidiRows"),status=document.getElementById("secMidiStatus");
  const preset=document.getElementById("secMidiPreset"),reset=document.getElementById("secMidiResetAdjust");
  const tracksOpen=panel.querySelector("details")?.open||false;
  panel.replaceChildren();
  preset.disabled=mode.disabled||!data;
  reset.disabled=mode.disabled||mode.value!=="adjust"||!sectionMidiInherited||!data;
  mode.querySelector('option[value="adjust"]').disabled=!data||sectionMidiInherited?.sha256!==data.sha256;
  const blend=document.getElementById("secMidiBlend"),editable=["tracks","adjust"].includes(mode.value);
  const verified=!!(data&&sectionMidiDraft&&sectionMidiDraft.sha256===data.sha256);
  const enabled=!mode.disabled&&editable&&verified;
  blend.disabled=!enabled;blend.value=sectionMidiDraft?.blend_mode||"simultaneous";
  midiDevelopmentControls("secMidi",sectionMidiDraft,!enabled);
  if(mode.value==="adjust"){
    for(const [suffix,field] of [["Development","instrument_development"],["Phrasing","instrument_phrasing"],["Support","handoff_support"],["Sustain","sustain_rolls"]]){
      const label=document.getElementById("secMidi"+suffix+"Value");
      if(label&&sectionMidiAdjustment?.[field]!=null)label.textContent+=" *";
    }
  }
  if(mode.disabled){status.textContent="Select a section to edit its routing.";return;}
  if(mode.value==="legacy"){status.textContent="Legacy rhythm controls active for this course.";return;}
  if(!data){status.textContent="Verified MIDI tracks not available. Full build may be needed.";return;}
  if(!verified){
    status.textContent=mode.value==="inherit"&&!sectionMidiDraft?
      "No inherited MIDI track routing. Choose Custom MIDI tracks to enable it.":
      "No matching MIDI route. Choose a custom preset or restore the inherited route.";
    return;
  }
  status.textContent=mode.value==="inherit"?"Inherits shared section / song routing. Choose Adjust for local changes.":
    mode.value==="adjust"?"Only edited values override the inherited route. Reset an individual weight or all adjustments to inherit again.":
    "Independent track selection and weights for this course and section.";
  if(mode.value==="adjust"&&sectionMidiAdjustment){
    const changed=[];
    if(sectionMidiAdjustment.selected_ids!=null)changed.push("selection");
    if(Object.keys(sectionMidiAdjustment.role_weights||{}).length)changed.push("family weights");
    if(Object.keys(sectionMidiAdjustment.track_weights||{}).length)changed.push("track weights");
    for(const [field,label] of [["blend_mode","blend"],["instrument_development","bursts"],["instrument_phrasing","phrasing"],["handoff_support","handoff accents"],["sustain_rolls","sustain rolls"]]){
      if(sectionMidiAdjustment[field]!=null)changed.push(label);
    }
    status.textContent+=" · Overrides: "+(changed.join(", ")||"none");
  }
  const control=(field,key,value,title)=>{
    const wrap=document.createElement("span"),slider=document.createElement("input"),label=document.createElement("span");
    wrap.style.cssText="display:flex;align-items:center;gap:5px";
    slider.type="range";slider.min=0;slider.max=100;slider.step=5;slider.value=value;slider.style.width="100px";slider.title=title;slider.disabled=!enabled;
    slider.setAttribute("aria-label",title);
    const overridden=()=>mode.value==="adjust"&&Object.hasOwn(sectionMidiAdjustment?.[field]||{},key);
    const updateLabel=()=>{label.textContent=slider.value+"%"+(overridden()?" *":"");};
    const undo=document.createElement("button");undo.type="button";undo.textContent="↺";
    undo.title="Inherit this weight again";undo.setAttribute("aria-label",undo.title);undo.hidden=mode.value!=="adjust";undo.disabled=!enabled||!overridden();
    slider.addEventListener("input",()=>{label.textContent=slider.value+"%";});
    slider.addEventListener("change",()=>{setSectionMidiValue(field,+slider.value,key);updateLabel();undo.disabled=!overridden();});
    undo.addEventListener("click",()=>{TaikoSectionMidi.clear(sectionMidiAdjustment,field,key);sectionMidiDraft=TaikoSectionMidi.resolvePatch(sectionMidiInherited,sectionMidiAdjustment);sectionMidiDirty=true;paintSectionMidiRouting();});
    updateLabel();wrap.append(slider,label,undo);return wrap;
  };
  const checkbox=(members,labelText)=>{
    const label=document.createElement("label"),cb=document.createElement("input");
    cb.type="checkbox";cb.checked=members.every(t=>sectionMidiDraft.selected_ids.includes(t.id));
    cb.indeterminate=!cb.checked&&members.some(t=>sectionMidiDraft.selected_ids.includes(t.id));
    cb.disabled=!enabled;cb.title="Include these MIDI tracks in section routing; zero weight still excludes a selected source.";
    cb.addEventListener("change",()=>{const ids=new Set(sectionMidiDraft.selected_ids);for(const t of members)cb.checked?ids.add(t.id):ids.delete(t.id);setSectionMidiValue("selected_ids",[...ids]);paintSectionMidiRouting();});
    label.append(cb,document.createTextNode(" "+labelText));return label;
  };
  for(const role of Object.keys(midiFamilyLabels)){
    const rows=data.tracks.filter(t=>t.role===role);if(!rows.length)continue;
    const row=document.createElement("div");row.style.cssText="display:flex;align-items:center;justify-content:space-between;gap:8px";
    row.append(checkbox(rows,midiFamilyLabels[role]),control("role_weights",role,sectionMidiDraft.role_weights[role]??100,"Family inclusion after duplicate attacks are combined. 0 excludes this family."));panel.append(row);
  }
  const details=document.createElement("details"),summary=document.createElement("summary");summary.textContent="Individual MIDI tracks";details.open=tracksOpen;details.append(summary);
  for(const t of data.tracks){
    const row=document.createElement("div");row.style.cssText="display:flex;align-items:center;justify-content:space-between;gap:8px";
    row.append(checkbox([t],instrumentReferenceLabel(t)),control("track_weights",t.id,sectionMidiDraft.track_weights[t.id]??100,"Individual track inclusion before family weighting. 0 excludes this track."));details.append(row);
  }
  panel.append(details);
}
bindMidiDevelopment("secMidi",(field,value)=>{
  setSectionMidiValue(field,value);paintSectionMidiRouting();
});
document.getElementById("secMidiBlend").addEventListener("change",e=>{
  setSectionMidiValue("blend_mode",e.target.value);paintSectionMidiRouting();
});
document.getElementById("secMidiMode").addEventListener("change",()=>{
  const mode=sectionMidiMode();sectionMidiDirty=true;
  if(mode.value==="adjust"){
    if(!sectionMidiInherited||sectionMidiInherited.sha256!==instrumentReferenceData?.sha256){
      mode.value="inherit";sectionMidiDraft=sectionMidiInherited?structuredClone(sectionMidiInherited):null;
      showToast("Enable verified song MIDI routing before choosing Adjust.");
    }else{
      sectionMidiAdjustment=TaikoSectionMidi.adjustment(sectionMidiInherited);
      sectionMidiDraft=TaikoSectionMidi.resolvePatch(sectionMidiInherited,sectionMidiAdjustment);
    }
  }else if(mode.value==="inherit"){
    sectionMidiAdjustment=null;sectionMidiDraft=sectionMidiInherited?structuredClone(sectionMidiInherited):null;
  }else if(mode.value==="tracks"){
    sectionMidiAdjustment=null;newSectionMidiDraft();
  }else{sectionMidiAdjustment=null;sectionMidiDraft=null;}
  paintSectionMidiRouting();
});
document.getElementById("secMidiResetAdjust").addEventListener("click",()=>{
  if(sectionMidiMode().value!=="adjust"||!sectionMidiInherited)return;
  sectionMidiAdjustment=TaikoSectionMidi.adjustment(sectionMidiInherited);
  sectionMidiDraft=TaikoSectionMidi.resolvePatch(sectionMidiInherited,sectionMidiAdjustment);
  sectionMidiDirty=true;paintSectionMidiRouting();
});
document.getElementById("secMidiPreset").addEventListener("change",e=>{
  const value=e.target.value;e.target.value="";
  if(!value||!instrumentReferenceData)return;
  let spec;
  try{spec=TaikoProfiles.midiPreset(value,instrumentReferenceData);}
  catch(error){showToast(error.message);return;}
  sectionMidiDraft=spec;sectionMidiAdjustment=null;
  sectionMidiMode().value=spec?"tracks":"legacy";
  sectionMidiDirty=true;paintSectionMidiRouting();
});

let instrumentReferenceToken=0, instrumentReferenceTracks=[], instrumentReferenceId="drums";
function instrumentReferenceLabel(track){
  return track.name+" · "+track.role+" [T"+(track.track_index+1)+"/Ch"+track.channel+"]";
}
function resetInstrumentReferences(){
  instrumentReferenceToken++;
  instrumentReferenceTracks=[];instrumentReferenceData=null;instrumentReferenceId="drums";
  const select=document.getElementById("instrumentReferenceSelect");
  select.replaceChildren(new Option("Drums (combined)","drums"),new Option("Off","off"));
  select.value="drums";
  select.title="Aligned MIDI reference. Drum reference audio is unchanged.";
  populateSectionMidiRouting(true);
  paintQuickMidiRouting(chartBuilderDraft?.overrides||state.data?.overrides);
}
async function loadInstrumentReferences(songId){
  resetInstrumentReferences();
  if(!songId||state.importId)return;
  const token=instrumentReferenceToken;
  const select=document.getElementById("instrumentReferenceSelect");
  select.title="Loading aligned MIDI tracks…";
  try{
    const response=await fetch("/api/editor/instrument-references/"+encodeURIComponent(songId));
    if(!response.ok)throw Error("HTTP "+response.status);
    const data=await response.json();
    if(token!==instrumentReferenceToken||state.songId!==songId)return;
    if(data.status!=="aligned"){
      select.title=data.message||"Individual MIDI references unavailable.";
      const unavailable=new Option("Individual tracks unavailable","unavailable");unavailable.disabled=true;select.append(unavailable);
      window.TaikoDiagnostics?.log("editor","Instrument reference: "+select.title,songId);
      return;
    }
    instrumentReferenceData=data;
    instrumentReferenceTracks=[...combinedInstrumentTracks(data.tracks||[]),...(data.tracks||[])];
    select.replaceChildren(new Option("Drums (combined)","drums"));
    for(const track of instrumentReferenceTracks){
      track.events.sort((a,b)=>a.time_sec-b.time_sec);
      let furthest=-Infinity;
      track.endPrefix=track.events.map(e=>furthest=Math.max(furthest,e.time_sec+e.duration_sec));
      const option=new Option(track.id.startsWith("family:")?track.name:instrumentReferenceLabel(track),track.id);
      select.append(option);
    }
    select.append(new Option("Off","off"));
    populateSectionMidiRouting(true);
    paintQuickMidiRouting(chartBuilderDraft?.overrides||state.data?.overrides);
    select.title="Verified aligned MIDI tracks. Read-only; changes neither chart nor reference audio.";
    let saved="drums";
    try{saved=localStorage.getItem("taikolab-instrument-reference:"+songId)||"drums";}catch(_){}
    if([...select.options].some(o=>o.value===saved)) instrumentReferenceId=select.value=saved;
  }catch(e){
    if(token!==instrumentReferenceToken||state.songId!==songId)return;
    select.title="Instrument reference unavailable: "+e.message;
  }
}
function drawInstrumentReference(ctx,xForTime,W,ghostY,laneZoom){
  const track=instrumentReferenceTracks.find(t=>t.id===instrumentReferenceId);
  if(!track||instrumentReferenceId==="off")return;
  const colors={bass:"#e9b65e",guitar:"#e49c66",vocals:"#bf9de8",keys:"#71c9db",drums:"#72c8a4",percussion:"#72c8a4",other:"#a3b7ca"};
  const color=colors[track.role]||colors.other;
  const radius=Math.max(2,8*Math.min(1,laneZoom/180));
  ctx.save();ctx.fillStyle=color;ctx.strokeStyle=color;
  // Binary-search the first interval that can reach the left edge, including
  // a sustained note whose onset is outside the current viewport.
  let lo=0,hi=track.events.length;
  while(lo<hi){const m=(lo+hi)>>1;if(xForTime(track.endPrefix[m])<-10)lo=m+1;else hi=m;}
  for(let i=lo;i<track.events.length;i++){
    const hit=track.events[i];
    if(xForTime(hit.time_sec)>W+10)break;
    const x=xForTime(hit.time_sec), end=xForTime(hit.time_sec+hit.duration_sec);
    if(Math.max(x,end)<-10||Math.min(x,end)>W+10)continue;
    // Sustained vocals and other pitched instruments use true MIDI note-off intervals.
    if(hit.duration_sec>0&&Math.abs(end-x)>radius*2){
      ctx.globalAlpha=0.55;ctx.fillRect(Math.max(0,Math.min(x,end)),ghostY-radius*.45,
        Math.max(0,Math.min(W,Math.max(x,end))-Math.max(0,Math.min(x,end))),Math.max(2,radius*.9));
    }
    if(x>=-10&&x<=W+10){
      ctx.globalAlpha=.92;ctx.beginPath();ctx.arc(x,ghostY,radius,0,Math.PI*2);ctx.fill();
    }
  }
  ctx.restore();
}
document.getElementById("instrumentReferenceSelect").addEventListener("change",e=>{
  instrumentReferenceId=e.target.value;
  if(state.songId&&!state.importId){try{localStorage.setItem("taikolab-instrument-reference:"+state.songId,instrumentReferenceId);}catch(_){}}
});

function drawDifficultyGhost(ctx,xForTime,W,H,ghostY){
  const choice=ghostChoice();if(!choice.enabled)return;
  const difficulty=choice.course;
  const course=state.data?.chart?.courses?.find(c=>c.difficulty===difficulty);
  if(!course||getVisibleChartBuilderPreview())return;
  const offset=state.importId?0:(state.data?.overrides?.global_offset_ms||0)/1000;
  if(!comparisonCache||comparisonCache.course!==course||comparisonCache.seq!==state.editSeq||comparisonCache.offset!==offset)
    comparisonCache={course,seq:state.editSeq,offset,...TaikoComparison.ghostEvents(course,offset)};
  const y=Math.min(H-19,ghostY+19);
  ctx.save();ctx.globalAlpha=.9;ctx.lineWidth=2;
  for(const r of comparisonCache.rolls){
    const a=xForTime(r.start),b=xForTime(r.end);if(Math.max(a,b)<0||Math.min(a,b)>W)continue;
    ctx.strokeStyle="#d6b454";ctx.beginPath();ctx.moveTo(a,y);ctx.lineTo(b,y);ctx.stroke();
  }
  for(const n of comparisonCache.hits){
    const x=xForTime(n.time);if(x<-8||x>W+8)continue;
    ctx.strokeStyle=n.code%2?"#f47761":"#64b5f6";
    ctx.fillStyle=ctx.strokeStyle;
    ctx.beginPath();ctx.arc(x,y,n.code>=3?7:5,0,Math.PI*2);
    ctx.globalAlpha=.34;ctx.fill();ctx.globalAlpha=.95;ctx.stroke();
  }
  ctx.fillStyle="#a5b9d0";ctx.font="10px sans-serif";ctx.fillText((COURSE_LABELS[difficulty]||difficulty).toUpperCase()+" · COURSE GHOST (READ ONLY)",12,Math.min(H-4,y+13));
  ctx.restore();
}
function analyzeSelectionDna(){
  const course=getActiveCourse();if(!course)return;
  const {notes,rolls}=computeFlattenedEvents(course);
  const exact=comparisonSelectionRange(course);
  const offset=state.importId?0:(state.data?.overrides?.global_offset_ms||0)/1000;
  let seconds=null;
  if(exact){
    const times=getBaseBarlinesForCourse(course);
    const at=u=>{const i=Math.floor(u);return i>=times.length-1?times.at(-1):times[i]+(u-i)*(times[i+1]-times[i]);};
    const a=at(exact.lo),b=at(exact.hi);if(Number.isFinite(a)&&Number.isFinite(b)&&b>a)seconds=[a+offset,b+offset];
  }
  const den=burstSelectionGrid();
  const d=TaikoComparison.dna(notes,rolls,state.selectedKeys,state.selectedRollKeys,course.measures,den,TaikoNavigation,seconds,includeEighthBursts());
  document.getElementById("selectionDnaResult").textContent=!d.hits&&!d.rolls?"No notes or rolls selected.":
    d.hits+" hits · "+d.rolls+" rolls · "+d.big+" big · "+(d.hits?Math.round(d.ka/d.hits*100):0)+"% Ka\n"+
    d.duration.toFixed(2)+" s · Avg NPS "+(d.avg===null?"—":d.avg.toFixed(2))+" · Peak 1s "+d.peak+"\n"+
    (den==="auto"?"Auto":"1/"+den)+" groups: "+d.groups[2]+" doubles · "+d.groups[3]+" triples · "+d.groups[4]+" quads · "+d.groups[5]+" streams"+
    (d.partial?" · "+d.partial+" partial groups excluded":"");
}
async function repeatSelectedMotif(){
  if(!selectionOperationReady())return;
  if(!globalThis.TaikoSelectionTools?.planWrites||!globalThis.TaikoComparison?.motifPlan)return showToast("Exact selection tools unavailable; motif repetition disabled.");
  if(state.selectedRollKeys.size)return showToast("Motif repetition currently supports ordinary hits only.");
  if(typeof activeSelectedNotes!=="function")return showToast("Selection editing helper unavailable.");
  const active=activeSelectedNotes();if(!active||!active.selected.length)return showToast("Select ordinary notes first.");
  const {course,selected}=active, data=state.data, seq=state.editSeq, signature=comparisonSelectionSignature();
  const keys=new Set(selected.map(n=>TaikoSelectionTools.key(course.difficulty,n.mIdx,n.sIdx,n.grid)));
  const options=motifInputs(course,selected);if(options.error)return showToast(options.error);
  const range=options.range;
  const plan=TaikoComparison.motifPlan(TaikoSelectionTools,course,keys,range,options.target,options.count,options.variation,options.overwrite,data.overrides.note_edits);
  if(plan.error)return showToast(plan.error);
  if(!await labConfirm("Repeat selected motif?",
    "Source #"+plan.first+"–#"+(plan.last-1)+" → target #"+plan.target+"–#"+(plan.stop-1)+
    ". Copy "+plan.copied+" hits ("+plan.flipped+" recolored); remove "+plan.removed+" existing destination hits. Whole destination bars are replaced, including rests. Source and other difficulties remain unchanged. One undo step.","Repeat motif"))return;
  if(state.data!==data||state.editSeq!==seq||getActiveCourse()!==course||signature!==comparisonSelectionSignature()||!selectionOperationReady())return;
  saveUndoPoint("Repeat selected motif");
  Object.assign(data.overrides.note_edits ||= {},plan.patch);
  for(const [i,notes] of plan.arrays)course.measures[i].notes=notes;
  finishLocalNoteEdit();
  if(range){rememberOverwriteRange(range,course);updateSelectionUI();}
  showToast("Repeated motif: "+plan.copied+" hits, "+plan.flipped+" recolored.");
}

document.getElementById("btnAdvancedInvert").addEventListener("click",()=>applyAdvancedSelection(true));
document.getElementById("btnSelectionDna").addEventListener("click",analyzeSelectionDna);
document.getElementById("btnRepeatMotif").addEventListener("click",repeatSelectedMotif);
document.getElementById("advancedSelectionSubdivision").addEventListener("change",refreshComparisonControls);
document.getElementById("advancedSelectionEighth").addEventListener("change",refreshComparisonControls);
for(const id of ["difficultyGhost","difficultyGhostQuick"])
  document.getElementById(id).addEventListener("change",e=>selectGhostCourse(e.target.value));
for(const id of ["btnDifficultyGhost","btnDifficultyGhostQuick"])
  document.getElementById(id).addEventListener("click",toggleDifficultyGhost);
for(const id of ["motifDestinationMode","motifDestination","motifCopies","motifVariation","motifOverwrite"]){
  document.getElementById(id).addEventListener("change",refreshMotifPreview);
  document.getElementById(id).addEventListener("input",refreshMotifPreview);
}
const laneScroll = document.getElementById("laneScroll");
laneScroll.addEventListener("pointerdown", () => { state.scrubbingLane = true; });
laneScroll.addEventListener("input", (e) => {
  state.scrubbingLane = true;
  seekToSec(parseFloat(e.target.value || "0"));
});
laneScroll.addEventListener("change", () => { state.scrubbingLane = false; });
laneScroll.addEventListener("pointerup", () => { state.scrubbingLane = false; });
laneScroll.addEventListener("pointercancel", () => { state.scrubbingLane = false; });
laneScroll.addEventListener("lostpointercapture", () => { state.scrubbingLane = false; });

document.getElementById("waveZoom").addEventListener("input", (e) => {
  if (hasWaveAudio()) {
    wavesurfer.zoom(Number(e.target.value));
  }
});
document.getElementById("btnWaveFit").addEventListener("click", () => {
  const slider = document.getElementById("waveZoom");
  slider.value = "0";
  if (hasWaveAudio()) {
    wavesurfer.zoom(0);
  }
});

document.querySelectorAll(".tool-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    setEditorTool(btn.dataset.tool);
    document.getElementById("taikoCanvas").focus({preventScroll:true});
  });
});

document.querySelectorAll("select").forEach((sel) => {
  sel.addEventListener("change", () => sel.blur());
});

document.getElementById("btnTimingGridMode").addEventListener("click",()=>setEditorTool("grid"));
document.getElementById("btnShowTimingPanel").addEventListener("click",()=>window.TaikoSidePanels?.toggle("timing"));
/* STUDIO_TRANSPORT_MIXER_REMOVED */
document.getElementById("btnMovePinToPlayhead").addEventListener("click",()=>{
  if(!selectionOperationReady()||!timingEditAllowed())return;
  const course=getActiveCourse(),idx=state.gridAnchorIdx;
  if(!course?.measures.length||!Number.isInteger(idx))return showToast("Pin a barline first.");
  const times=timingRawBarlines(course);
  if(idx<0||idx>=times.length)return showToast("Pin is no longer valid.");
  const target=getCurrentTimeSec()-sectionDisplayOffset();
  const shift=document.getElementById("chkShiftFollowing").checked;
  const result=computeBarlineDragResult(times,course,idx,target,null,shift);
  if(Math.abs(result.times[idx]-target)>.002)return showToast("Target is outside the safe timing range.");
  if(Math.abs(times[idx]-target)<.001)return showToast("Pin already matches the playhead.");
  if(applyTimingBarlines(result.times,"Move Pin to Playhead",{},null,idx===course.measures.length))
    showToast("Pinned barline moved to playhead. Note slots preserved.");
});
document.getElementById("btnResetGrid").addEventListener("click", async () => {
  if (await deriveTimingGrid({barline_times:[]}, "Reset Grid")) {
    state.gridAnchorIdx = null;
    state.gridPreviewTimes = null;
    updateGridUI();
    showToast("Restored original barlines (notes locked).");
  }
});

document.getElementById("btnStraightenGridRange").addEventListener("click", straightenGridRange);

document.getElementById("scenePresetInput")?.addEventListener("change", (e) => {
  const customInput = document.getElementById("customScenePresetInput");
  if (e.target.value === "__custom__") {
    customInput.value = "";
    customInput.classList.remove("hidden");
    customInput.focus();
    return;
  }
  customInput.value = "";
  customInput.classList.add("hidden");
  commitScenePreset(e.target.value);
});
document.getElementById("customScenePresetInput")?.addEventListener("change", (e) => {
  commitScenePreset(e.target.value);
});

document.getElementById("btnAutoSyncPins")?.addEventListener("click", async () => {
  if((state.data?.overrides?.meter_pair_starts?.length || state.data?.overrides?.meter_pair_singletons?.length))return showToast("Source-index Auto-Sync is unavailable on paired grids. Manual grid movement is supported.");
  if (!state.data || state.importId) {
    showToast("Auto-Sync Between Pins works on workspace songs with audio.");
    return;
  }
  const course = getActiveCourse();
  if (!course || !course.measures.length) return;
  const barlines = getBaseBarlinesForCourse(course);

  let startBar = null;
  let endBar = null;
  if (state.gridAnchorIdx !== null) {
    const offset = (state.data.overrides.global_offset_ms || 0) / 1000.0;
    const playAudioT = getCurrentTimeSec() - offset;
    let nearestBar = 0;
    let bestDist = Infinity;
    for (let i = 0; i < barlines.length; i++) {
      const d = Math.abs(barlines[i] - playAudioT);
      if (d < bestDist) {
        bestDist = d;
        nearestBar = i;
      }
    }
    startBar = Math.min(state.gridAnchorIdx, nearestBar);
    endBar = Math.max(state.gridAnchorIdx, nearestBar);
  } else if (hasSelection()) {
    const { notes, rolls } = computeFlattenedEvents(course);
    const indices = [];
    for (const n of notes) if (state.selectedKeys.has(n.key)) indices.push(n.mIdx);
    for (const r of rolls) if (state.selectedRollKeys.has(r.startKey)) indices.push(r.mIdx, r.endMIdx);
    if (indices.length) {
      startBar = Math.min(...indices);
      endBar = Math.max(...indices) + 1;
    }
  }

  if (startBar === null || endBar === null || endBar - startBar < 2) {
    showToast("Double-click an exposed barline to pin it and move playhead across >= 2 bars (or select >= 2 bars).");
    return;
  }

  if (!timingEditAllowed()) return;
  const timingToken = timingRequestStamp();
  const res = await fetch(`/api/songs/${encodeURIComponent(state.songId)}/grid/sync-between-pins`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      barline_times: barlines, start_bar: startBar, end_bar: endBar,
      overrides: state.data.overrides,
      meters: course.measures.map(m => [m.numerator, m.denominator]),
    }),
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not auto-sync between pins");
    return;
  }
  const json = await res.json();
  if (!timingRequestCurrent(timingToken)) return;
  if (json.changed === false) {
    showToast(json.reason || "No timing change suggested.");
    return;
  }
  if (applyTimingBarlines(json.barline_times, "Auto-Sync Between Pins")) {
    const method = json.alignment_mode === "source" ? "Source-aware" : "Legacy";
    showToast(`${method} pin repair: bars #${startBar}–#${endBar - 1} (notes locked)!`);
  }
});
document.getElementById("btnInchLeft").addEventListener("click", () => nudgeSelection(-1));
document.getElementById("btnInchRight").addEventListener("click", () => nudgeSelection(1));
document.getElementById("btnSelectAll").addEventListener("click", () => {
  setEditorTool("select");
  selectAllChartItems();
});
document.getElementById("btnSelectSectionNotes").addEventListener("click", selectSectionNotes);
document.getElementById("btnSendSelection").addEventListener("click",()=>sendChartRange());
document.getElementById("btnSendSection").addEventListener("click",()=>{
  const sec=state.data?.overrides?.sections?.[state.selectedSectionIdx];if(sec)sendChartRange(sec);
});
document.getElementById("btnSmallSelection").addEventListener("click",()=>applySelectionColorAdjustments(false,true));
document.getElementById("btnBigSelection").addEventListener("click",()=>applySelectionColorAdjustments(false,false,true));
document.getElementById("btnApplyKaBalance").addEventListener("click",()=>applySelectionColorAdjustments());
document.getElementById("btnShuffleKaBalance").addEventListener("click",()=>applySelectionColorAdjustments(true));
document.getElementById("btnApplySelectionComplexity").addEventListener("click",applySelectionRhythm);
document.getElementById("selectionKa").addEventListener("input",e=>document.getElementById("selectionKaValue").textContent=e.target.value+"%");
document.getElementById("selectionComplexity").addEventListener("input",e=>{
  const v=Number(e.target.value);document.getElementById("selectionComplexityValue").textContent=v+"% ("+(v===50?"neutral":v<50?"simplify":"enrich")+")";
});
document.getElementById("btnRemoveBigNotes").addEventListener("click", () => {
  const active = getActiveCourse();
  if (!active) return;
  const scope = document.getElementById("removeBigScope").value;
  removeBigNotes(scope === "all" ? state.data.chart.courses.map(c=>c.difficulty) : [active.difficulty]);
});
document.getElementById("btnRemoveSectionBigNotes").addEventListener("click", () => {
  const section = state.data?.overrides?.sections?.[state.selectedSectionIdx], active = getActiveCourse();
  if (active && section) removeBigNotes([active.difficulty],section);
});
document.getElementById("btnFlipSelection").addEventListener("click", flipSelectionColors);
document.getElementById("btnSetDonSelection").addEventListener("click", () => setSelectionColor("don"));
document.getElementById("btnSetKaSelection").addEventListener("click", () => setSelectionColor("ka"));
document.getElementById("btnSetBigDonSelection").addEventListener("click", () => setSelectionColor("don", true));
document.getElementById("btnSetBigKaSelection").addEventListener("click", () => setSelectionColor("ka", true));
document.getElementById("btnCopySelection").addEventListener("click", copySelection);
document.getElementById("btnPasteSelection").addEventListener("click", pasteSelection);
document.getElementById("btnDeleteSelection").addEventListener("click", deleteSelection);
document.getElementById("btnClearSelection").addEventListener("click", clearSelection);

// Lane-speed adjustments are independent of staged arrangement changes.
function setChartBuilderVisible(visible) {
  document.getElementById("chartControlsCard").classList.toggle("hidden", !visible);
  const toggle = document.getElementById("btnToggleChartControls");
  toggle.classList.toggle("btn-accent", visible);
  toggle.setAttribute("aria-expanded", String(visible));
}

let chartBuilderClosePrompt = false;
async function toggleChartBuilder() {
  const card = document.getElementById("chartControlsCard");
  if (card.classList.contains("hidden")) {
    setChartBuilderVisible(true);
    return;
  }
  if (!chartBuilderDraft) {
    setChartBuilderVisible(false);
    return;
  }
  if (chartBuilderDraft.applying) {
    showToast("Wait for the chart rebuild to finish.");
    return;
  }
  if (chartBuilderClosePrompt) return;
  const draft = chartBuilderDraft;
  chartBuilderClosePrompt = true;
  try {
    const result = await labDialog("Unapplied Chart Rebuilder changes",
      "Close and discard the staged settings? Your accepted chart and manual edits will remain unchanged.",
      [["cancel","Keep editing"],["discard","Discard and close","btn-danger"]]);
    if (result === "discard" && chartBuilderDraft === draft && !draft.applying) {
      discardChartBuilderDraft();
      setChartBuilderVisible(false);
    }
  } finally {
    chartBuilderClosePrompt = false;
  }
}
document.getElementById("btnToggleChartControls").addEventListener("click", () => {
  void toggleChartBuilder();
});
document.getElementById("btnCloseQuickArrangement").addEventListener("click", () => {
  void toggleChartBuilder();
});

document.getElementById("btnExpandChartGroups").addEventListener("click", () => {
  document.querySelectorAll(".chart-builder-group").forEach(group => group.open = true);
});
document.getElementById("btnCollapseChartGroups").addEventListener("click", () => {
  document.querySelectorAll(".chart-builder-group").forEach(group => group.open = false);
});
// CHART BUILDER TRANSACTION: accepted state.data is never assigned during preview.
// Never infer preview permission from a checkbox restored by the browser.
let chartBuilderLiveOptIn = false;
function setChartBuilderLiveEnabled(enabled) {
  chartBuilderLiveOptIn = enabled === true;
  const checkbox = document.getElementById("chkChartBuilderLive");
  if (checkbox) checkbox.checked = chartBuilderLiveOptIn;
}
setChartBuilderLiveEnabled(false);

function getVisibleChartBuilderPreview() {
  const draft = chartBuilderDraft;
  if (!draft || draft.applying || draft.songId !== state.songId ||
      draft.previewVersion !== draft.version || !draft.preview) return null;
  if (draft.previewMode === "manual" || (draft.previewMode === "live" && chartBuilderLiveOptIn)) {
    return draft.preview;
  }
  return null;
}

function beginChartBuilderDraft(showControls = true) {
  if (!state.data || state.importId || state.rebuildInFlight || editorBusy || state.tapArmed || state.drag) {
    showToast("Wait for the current operation, or open a generated song.");
    return null;
  }
  if (!chartBuilderDraft) {
    chartBuilderDraft = {
      songId: state.songId,
      stamp: editStamp(),
      diff: document.getElementById("diffSelect").value,
      overrides: JSON.parse(JSON.stringify(state.data.overrides)),
      snapshot: cloneEditState("Apply Chart Rebuilder"),
      arrangementChanged: false,
      version: 0,
      preview: null,
      previewMode: null,
      previewVersion: -1,
      applying: false,
      timer: null,
    };
    state.previewHighwaySpeed = null;
    renderRegions(true);
  }
  // A pending draft must always expose the controls required to resolve it.
  if(showControls)setChartBuilderVisible(true);
  return chartBuilderDraft;
}

function chartBuilderScope() {
  if (chartBuilderDraft?.horiChanged || chartBuilderDraft?.routingChanged || chartBuilderDraft?.studioHandoff) return null;
  return document.getElementById("chartBuilderLiveScope").value === "current"
    ? [chartBuilderDraft?.diff || document.getElementById("diffSelect").value] : null;
}

function chartBuilderCurrent(draft, version) {
  return chartBuilderDraft === draft && draft.version === version &&
    draft.songId === state.songId && draft.stamp === editStamp();
}

function updateChartBuilderStatus(message = "") {
  const draft = chartBuilderDraft;
  if (draft && (!draft.studioHandoff || draft.studioHandoff.showControls)) setChartBuilderVisible(true);
  const laneSpeed = document.getElementById("laneHighwaySpeed");
  if (laneSpeed && state.data && !state.importId) {
    laneSpeed.disabled = Boolean(draft || state.rebuildInFlight);
  }
  const scope = document.getElementById("chartBuilderLiveScope");
  scope.disabled = Boolean(draft?.horiChanged || draft?.routingChanged || draft?.applying);
  if (draft?.horiChanged || draft?.routingChanged) scope.value = "all";
  TaikoHoriUI.disable(Boolean(draft?.applying));
  const status = document.getElementById("chartBuilderPendingStatus");
  if(message)editorDiagnostic(window.TaikoDiagnostics?.classify(message,"rebuild")||"rebuild",message);
  status.textContent = message || (draft ? "Unapplied changes — displaying accepted chart." : "No pending changes.");
  const laneState = document.getElementById("chartBuilderLaneState");
  if (laneState) {
    laneState.hidden = !draft;
    laneState.textContent = getVisibleChartBuilderPreview() ? "PREVIEW — not applied" : "Accepted chart — changes pending";
  }
  status.classList.toggle("pending", Boolean(draft));
  document.getElementById("btnDiscardChartBuilder").disabled = !draft || draft.applying;
  document.getElementById("btnPreviewChartBuilder").disabled = !draft || draft.applying;
  document.getElementById("btnRebuildWholeChart").disabled = Boolean(draft?.applying);
  document.getElementById("btnRebuildWholeChart").textContent =
    draft && !draft.arrangementChanged ? "Apply speed" : "Apply rebuild…";
}

document.addEventListener("taiko-hori-change", () => {
  const draft = beginChartBuilderDraft();
  if (!draft || draft.applying) {
    populateChartControls(draft?.overrides);
    return;
  }
  draft.overrides.hori_overrides = TaikoHoriUI.read();
  draft.horiChanged = true;
  draft.arrangementChanged = true;
  invalidateChartBuilderPreview();
  updateChartBuilderStatus("Playability targets staged — all existing difficulties will rebuild.");
});

function stageChartControl(id) {
  if(document.getElementById(id)?.dataset.studioSourceDisabled)return;
  const draft = beginChartBuilderDraft();
  if (!draft || draft.applying) {
    if (!draft) populateChartControls();
    return;
  }
  if (id === "ctrlHighwaySpeed") {
    const speed = Number(document.getElementById("ctrlHighwaySpeed").value);
    setCourseHighwayTarget(draft.overrides,draft.diff,speed);
  } else {
    // Read the existing controls into a copy, then stage only the field actually edited.
    const values = JSON.parse(JSON.stringify(draft.overrides));
    applyChartControlsToOverrides(values);
    const fields = {
      ctrlBigNote:"big_note_threshold", ctrlQuietThreshold:"quiet_guitar_rms_threshold",
      ctrlQuietBehavior:"quiet_guitar_behavior", ctrlCourseRolls:"fill_roll_density_by_course", ctrlBreathingRoom:"breathing_room_by_course",ctrlRecoveryCadence:"recovery_cadence_by_course",
      ctrlCourseTriples:"groove_triple_density_by_course", ctrlCourseDoubles:"groove_double_density_by_course",
      ctrlCourseQuads:"groove_quad_density_by_course", ctrlCourseStreams:"groove_stream_density_by_course", ctrlPhraseCadence:"groove_phrase_cadence",
      ctrlSnareUpbeat:"snare_upbeat_triple_chance", ctrlSyncopation:"groove_syncopation_variety",
      ctrlDonKatBalance:"groove_don_kat_balance", ctrlKusudamaDensity:"kusudama_density",
/* STUDIO_COLOR_CONTROLS_BEGIN */
      ctrlStreamRate:"stream_rate_limit",
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
      ctrlPatternPockets:"pattern_pockets_per_bar",
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
      ctrlSourceBalloonShare:"source_balloon_share",
      ctrlCymbalKa:"isolated_cymbal_ka_ratio",
      ctrlUnknownDrumKa:"unknown_drum_ka_ratio",
      ctrlAudioFoundKa:"audio_found_ka_ratio",
/* STUDIO_COLOR_CONTROLS_END */
      ctrlTripleComp:"groove_triple_complexity_by_course", ctrlTripleMaxBpm:"groove_triple_max_bpm",
      ctrlTripleRamp:"groove_triple_ramp", ctrlTripleMaxHits:"groove_triple_max_hits",
      ctrlTripleStyle:"groove_triple_style", ctrlSectionVariety:"section_phrase_variety",
      ctrlRhythmPulse:"rhythm_pulse_multiplier",ctrlRhythmSpeed:"rhythm_speed_mode",ctrlBurstCeiling:"burst_speed_ceiling",
      ctrlVocalMin:"vocal_min_strength", ctrlGuitarMin:"guitar_min_strength",
      ctrlCymbalSens:"cymbal_sensitivity", ctrlRideMode:"ride_cymbal_mode", ctrlHihatMode:"hihat_mode",
      ctrlEnableBigNotes:"enable_big_notes", ctrlFoldBlasts:"fold_blasts_to_rolls",
      ctrlDefaultBlendStyle:"default_blend_style", ctrlDefaultPhrasingLead:"default_phrasing_lead",
      ctrlSelectivePhraseParts:"selective_phrase_parts",
    };
    const courseFields = {ctrlCourseFollow:"follow_mode",ctrlCoursePolicy:"source_policy",ctrlHonorSectionSources:"honor_section_sources",ctrlCourseDensity:"density_scale",ctrlCourseVariation:"phrase_variation"};
    if (courseFields[id]) {
      const key = courseFields[id];
      draft.overrides.difficulty_overrides ||= {};
      draft.overrides.difficulty_overrides[draft.diff] = {
        ...draft.overrides.difficulty_overrides[draft.diff], [key]:values.difficulty_overrides[draft.diff][key]
      };
      if (id === "ctrlCourseFollow") {
        const rule = draft.overrides.difficulty_overrides[draft.diff];
        if (rule.follow_mode === "auto") {
          rule.source_policy = "automatic";
        } else if (rule.follow_mode && (!rule.source_policy || rule.source_policy === "automatic")) {
          rule.source_policy = "strict";
        }
        document.getElementById("ctrlCoursePolicy").value = rule.source_policy || "";
      }
    } else if (fields[id]) {
      draft.overrides[fields[id]] = values[fields[id]];
      if (id === "ctrlCourseRolls") draft.overrides.fill_rolls_by_course = values.fill_rolls_by_course;
    } else {
      showToast("Unknown Chart Rebuilder control. No changes applied.");
      return;
    }
    draft.arrangementChanged = true;
  }
  invalidateChartBuilderPreview();
}

function invalidateChartBuilderPreview() {
  const draft = chartBuilderDraft;
  if (!draft || draft.applying) return;
  clearTimeout(draft.timer);
  const hadPreview = Boolean(getVisibleChartBuilderPreview());
  draft.version += 1;
  draft.preview = null;
  draft.previewMode = null;
  draft.previewVersion = -1;
  state.previewHighwaySpeed = null;
  if (hadPreview) renderDiagnostics();
  updateChartBuilderStatus();
  if (chartBuilderLiveOptIn) {
    draft.timer = setTimeout(() => previewChartBuilder("live"), 180);
  }
}

function discardChartBuilderDraft() {
  const draft = chartBuilderDraft;
  if (!draft || draft.applying) return;
  clearTimeout(draft.timer);
  draft.version += 1;
  chartBuilderDraft = null;
  renderRegions(true);
  setChartBuilderLiveEnabled(false);
  state.previewHighwaySpeed = null;
  populateChartControls();
  renderDiagnostics();
  updateChartBuilderStatus("Changes discarded.");
}

// Sprint 14L: Studio confirmation
function studioRebuildSummary(draft,difficulties=null){
  const courses=(draft.snapshot.chartSnapshot?.courses||[]).map(c=>c.difficulty);
  const scope=courses.filter(c=>!difficulties||difficulties.includes(c));
  const ov=draft.snapshot.overrides||{},edits=ov.note_edits||{},balloons=ov.balloon_counts_by_course||{};
  const rows=scope.map(course=>{
    const keys=Object.keys(edits).filter(k=>k.split(":")[0]===course);
    return {course,entries:keys.length,bars:new Set(keys.map(k=>k.split(":")[1])).size,balloons:Array.isArray(balloons[course])?balloons[course].length:0};
  });
  return {rows,entries:rows.reduce((n,r)=>n+r.entries,0),sections:(draft.overrides.sections||[]).length};
}

async function requestChartBuilder(draft, difficulties, keepManualEdits, recovery) {
  if(draft.routingChanged&&draft.overrides.midi_routing&&!draft.overrides.source_arrangement){
    const route=draft.overrides.midi_routing,data=instrumentReferenceData;
    if(!data||route.sha256!==data.sha256||!data.tracks.some(t=>route.selected_ids.includes(t.id)&&(route.role_weights[t.role]??100)>0&&(route.track_weights[t.id]??100)>0))
      throw Error("Select at least one verified MIDI track with non-zero weight.");
  }
  const label=recovery?"Apply grid-locked rebuild":"Temporary grid-locked preview";
  const review=studioRebuildSummary(draft,difficulties);
  editorDiagnostic("rebuild",label+" started · "+(difficulties?.join(", ")||"all existing courses")+
    " · "+(draft.studioHandoff?.profileName?"Studio profile "+draft.studioHandoff.profileName+" (staged controls) · ":"")+
    (keepManualEdits?"keep compatible manual edits":"CLEAN (replace manual edits)")+
    " · ledger entries="+review.entries+" · section overrides="+review.sections,draft.songId);
  const response = await fetch(`/api/songs/${encodeURIComponent(draft.songId)}/rebuild-locked`, {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify({
      overrides: draft.overrides,
      chart_snapshot: draft.snapshot.chartSnapshot,
      difficulties, keep_manual_edits: keepManualEdits, recovery,
      recovery_overrides: recovery ? draft.snapshot.overrides : null,
    }),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Rebuild could not be completed.");
  window.TaikoDiagnostics?.report(result,draft.songId,label+" candidate");
  return result;
}

async function previewChartBuilder(mode = "manual") {
  const draft = chartBuilderDraft;
  if (!draft || draft.applying || (mode === "live" && !chartBuilderLiveOptIn)) return;
  clearTimeout(draft.timer);
  const version = ++draft.version;
  draft.preview = null;
  draft.previewMode = null;
  renderDiagnostics();
  if (!draft.arrangementChanged) {
    draft.preview = {};
    draft.previewMode = mode;
    draft.previewVersion = version;
    updateChartBuilderStatus("Temporary speed preview — notes unchanged.");
    return;
  }
  updateChartBuilderStatus("Generating temporary preview…");
  try {
    const result = await requestChartBuilder(draft, chartBuilderScope(), true, false);
    if (!chartBuilderCurrent(draft, version) || (mode === "live" && !chartBuilderLiveOptIn)) return;
    draft.preview = result;
    draft.previewMode = mode;
    draft.previewVersion = version;
    renderDiagnostics();
    const before = state.data.diagnostics.find(c => c.difficulty === draft.diff)?.total_notes;
    const after = result.diagnostics.find(c => c.difficulty === draft.diff)?.total_notes;
    const counts = Number.isFinite(before) && Number.isFinite(after) ? ` ${before} → ${after} notes on ${draft.diff.toUpperCase()}.` : "";
    updateChartBuilderStatus("Temporary preview — working chart untouched." + counts);
  } catch (error) {
    if (chartBuilderCurrent(draft, version)) {
      draft.preview = null;
      renderDiagnostics();
      updateChartBuilderStatus("Preview failed — " + error.message);
    }
  }
}

async function applyChartBuilder() {
  let draft = chartBuilderDraft;
  if (!draft) {
    draft = beginChartBuilderDraft();
    if (!draft) return;
    draft.arrangementChanged = true; // explicit rebuild without slider changes
  }
  if (draft.applying) return;
  if (!chartBuilderCurrent(draft, draft.version)) {
    updateChartBuilderStatus("The accepted chart changed. Discard the stale settings and try again.");
    return;
  }
  if (!draft.arrangementChanged) {
    pushUndoSnapshot(draft.snapshot);
    state.data.overrides.target_highway_speed = draft.overrides.target_highway_speed;
    state.data.overrides.target_highway_speed_by_course = {...draft.overrides.target_highway_speed_by_course};
    chartBuilderDraft = null;
    renderRegions(true);
    setChartBuilderLiveEnabled(false);
    state.previewHighwaySpeed = null;
    state.editSeq += 1;
    populateChartControls();
    updateChartBuilderStatus("Highway speed applied. Notes unchanged.");
    return;
  }
  clearTimeout(draft.timer);
  const version = ++draft.version;
  draft.preview = null;
  draft.previewMode = null;
  renderDiagnostics();
  updateChartBuilderStatus("Awaiting rebuild confirmation — displaying accepted chart.");
  const studio=draft.studioHandoff;
  const review=studioRebuildSummary(draft,chartBuilderScope());
  const result = await labDialog(studio?"Review grid-locked arrangement":"Apply chart rebuild — timing locked",
    studio?
      "Profile: "+(studio.profileName||"Custom settings")+". Uses the current staged Studio controls (including any manual slider changes). All existing difficulties will be rebuilt.":
      "Replace notes in the selected difficulties using the staged settings. Existing barlines, section boundaries, audio and offsets stay fixed. This will not export to YataiDON. Cancel discards the experiment.",
    [["cancel","Cancel and discard",""],["rebuild","Apply rebuild","btn-accent"]], card => {
      const options = document.createElement("div");
      options.className = "chart-rebuild-options";
      const addSelect = (label, values, tip, initial) => {
        const wrap = document.createElement("label");
        wrap.textContent = label;
        wrap.title = tip;
        const select = document.createElement("select");
        for (const [value,text] of values) select.add(new Option(text,value));
        select.value = initial;
        wrap.append(select); options.append(wrap);
        return select;
      };
      const scope = addSelect("Difficulties", [["current",draft.diff.toUpperCase()+" only"],["all","All existing difficulties"]],
        "Other course notes remain untouched. Shared settings may affect future rebuilds.", chartBuilderScope() ? "current" : "all");
      if (draft.horiChanged || draft.routingChanged || studio) {
        scope.value = "all";
        scope.disabled = true;
        scope.title = "All existing difficulties will be rebuilt.";
      }
      if(studio){
        scope.parentElement.hidden=true;
        const summary=document.createElement("div");
        summary.style.cssText="display:grid;gap:4px;width:100%;grid-column:1/-1;margin:2px 0 8px;font-size:13px";
        const heading=document.createElement("strong");
        heading.textContent="Existing difficulties · manual edit entries";
        summary.append(heading);
        for(const row of review.rows){
          const line=document.createElement("div");
          line.textContent=row.course.toUpperCase()+": "+row.entries+" entries across "+row.bars+" bars"+(row.balloons?" · "+row.balloons+" balloon counts":"");
          summary.append(line);
        }
        const preserved=document.createElement("p");
        preserved.className="hint";
        preserved.textContent="Timing, meter, audio, offsets and "+review.sections+" existing section overrides stay fixed. No export. No new difficulty is created.";
        summary.append(preserved);options.append(summary);
      }
      const edits = addSelect("Manual note edits", [["keep","Keep compatible manual edits"],["replace","Clean rebuild — discard manual edits"]],
        "Clean rebuild clears manual note additions, deletions and balloon counts only for the rebuilt difficulties.", "keep");
      const hint = document.createElement("p");
      hint.className = "hint";
      const updateHint=()=>{
        const count=studioRebuildSummary(draft,scope.value==="all"?null:[draft.diff]).entries;
        hint.textContent=(edits.value==="replace"?
          "CLEAN: "+count+" edit ledger entries (including deletions) and manual balloon counts will be cleared for the selected courses. ":
          "KEEP: compatible manual edits remain and may limit generated rhythms. ")+
          "Apply creates one Undo checkpoint and a recovery file containing the original settings and chart.";
        hint.style.color=edits.value==="replace"?"#e5a46d":"";
      };
      edits.addEventListener("change",updateHint);scope.addEventListener("change",updateHint);updateHint();
      options.append(hint); card.append(options);
      return () => ({difficulties: scope.value === "all" ? null : [draft.diff], keep: edits.value === "keep"});
    });
  if (!chartBuilderCurrent(draft, version)) return;
  if (!result || result === "cancel") return discardChartBuilderDraft();
  clearTimeout(draft.timer);
  draft.applying = true;
  const applyVersion = ++draft.version;
  updateChartBuilderStatus("Applying rebuild…");
  try {
    const payload = await requestChartBuilder(draft, result.difficulties, result.keep, true);
    if (!chartBuilderCurrent(draft, applyVersion)) return;
    pushUndoSnapshot(draft.snapshot);
    state.data = {...state.data, chart:payload.chart, overrides:payload.overrides, diagnostics:payload.diagnostics};
    chartBuilderDraft = null;
    renderRegions(true);
    setChartBuilderLiveEnabled(false);
    state.previewHighwaySpeed = null;
    state.editSeq += 1;
    clearSelection();
    renderDiagnostics();
    populateChartControls();
    populateInspector();
    updateChartBuilderStatus("Rebuild applied — Undo and recovery available.");
    showToast("Chart rebuilt. Existing timing and sections preserved.");
  } catch (error) {
    if (chartBuilderDraft === draft) {
      if(draft.studioHandoff)draft.studioHandoff.showControls=true;
      updateChartBuilderStatus("Apply failed — " + error.message);
    }
  } finally {
    if (chartBuilderDraft === draft) {
      draft.applying = false;
      updateChartBuilderStatus(document.getElementById("chartBuilderPendingStatus").textContent);
    }
  }
}

document.getElementById("btnOpenFullStudio").addEventListener("click",()=>{
  if(!state.data||state.importId)return showToast("Open a generated song first.");
  if(chartBuilderDraft)return showToast("Apply or discard the current arrangement settings first.");
  switchEditor(()=>{
    checkpoint();
    const link=new URL(editorField("btnBackToBuilder").href,location.href);
    link.searchParams.set("mode","locked");
    location.assign(link.href);
  });
});
document.getElementById("btnRebuildWholeChart").addEventListener("click", applyChartBuilder);
document.getElementById("btnPreviewChartBuilder").addEventListener("click", () => previewChartBuilder("manual"));
document.getElementById("btnDiscardChartBuilder").addEventListener("click", discardChartBuilderDraft);
document.getElementById("chartBuilderLiveScope").addEventListener("change", invalidateChartBuilderPreview);
document.getElementById("chkChartBuilderLive").addEventListener("change", event => {
  setChartBuilderLiveEnabled(event.target.checked);
  if (!chartBuilderDraft) return;
  if (chartBuilderLiveOptIn) previewChartBuilder("live");
  else {
    invalidateChartBuilderPreview();
    renderDiagnostics();
  }
});

// Do not allow editing, switching, saving, or exporting from a candidate preview.
// Transport and zoom remain usable; the canvas is read-only until Apply/Discard.
function chartBuilderActionAllowed(target) {
  if (target?.closest?.("#metronomeMode,#metronomeVol,#btnShowMixerPanel,[data-side-open='mixer'],#btnCloseSidePanel,#btnPinSidePanel,#editorSideResize")) return true;
  if (!target?.closest) return false;
  if (target.closest(".lab-overlay,.unified-diagnostics-bottom,.side-diagnostics-live,[data-side-open=diagnostics]")) return true;
  if (target.closest('#btnToggleChartControls,#menuToggleSliders,[data-menu="menuView"]')) return true;
  if (target.closest("#chartControlsCard")) return !chartBuilderDraft?.applying;
  if (target.closest("#laneHighwaySpeed")) return false;
  return Boolean(target.closest("#btnPlay,#btnLoopSec,#laneScroll,#laneZoom,#waveform,#waveZoom,#btnWaveFit,#musicVol,#hitVol,#referenceVol,#chkHitsounds,#chkReferenceClicks,#hitClickOffsetMs,#speedSelect,#btnPlaybackSlower,#btnPlaybackFaster,#btnPlaybackPercent,#btnPlaybackReset"));
}
for (const type of ["pointerdown","click","change","contextmenu"]) {
  document.addEventListener(type, event => {
    if (!chartBuilderDraft || chartBuilderActionAllowed(event.target)) return;
    if (!event.target?.closest?.("button,input,select,textarea,a,label,#taikoCanvas,#waveform,.section-item,[role=button]")) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.target.id === "diffSelect") event.target.value = chartBuilderDraft.diff;
    if (event.target.id === "songSelect") event.target.value = editorSelection;
    setChartBuilderVisible(true);
    showToast("Apply or discard Chart Rebuilder changes first.");
  }, true);
}
window.addEventListener("keydown", event => {
  if (!chartBuilderDraft || event.target?.closest?.(".lab-overlay")) return;
  if (event.code === "Escape") {
    event.preventDefault(); event.stopImmediatePropagation();
    discardChartBuilderDraft(); return;
  }
  if (chartBuilderActionAllowed(event.target)) {
    // Allow native control keyboard behavior, not global note-editing shortcuts.
    event.stopImmediatePropagation();
    return;
  }
  if (event.code === "Space" ||
      (!event.ctrlKey && !event.altKey && ["ArrowLeft","ArrowRight","Home","End"].includes(event.code))) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  showToast("Apply or discard Chart Rebuilder changes first.");
}, true);

const bindSliderPair = (inputId, labelId, fmt, defaultVal, resetBtnId) => {
  const inp = document.getElementById(inputId);
  const lbl = document.getElementById(labelId);
  inp.addEventListener("input", () => {
    lbl.textContent = fmt(parseFloat(inp.value));
    if (inputId === "ctrlHighwaySpeed") {
      const lane = document.getElementById("laneHighwaySpeed");
      const laneLabel = document.getElementById("lblLaneSpeed");
      if (lane) lane.value = inp.value;
      if (laneLabel) laneLabel.textContent = lbl.textContent;
    }
    stageChartControl(inputId);
  });
  inp.addEventListener("change", () => stageChartControl(inputId));
  inp.addEventListener("pointercancel", () => {
    populateChartControls(chartBuilderDraft?.overrides);
    state.previewHighwaySpeed = null;
  });
  if (resetBtnId) {
    document.getElementById(resetBtnId).addEventListener("click", () => {
      const val = typeof defaultVal === "function" ? defaultVal() : defaultVal;
      inp.value = String(TaikoControlUI.display(inputId, val));
      inp.dispatchEvent(new Event("input", {bubbles:true}));
    });
  }
};

bindSliderPair("ctrlHighwaySpeed", "lblCtrlSpeed", (v) => v.toFixed(0), 101.343, "btnResetCtrlSpeed");

function laneSpeedEditable() {
  return Boolean(state.data && !state.importId && !chartBuilderDraft &&
    !state.rebuildInFlight && !editorBusy && !state.tapArmed && !state.drag);
}

function syncLaneSpeedControls(speed) {
  const value = String(Math.round(speed));
  for (const id of ["laneHighwaySpeed", "ctrlHighwaySpeed"]) {
    const field = document.getElementById(id);
    if (field) field.value = value;
  }
  for (const id of ["lblLaneSpeed", "lblCtrlSpeed"]) {
    const field = document.getElementById(id);
    if (field) field.textContent = value;
  }
}

function cancelLaneSpeedAdjustment() {
  state.previewHighwaySpeed = null;
  if (!state.data || state.importId) return;
  const speed = Number(courseHighwayTarget(chartBuilderDraft?.overrides || state.data.overrides));
  syncLaneSpeedControls(speed);
}

function readLaneSpeed(input) {
  if (input.value === "") return null;
  const speed = Number(input.value);
  const lo = Number(input.min || 70), hi = Number(input.max || 280);
  return Number.isFinite(speed) && speed >= lo && speed <= hi ? speed : null;
}

function previewLaneSpeed(input) {
  const speed = readLaneSpeed(input);
  if (!laneSpeedEditable() || speed === null) return cancelLaneSpeedAdjustment();
  // Visual-only until release. Do not copy the chart or open a builder draft on input.
  state.previewHighwaySpeed = speed;
  syncLaneSpeedControls(speed);
}

function commitLaneSpeed(input) {
  const speed = readLaneSpeed(input);
  state.previewHighwaySpeed = null;
  if (!laneSpeedEditable() || speed === null) return cancelLaneSpeedAdjustment();
  const prior = Number(courseHighwayTarget(state.data.overrides));
  if (speed !== Math.round(prior)) {
    saveUndoPoint("Highway speed");
    // #SCROLL target only. No arrangement endpoint, measure or note mutation.
    setCourseHighwayTarget(state.data.overrides,document.getElementById("diffSelect").value,speed);
    state.editSeq += 1;
    state.pendingRebuild = null;
  }
  syncLaneSpeedControls(speed);
}

const laneSpeedInpEl = document.getElementById("laneHighwaySpeed");
const laneSpeedLblEl = document.getElementById("lblLaneSpeed");
if (laneSpeedInpEl && laneSpeedLblEl) {
  laneSpeedInpEl.addEventListener("input", e => previewLaneSpeed(e.target));
  laneSpeedInpEl.addEventListener("change", e => commitLaneSpeed(e.target));
  laneSpeedInpEl.addEventListener("pointercancel", cancelLaneSpeedAdjustment);
  laneSpeedInpEl.addEventListener("blur", () => {
    if (state.previewHighwaySpeed !== null) cancelLaneSpeedAdjustment();
  });
}
TaikoControlUI.bindBig("ctrlEnableBigNotes","ctrlBigNote","btnResetCtrlBig");
TaikoControlUI.bindBig("secBigNotes","secBigNoteThresh");
bindSliderPair("ctrlBigNote", "lblCtrlBig", (v) => TaikoControlUI.format("ctrlBigNote", v), 0.88, "btnResetCtrlBig");
bindSliderPair("ctrlQuietThreshold", "lblCtrlQuiet", (v) => v.toFixed(2), 0.25, "btnResetCtrlQuiet");
bindSliderPair("ctrlCourseDensity", "lblCtrlDensity", (v) => `${Math.round(v)}%`, 100, "btnResetCtrlDensity");
bindSliderPair("ctrlCourseVariation", "lblCtrlVariation", (v) => `${Math.round(v)}%`, 0, "btnResetCtrlVariation");
bindSliderPair("ctrlBreathingRoom","lblCtrlBreath",v=>Math.round(v)+"%",0,"btnResetCtrlBreath");
bindSliderPair(
  "ctrlCourseRolls",
  "lblCtrlRolls",
  (v) => `${Math.round(v)}%`,
  () => DEFAULT_ROLL_DENSITY[document.getElementById("diffSelect").value] ?? 0,
  "btnResetCtrlRolls"
);
bindSliderPair(
  "ctrlCourseTriples",
  "lblCtrlTriples",
  (v) => `${Math.round(v)}%`,
  () => DEFAULT_GROOVE_TRIPLE_DENSITY[document.getElementById("diffSelect").value] ?? 0,
  "btnResetCtrlTriples"
);
bindSliderPair(
  "ctrlCourseDoubles",
  "lblCtrlDoubles",
  (v) => `${Math.round(v)}%`,
  () => DEFAULT_GROOVE_DOUBLE_DENSITY[document.getElementById("diffSelect").value] ?? 0,
  "btnResetCtrlDoubles"
);
bindSliderPair(
  "ctrlCourseQuads",
  "lblCtrlQuads",
  (v) => `${Math.round(v)}%`,
  () => DEFAULT_GROOVE_QUAD_DENSITY[document.getElementById("diffSelect").value] ?? 0,
  "btnResetCtrlQuads"
);
bindSliderPair("ctrlCourseStreams", "lblCtrlStreams", (v) => `${Math.round(v)}%`, 0, "btnResetCtrlStreams");
bindSliderPair("ctrlSnareUpbeat", "lblCtrlSnareUpbeat", (v) => `${Math.round(v)}%`, 15, "btnResetCtrlSnareUpbeat");
bindSliderPair("ctrlSyncopation", "lblCtrlSyncopation", (v) => `${Math.round(v)}%`, 25, "btnResetCtrlSyncopation");
bindSliderPair("ctrlDonKatBalance", "lblCtrlDonKatBalance", (v) => `${Math.round(v)}%`, 35, "btnResetCtrlDonKatBalance");
/* STUDIO_COLOR_CONTROLS_BEGIN */
document.getElementById("ctrlStreamRate")?.addEventListener("change",()=>stageChartControl("ctrlStreamRate"));
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
document.getElementById("ctrlPatternPockets")?.addEventListener("change",()=>stageChartControl("ctrlPatternPockets"));
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
bindSliderPair("ctrlSourceBalloonShare","lblCtrlSourceBalloonShare",v=>v+"%",0,"btnResetCtrlSourceBalloonShare");
bindSliderPair("ctrlCymbalKa","lblCtrlCymbalKa",v=>v<0?"Auto":v+"%",100,"btnResetCtrlCymbalKa");
bindSliderPair("ctrlUnknownDrumKa","lblCtrlUnknownDrumKa",v=>v<0?"Auto":v+"%",50,"btnResetCtrlUnknownDrumKa");
bindSliderPair("ctrlAudioFoundKa","lblCtrlAudioFoundKa",v=>v<0?"Auto":v+"%",-5,"btnResetCtrlAudioFoundKa");
/* STUDIO_COLOR_CONTROLS_END */
bindSliderPair(
  "ctrlKusudamaDensity",
  "lblCtrlKusudama",
  (v) => `${Math.round(v)}%`,
  0,
  "btnResetCtrlKusudama"
);
bindSliderPair(
  "ctrlTripleComp",
  "lblCtrlTripleComp",
  (v) => `${Math.round(v)}%`,
  () => DEFAULT_TRIPLE_COMPLEXITY[document.getElementById("diffSelect").value] ?? 35,
  "btnResetCtrlTripleComp"
);
bindSliderPair("ctrlTripleMaxBpm", "lblCtrlTripleBpm", (v) => String(Math.round(v)), 235, "btnResetCtrlTripleBpm");
bindSliderPair("ctrlBurstCeiling","lblCtrlBurstCeiling",v=>Number(v)>=120?String(v):"Legacy",220,"btnResetCtrlBurstCeiling");
bindSliderPair("ctrlTripleRamp", "lblCtrlTripleRamp", (v) => `${Math.round(v)}%`, 50, "btnResetCtrlTripleRamp");
bindSliderPair("ctrlTripleMaxHits", "lblCtrlTripleMaxHits", (v) => String(Math.round(v)), 6, "btnResetCtrlTripleMaxHits");
bindSliderPair("ctrlSectionVariety", "lblCtrlSecVariety", (v) => `${Math.round(v)}%`, 35, "btnResetCtrlSecVariety");
bindSliderPair("ctrlVocalMin", "lblCtrlVocalMin", (v) => TaikoControlUI.format("ctrlVocalMin", v), 0.36, "btnResetCtrlVocalMin");
bindSliderPair("ctrlGuitarMin", "lblCtrlGuitarMin", (v) => TaikoControlUI.format("ctrlGuitarMin", v), 0.58, "btnResetCtrlGuitarMin");
bindSliderPair("ctrlCymbalSens", "lblCtrlCymbalSens", (v) => `${Math.round(v)}%`, 100, "btnResetCtrlCymbalSens");
["ctrlRhythmPulse","ctrlRhythmSpeed","ctrlTripleStyle", "ctrlPhraseCadence", "ctrlRecoveryCadence", "ctrlRideMode", "ctrlHihatMode", "ctrlEnableBigNotes", "ctrlFoldBlasts", "ctrlDefaultBlendStyle", "ctrlDefaultPhrasingLead", "ctrlSelectivePhraseParts"].forEach((id) => {
  document.getElementById(id).addEventListener("change", () => {
    stageChartControl(id);
  });
});

let cachedSliderProfiles = {};
let cachedBuiltinProfiles = {};
let cachedProfileInfo = {};
function selectedProfile(key) {
  const profile=TaikoProfiles.resolve(key, cachedBuiltinProfiles, cachedSliderProfiles);
  return profile ? {...profile, enable_big_notes:profile.enable_big_notes??false} : profile;
}
function renderProfileDetails(selectId, hostId) {
  const key = document.getElementById(selectId).value;
  const diff = document.getElementById("diffSelect").value;
  TaikoProfiles.detail(document.getElementById(hostId), key, cachedProfileInfo, selectedProfile(key), diff);
}
async function refreshSliderProfiles() {
  const res = await fetch("/api/slider-profiles");
  if (!res.ok) return;
  const data = await res.json();
  cachedSliderProfiles = data.profiles || {};
  cachedBuiltinProfiles = data.builtin_profiles || {};
  cachedProfileInfo = data.builtin_profile_info || {};
  for (const [id, host] of [["sliderProfileSelect","rebuilderProfileDetails"],["secProfileSelect","secProfileDetails"]]) {
    TaikoProfiles.populate(document.getElementById(id), cachedBuiltinProfiles, cachedSliderProfiles,
      cachedProfileInfo,"-- Choose Profile --",true);
    if(id==="secProfileSelect"&&document.getElementById(id).dataset.loadedProfile){const meta=sectionProfileMetadata();sectionProfileDisplay(meta.profile_key,meta.profile_modified);}
    renderProfileDetails(id, host);
  }
}
document.getElementById("secProfileSelect").addEventListener("change", () =>
  renderProfileDetails("secProfileSelect","secProfileDetails"));
document.getElementById("diffSelect").addEventListener("change", () => {
  renderProfileDetails("sliderProfileSelect","rebuilderProfileDetails");
  renderProfileDetails("secProfileSelect","secProfileDetails");
  paintQuickMidiRouting(chartBuilderDraft?.overrides||state.data?.overrides);
});
document.getElementById("sliderProfileSelect").addEventListener("change", (e) => {
  const key = e.target.value;
  renderProfileDetails("sliderProfileSelect","rebuilderProfileDetails");
  const name = TaikoProfiles.title(key);
  const profile = selectedProfile(key);
  if (!key || !profile || !state.data) return;
  let routing,arrangement;
  const current=chartBuilderDraft?.overrides||state.data?.overrides;
  const ctx=quickSourceContext(current);
  const studio=TaikoProfiles.studioRecipe(key,cachedProfileInfo,profile);
  try{
    if(ctx.options.unsupported)throw Error(ctx.options.unsupported);
    const opts=studio?{...TaikoStudioSource.defaults(),...studio,engine:"unified",
      roleOverrides:ctx.options.roleOverrides,roleOverrideSha:ctx.options.roleOverrideSha}:TaikoStudioSource.defaults();
    const inventory=TaikoStudioSource.effectiveInventory(instrumentReferenceData,opts,{strict:true});
    routing=TaikoProfiles.midiRouting(key,cachedProfileInfo,inventory,profile,true);
    if(!studio&&current.source_arrangement&&routing===undefined)routing=null;
    arrangement=TaikoStudioSource.quickCompile(routing,inventory,opts,current);
  }catch(error){showToast(error.message);return;}
  const draft = beginChartBuilderDraft();
  if (!draft || draft.applying) return;
  // Choosing a profile is a staging operation, even if Live preview was on.
  // Cancel queued/in-flight previews and restore the accepted lane immediately.
  setChartBuilderLiveEnabled(false);
  const starter = TaikoProfiles.isBuiltin(key) && Boolean(cachedProfileInfo[name]);
  const profileFields = [
    "target_highway_speed", "target_highway_speed_by_course", "big_note_threshold", "quiet_guitar_rms_threshold",
    "quiet_guitar_behavior", "fill_rolls_by_course", "fill_roll_density_by_course", "breathing_room_by_course", "recovery_cadence_by_course",
    "fill_rolls_per_course", "groove_triple_density_by_course", "groove_double_density_by_course",
    "groove_triples_by_course", "groove_triple_complexity_by_course", "groove_triple_complexity",
    "groove_triple_ramp", "groove_triple_max_bpm", "groove_triple_max_hits",
    "rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling",
    "section_phrase_variety", "enable_big_notes", "fold_blasts_to_rolls",
    "ride_cymbal_mode", "hihat_mode", "tom_mode", "tom_ka_bias", "tom_alternate", "cymbal_sensitivity", "vocal_min_strength",
    "guitar_min_strength", "default_blend_style", "default_phrasing_lead",
    "selective_phrase_parts", "groove_triple_style", "groove_phrase_cadence",
    "groove_quad_density_by_course", "groove_stream_density_by_course", "snare_upbeat_triple_chance", "groove_syncopation_variety",
    "groove_don_kat_balance", "kusudama_density", "difficulty_overrides", "hori_overrides",
/* STUDIO_COLOR_CONTROLS_BEGIN */
    "stream_rate_limit",
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
    "pattern_pockets_per_bar",
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
    "isolated_cymbal_ka_ratio","unknown_drum_ka_ratio","audio_found_ka_ratio","source_balloon_share",
/* STUDIO_COLOR_CONTROLS_END */
  ];
  Object.assign(draft.overrides,TaikoTomUI.defaults);
  draft.overrides.breathing_room_by_course = {};
  draft.overrides.recovery_cadence_by_course = {};
  draft.overrides.hihat_mode = "legacy";
/* STUDIO_COLOR_CONTROLS_BEGIN */
  draft.overrides.stream_rate_limit=null;
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
  draft.overrides.pattern_pockets_per_bar=null;
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
  draft.overrides.source_balloon_share=0;draft.overrides.isolated_cymbal_ka_ratio=null;draft.overrides.unknown_drum_ka_ratio=null;draft.overrides.audio_found_ka_ratio=null;
/* STUDIO_COLOR_CONTROLS_END */
  draft.overrides.groove_stream_density_by_course = {}; // Older profiles explicitly reset the new preference.
  for(const k of ["rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling"])draft.overrides[k]=null;
  if (starter) {
    // Clear obsolete competing count caps; the named profiles use percentages.
    draft.overrides.fill_rolls_by_course = {};
    draft.overrides.fill_rolls_per_course = null;
    draft.overrides.groove_triples_by_course = {};
    draft.overrides.groove_triple_complexity = null;
  }
  for (const key of profileFields) {
    if (Object.prototype.hasOwnProperty.call(profile, key)) {
      draft.overrides[key] = key === "difficulty_overrides"
        ? TaikoProfiles.mergeCourseRules(draft.overrides[key], profile[key], starter)
        : JSON.parse(JSON.stringify(profile[key]));
    }
  }
  if(!Object.keys(profile.target_highway_speed_by_course||{}).length&&profile.target_highway_speed!=null){
    const master=Number(profile.target_highway_speed);
    const factors=TaikoProfiles.isBuiltin(key)?{easy:.70,normal:.82,hard:.93,oni:1,ura:1}:{easy:1,normal:1,hard:1,oni:1,ura:1};
    draft.overrides.target_highway_speed_by_course=Object.fromEntries(Object.entries(factors).map(([d,f])=>[d,Math.round(Math.max(70,Math.min(280,master*f)))]));
  }
  if(routing!==undefined||studio){draft.overrides.source_arrangement=arrangement;draft.overrides.midi_routing=routing;draft.routingChanged=true;}
  if (Object.hasOwn(profile, "hori_overrides")) draft.horiChanged = true;
  draft.arrangementChanged = true;
  populateChartControls(draft.overrides);
  invalidateChartBuilderPreview();
  renderDiagnostics();
  updateChartBuilderStatus(`Profile "${name}" staged — displaying accepted chart. Click Apply rebuild when ready.`);
  showToast(`Profile '${name}' staged — not applied.`);
});

document.getElementById("btnSaveSliderProfile").addEventListener("click", async () => {
  if (!state.data) return;
  const name = await labProfileName();
  if (!name || !name.trim()) return;
  if (cachedSliderProfiles[name.trim().slice(0,60)] && !await labConfirm("Replace profile?",name.trim().slice(0,60),"Replace")) return;
  const payload = JSON.parse(JSON.stringify(chartBuilderDraft?.overrides || state.data.overrides));
  delete payload.sections;
  delete payload.note_edits;
  delete payload.custom_downbeats;
  delete payload.barline_times;
  try{
    const ctx=quickSourceContext(payload);
    if(ctx.options.unsupported)throw Error(ctx.options.unsupported);
    const {recipe,broadened}=TaikoProfiles.recipeForRoute(ctx.route,ctx.inventory);
    payload.studio_source_recipe=ctx.options.engine==="unified"?{fidelity:ctx.options.fidelity,lead:ctx.options.lead,primary:ctx.options.primary,vocalSustainPriority:!!ctx.options.vocalSustainPriority,audioFillRolls:!!ctx.options.audioFillRolls,courseFocus:ctx.options.courseFocus||{}}:null;
    delete payload.source_arrangement;
    if(broadened&&!await labConfirm("Save portable routing?","Family weights and routing controls will be saved. Individual track selections and track weights remain specific to this song; loading the profile will select all matching tracks.","Save family profile"))return;
    delete payload.midi_routing;
    payload.midi_routing_recipe=recipe;
    const res = await fetch(`/api/slider-profiles/${encodeURIComponent(name.trim())}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data=await res.json();
    if(!res.ok)throw Error(data.detail||"Profile save failed.");
    await refreshSliderProfiles();
    document.getElementById("sliderProfileSelect").value = data.name;
    renderProfileDetails("sliderProfileSelect","rebuilderProfileDetails");
    showToast(`Saved profile '${data.name}' (portable family routing)`);
  }catch(error){showToast(error.message);}
});

document.getElementById("btnDeleteSliderProfile").addEventListener("click", async () => {
  const name = document.getElementById("sliderProfileSelect").value;
  if (!name) return;
  if (TaikoProfiles.isBuiltin(name)) return showToast("Built-in profiles cannot be deleted. Save a named copy instead.");
  if (!await labConfirm("Delete slider profile?",name,"Delete profile")) return;
  const response = await fetch(`/api/slider-profiles/${encodeURIComponent(name)}`, { method: "DELETE" });
  if (!response.ok) return labNotice("Could not delete the profile.");
  await refreshSliderProfiles();
  showToast(`Deleted profile '${name}'`);
});

["ctrlQuietBehavior", "ctrlCourseFollow", "ctrlCoursePolicy", "ctrlHonorSectionSources"].forEach((id) => {
  document.getElementById(id).addEventListener("change", () => {
    stageChartControl(id);
  });
});

document.getElementById("balloonCount").addEventListener("change", (e) => {
  const singleRollKey = getSingleSelectedRollKey();
  if (!state.data || !singleRollKey) return;
  const course = getActiveCourse();
  if (!course) return;
  const idx = orderedBalloonKeys(course).indexOf(singleRollKey);
  if (idx < 0) return;
  const parsed = Math.max(1, Math.min(1000, Math.round(Number(e.target.value || "10"))));
  e.target.value = String(parsed);
  const difficulty = document.getElementById("diffSelect").value;
  saveUndoPoint();
  if (!state.data.overrides.balloon_counts_by_course) {
    state.data.overrides.balloon_counts_by_course = {};
  }
  const counts = getEffectiveBalloonCounts(course, difficulty);
  while (counts.length <= idx) counts.push(10);
  counts[idx] = parsed;
  state.data.overrides.balloon_counts_by_course[difficulty] = counts;
  course.balloon_counts = [...counts];
  finishLocalNoteEdit();
});

document.getElementById("songSelect").addEventListener("change", async (e) => {
  const val = e.target.value;
  if (!val) return;
  await switchEditor(async () => {
    if (val.startsWith("project:")) {
      await loadSavedProject(val.slice("project:".length));
    } else if (val.startsWith("workspace-tja:")) {
      const [, encodedSongId, encodedFilename] = val.split(":");
      const songId = decodeURIComponent(encodedSongId);
      const filename = decodeURIComponent(encodedFilename);
      const response = await fetch(
        `/api/workspace-tja/${encodeURIComponent(songId)}?filename=${encodeURIComponent(filename)}`,
        { method: "POST" },
      );
      if (!response.ok) {
        const error = await response.json();
        showToast(error.detail || "Could not open workspace TJA.");
        return;
      }
      const info = await response.json();
      await loadImportedTja(info.import_id);
    } else {
      await loadSong(val);
    }
  });
});
document.getElementById("stemSelect").addEventListener("change", (e) => {
  if (!wavesurfer || !state.songId) return;
  const t = getCurrentTimeSec();
  initWaveSurfer(getEditorAudioUrl(e.target.value));
  wavesurfer.once("ready", () => seekToSec(t));
});
document.getElementById("presetSelect").addEventListener("change", () => {
  state.editSeq += 1;
  rebuildChart(false);
});
document.getElementById("diffSelect").addEventListener("change", () => {
  clearSelection();
  renderSectionList();
  renderDiagnostics();
  populateChartControls();
  populateInspector();
  scheduleEditorSliderSessionSave();
});
document.addEventListener("input", (event) => {
  if (event.target instanceof HTMLInputElement && event.target.type === "range") {
    scheduleEditorSliderSessionSave();
  }
});
document.addEventListener("change", (event) => {
  if (event.target instanceof HTMLInputElement && event.target.type === "range") {
    scheduleEditorSliderSessionSave(true);
  }
});
window.addEventListener("pagehide", () => scheduleEditorSliderSessionSave(true));
document.getElementById("speedSelect").addEventListener("change", (e) => {
  resetChartMetronome();
  if (wavesurfer) wavesurfer.setPlaybackRate(parseFloat(e.target.value));
});
/* STUDIO_TRANSPORT_BEGIN */
{
  const speed=document.getElementById("speedSelect"),slower=document.getElementById("btnPlaybackSlower"),faster=document.getElementById("btnPlaybackFaster");
  const current=document.getElementById("btnPlaybackPercent");
  const sync=()=>{current.textContent=Math.round(Number(speed.value)*100)+"%";slower.disabled=speed.selectedIndex<=0;faster.disabled=speed.selectedIndex>=speed.options.length-1;};
  const change=index=>{speed.selectedIndex=Math.max(0,Math.min(speed.options.length-1,index));speed.dispatchEvent(new Event("change",{bubbles:true}));};
  speed.addEventListener("change",sync);slower.addEventListener("click",()=>change(speed.selectedIndex-1));faster.addEventListener("click",()=>change(speed.selectedIndex+1));
  for(const id of ["btnPlaybackPercent","btnPlaybackReset"])document.getElementById(id).addEventListener("click",()=>change(Array.from(speed.options).findIndex(o=>o.value==="1")));
  sync();
}
/* STUDIO_TRANSPORT_END */

// Remember the tracking mixer independently of songs and drafts.
function rememberMixerLevel(id, value) {
  try { localStorage.setItem(`taikolab-mixer-${id}`, String(value)); } catch (_) {}
}
function restoreMixerLevels() {
  for (const [id, label] of [["musicVol", "lblMusicVol"], ["hitVol", "lblHitVol"], ["referenceVol", "lblReferenceVol"], ["metronomeVol", "lblMetronomeVol"]]) {
    try {
      const el = document.getElementById(id);
      const stored = localStorage.getItem(`taikolab-mixer-${id}`);
      if (stored !== null && Number.isFinite(Number(stored))) {
        el.value = String(Math.max(Number(el.min), Math.min(Number(el.max), Number(stored))));
      }
      document.getElementById(label).textContent = `${Math.round(Number(el.value) * 100)}%`;
    } catch (_) {}
  }
}
// Volume sliders
restoreMixerLevels();
document.getElementById("musicVol").addEventListener("input", (e) => {
  const v = parseFloat(e.target.value);
  rememberMixerLevel("musicVol", v);
  document.getElementById("lblMusicVol").textContent = `${Math.round(v * 100)}%`;
  if (wavesurfer) wavesurfer.setVolume(v);
});
document.getElementById("hitVol").addEventListener("input", (e) => {
  const v = parseFloat(e.target.value);
  rememberMixerLevel("hitVol", v);
  document.getElementById("lblHitVol").textContent = `${Math.round(v * 100)}%`;
  if (hitMasterGain && audioCtx) {
    hitMasterGain.gain.setValueAtTime(v, audioCtx.currentTime);
  }
});
document.getElementById("referenceVol").addEventListener("input", (e) => {
  const value = parseFloat(e.target.value);
  rememberMixerLevel("referenceVol", value);
  document.getElementById("lblReferenceVol").textContent = `${Math.round(value * 100)}%`;
  if (referenceMasterGain && audioCtx) {
    referenceMasterGain.gain.setValueAtTime(value, audioCtx.currentTime);
  }
});

document.getElementById("metronomeMode").addEventListener("change", e => {
  resetChartMetronome();
  if (e.target.value !== "off") ensureAudioCtx();
});
document.getElementById("metronomeVol").addEventListener("input", e => {
  const v = Number(e.target.value);
  rememberMixerLevel("metronomeVol", v);
  document.getElementById("lblMetronomeVol").textContent = `${Math.round(v * 100)}%`;
  if (metronomeMasterGain && audioCtx) metronomeMasterGain.gain.setValueAtTime(v, audioCtx.currentTime);
});
window.addEventListener("pagehide", resetChartMetronome);
document.getElementById("btnPlay").addEventListener("click", (e) => {
  ensureAudioCtx();
  if (wavesurfer) wavesurfer.playPause();
  e.currentTarget.blur();
});
document.getElementById("btnLoopSec").addEventListener("click", (e) => {
  resetChartMetronome();
  state.loopSection = !state.loopSection;
  e.target.classList.toggle("btn-accent", state.loopSection);
});

// Capture Space strictly for Play/Pause on both keydown and keyup
window.addEventListener("keydown", (e) => {
  if(document.getElementById("recoveryDialog")?.open || document.getElementById("shortcutPanel")?.open || document.querySelector(".lane-popup-trigger[aria-expanded='true']") || e.target?.closest?.(".lane-action-popup,.lane-popup-trigger,#sectionInspectorTabs,.editor-side-panel,.editor-tool-rail,.unified-diagnostics-bottom"))return;
  if (e.target?.closest?.(".lab-overlay")) return;
  if (!document.getElementById("sectionMatrixModal").classList.contains("hidden")) {
    // The modal owns keyboard focus. Never route keys to note editing or playback.
    if (e.code === "Escape" && document.getElementById("saveAsModal").classList.contains("hidden") &&
        !document.querySelector(".lab-overlay")) {
      e.preventDefault();
      e.stopImmediatePropagation();
      void closeSectionMatrix();
    }
    return;
  }




  if(editorShortcutBlocked(e))return;
  const isTyping = isTextInputElement(e.target);
  const commandKey = e.ctrlKey || e.metaKey;
  if(e.code==="Tab"&&!commandKey&&!e.altKey&&e.target?.id==="taikoCanvas"&&state.data){
    e.preventDefault();
    if(!e.repeat&&selectionOperationReady())setEditorTool(e.shiftKey?(state.activeTool==="3"?"4":"3"):(state.activeTool==="1"?"2":"1"),false);
    return;
  }

  if (commandKey && e.code === "KeyA" && !isTyping && state.data) {
    e.preventDefault();
    setEditorTool("select");
    selectAllChartItems();
    return;
  }
  if (commandKey && e.code === "KeyZ" && !isTyping) {
    e.preventDefault();
    if (e.shiftKey) redoEdit();
    else undoEdit();
    return;
  }
  if (commandKey && e.code === "KeyY" && !isTyping) {
    e.preventDefault();
    redoEdit();
    return;
  }
  if (commandKey && e.code === "KeyS" && !isTyping) {
    e.preventDefault();
    editorField("btnExport").click();
    return;
  }
  if (commandKey && e.code === "KeyC" && !isTyping && hasSelection()) {
    e.preventDefault();
    copySelection();
    return;
  }
  if (commandKey && e.code === "KeyV" && !isTyping && state.clipboard) {
    e.preventDefault();
    pasteSelection();
    return;
  }
  if (isTyping || commandKey) return;

  if (e.altKey && e.code === "ArrowLeft") {
    e.preventDefault();
    nudgeSelection(-1);
    return;
  }
  if (e.altKey && e.code === "ArrowRight") {
    e.preventDefault();
    nudgeSelection(1);
    return;
  }
  if (e.altKey) return;

  if (!e.shiftKey && (e.code === "Digit1" || e.code === "Digit2")) {
    if(e.target?.closest?.("input,textarea,select,[contenteditable=true],.modal-backdrop,.lab-overlay"))return;
    e.preventDefault();
    cycleEditorTool(e.code === "Digit1" ? -1 : 1);
    return;
  }
  if (e.code === "BracketLeft") {
    e.preventDefault();
    nudgeSelection(-1);
  } else if (e.code === "BracketRight") {
    e.preventDefault();
    nudgeSelection(1);
  } else if (e.code === "KeyF") {
    e.preventDefault();
    flipSelectionColors();
  } else if (e.code === "Delete" || e.code === "Backspace") {
    e.preventDefault();
    deleteSelection();
  } else if (e.code === "ArrowLeft" || e.code === "ArrowRight") {
    e.preventDefault();
    const delta = e.code === "ArrowLeft" ? -1 : 1;
    seekToSec(getCurrentTimeSec() + delta * (e.shiftKey ? 1 : 0.1));
  } else if (e.code === "Home" || e.code === "End") {
    e.preventDefault();
    seekToSec(e.code === "Home" ? 0 : getChartDuration());
  } else if (e.code === "Equal" || e.code === "NumpadAdd") {
    adjustLaneZoom(1);
  } else if (e.code === "Minus" || e.code === "NumpadSubtract") {
    adjustLaneZoom(-1);
  } else if (e.code === "Escape") {
    state.drag = null;
    state.gridPreviewTimes = null;
    state.gridStatusText = "";
    state.gridAnchorIdx = null;
    clearSelection();
    updateGridUI();
    if(e.target?.id==="taikoCanvas")e.target.blur();
  } else if (e.code === "KeyS") {
    const snap = document.getElementById("snapToggle");
    snap.checked = !snap.checked;
    snap.dispatchEvent(new Event("change"));
  } else if (e.code === "KeyA") {
    setEditorTool("select");
  } else if (e.code === "KeyG") {
    setEditorTool("grid");
  } else if (e.code === "KeyD") {
    setEditorTool(e.shiftKey ? "3" : "1");
  } else if (e.code === "KeyK") {
    setEditorTool(e.shiftKey ? "4" : "2");
  } else if (e.code === "KeyR") {
    setEditorTool(e.shiftKey ? "6" : "5");
  } else if (e.code === "KeyB") {
    setEditorTool(e.shiftKey ? "9" : "7");
  } else if (e.code === "KeyE") {
    setEditorTool("erase");
  } else if (e.code === "KeyI" && !state.importId) {
    markSectionBoundary("in");
  } else if (e.code === "KeyO" && !state.importId) {
    markSectionBoundary("out");
  }
}, { capture: true });



document.getElementById("btnUndo").addEventListener("click", undoEdit);
document.getElementById("btnRedo").addEventListener("click", redoEdit);
const shortcutDialog=document.getElementById("shortcutPanel");
const shortcutSearch=document.getElementById("shortcutSearch");
function filterShortcuts(){
  const query=shortcutSearch.value.trim().toLowerCase();
  let count=0;
  for(const category of shortcutDialog.querySelectorAll(".shortcut-category")){
    let shown=0;
    for(const row of category.querySelectorAll(".shortcut-row")){
      row.hidden=!row.textContent.toLowerCase().includes(query);
      if(!row.hidden)shown++;
    }
    category.hidden=!shown;count+=shown;
  }
  document.getElementById("shortcutNoResults").hidden=count>0;
}
document.getElementById("btnHelp").addEventListener("click", () => {
  if(shortcutDialog.open)return;
  shortcutSearch.value="";filterShortcuts();
  shortcutDialog.showModal();
  shortcutSearch.focus();
});
document.getElementById("btnCloseShortcuts").addEventListener("click",()=>shortcutDialog.close());
shortcutSearch.addEventListener("input",filterShortcuts);
shortcutDialog.addEventListener("click",event=>{
  if(event.target!==shortcutDialog)return;
  const r=shortcutDialog.getBoundingClientRect();
  if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)shortcutDialog.close();
});

function syncFreePlacementUI() {
  const snapOn = document.getElementById("snapToggle").checked;
  document.getElementById("editGrid").disabled = !snapOn;
  const freeBtn = document.getElementById("btnFreePlacement");
  if (freeBtn) freeBtn.classList.toggle("active", !snapOn);
}
document.getElementById("snapToggle").checked =
  localStorage.getItem("taikolab-editor-snap") !== "false";
document.getElementById("snapToggle").addEventListener("change", (e) => {
  localStorage.setItem("taikolab-editor-snap", String(e.target.checked));
  syncFreePlacementUI();
  showToast(e.target.checked ? "Grid Snap: ON" : "Off-Grid (Free Placement): ON");
});
document.getElementById("btnFreePlacement")?.addEventListener("click", (e) => {
  const snap = document.getElementById("snapToggle");
  snap.checked = !snap.checked;
  snap.dispatchEvent(new Event("change"));
  e.currentTarget.blur();
});
const savedGridSubdivision=localStorage.getItem("taikolab-editor-grid-subdivision");
const editGridPreference=document.getElementById("editGrid");
if([...editGridPreference.options].some(option=>option.value===savedGridSubdivision)){
  editGridPreference.value=savedGridSubdivision;
}
editGridPreference.addEventListener("change",()=>localStorage.setItem("taikolab-editor-grid-subdivision",editGridPreference.value));
syncFreePlacementUI();
setEditorTool("select");

// Tap Studio Buttons
document.getElementById("btnArmTap")?.addEventListener("click", toggleTapArm);

document.getElementById("btnSeedTaps")?.addEventListener("click", () => {
  const course = getActiveCourse();
  if (!course?.measures.length || !timingEditAllowed() || state.importId) return;
  const times = timingRawBarlines(course);
  const taps = course.measures.map((m,i) => ({time_sec:times[i],numerator:m.numerator,denominator:m.denominator,locked:true}));
  saveUndoPoint("Seed Taps");
  state.data.overrides.custom_downbeats = taps;
  finishTimingEdit();
  showToast(`Seeded ${taps.length} markers without changing the grid or notes.`);
});

// Auto-rebuild immediately when Section Inspector dropdowns/checkboxes change
function updateMarkRangeUI() {
  const lbl = document.getElementById("lblMarkRange");
  const btn = document.getElementById("btnCreateMarkedSection");
  if (!lbl || !btn) return;
  const inTxt = state.markInSec !== null ? fmtTime(state.markInSec) : "--:--";
  const outTxt = state.markOutSec !== null ? fmtTime(state.markOutSec) : "--:--";
  lbl.textContent = `${inTxt} / ${outTxt}`;
  btn.disabled = !(state.markInSec !== null && state.markOutSec !== null && Math.abs(state.markOutSec - state.markInSec) >= 0.25);
}

function markSectionBoundary(which) {
  if (!state.data) return;
  const offsetDelta = state.importId ? 0.0 : (state.data.overrides.global_offset_ms || 0) / 1000.0;
  const rawT = Math.max(0, getCurrentTimeSec() - offsetDelta);
  const dur = getChartDuration();
  const snapped = Number(snapTimeToBarline(rawT, 0.0, dur || rawT + 10).toFixed(3));
  if (which === "in") {
    state.markInSec = snapped;
    showToast(`Marked section IN at ${fmtTime(snapped)}`);
  } else {
    state.markOutSec = snapped;
    showToast(`Marked section OUT at ${fmtTime(snapped)}`);
  }
  updateMarkRangeUI();
}

document.getElementById("btnMarkIn").addEventListener("click", () => markSectionBoundary("in"));
document.getElementById("btnMarkOut").addEventListener("click", () => markSectionBoundary("out"));
document.getElementById("btnCreateMarkedSection").addEventListener("click", () => {
  if (state.markInSec === null || state.markOutSec === null) return;
  const s = Math.min(state.markInSec, state.markOutSec);
  const e = Math.max(state.markInSec, state.markOutSec);
  saveUndoPoint();
  if (carveSectionRange(s, e)) {
    state.markInSec = null;
    state.markOutSec = null;
    updateMarkRangeUI();
    showToast(`Created section ${fmtTime(s)} - ${fmtTime(e)}`);
  }
});

document.getElementById("btnAutoSplitSections").addEventListener("click", async () => {
  if (!state.data || state.importId) return;
  const res = await fetch(`/api/songs/${state.songId}/sections/auto-split`, { method: "POST" });
  if (!res.ok) {
    showToast("Could not auto-split sections.");
    return;
  }
  const { sections } = await res.json();
  if (!sections || !sections.length) return;
  saveUndoPoint();
  state.data.overrides.sections = sections;
  state.selectedSectionIdx = 0;
  renderSectionList();
  populateInspector();
  renderRegions(true);
  finishLocalNoteEdit();
  showToast(`Detected ${sections.length} musical sections (notes unchanged).`);
});

["secSrcDrums", "secSrcVocals", "secSrcGuitar"].forEach((id) => {
  document.getElementById(id).addEventListener("change", () => {
    document.getElementById("secFollow").dataset.sourceDirty = "1";
    document.getElementById("secFollow").value = followModeFromSourceCheckboxes();
    document.getElementById("secSourcePolicy").value = document.getElementById("secFollow").value === "auto" ? "" : "strict";
  });
});

document.getElementById("secFollow").addEventListener("change", (e) => {
  e.target.dataset.sourceDirty = "1";
  syncSourceCheckboxesFromFollow(e.target.value);
  document.getElementById("secSourcePolicy").value = e.target.value === "auto" ? "" : "strict";
});

document.getElementById("secSourcePolicy")?.addEventListener("change", (e) => {
  const follow = document.getElementById("secFollow");
  follow.dataset.sourceDirty = "1";
  if (!e.target.value) {
    follow.value = "auto";
    syncSourceCheckboxesFromFollow("auto");
  }
});
document.getElementById("secBlendStyle")?.addEventListener("change", (e) => {
  const leadEl = document.getElementById("secPhrasingLead");
  if (leadEl) leadEl.disabled = e.target.value === "simultaneous";
});

["secBpmMult", "secMeter"].forEach(id => {
  document.getElementById(id).addEventListener("change", ev => {
    if (id === "secMeter" && ev.target.value === "free") {
      const bo = document.getElementById("secBarlineOff");
      if (bo) bo.checked = true;
    }
    showToast("Section setting staged. Use Apply Section to rebuild.");
  });
});

document.getElementById("btnPinAlignmentBar")?.addEventListener("click",()=>pinNumberedAlignmentBar(Number(document.getElementById("alignmentBarNumber").value)));
document.getElementById("btnLockAlignmentAnchor")?.addEventListener("click",lockAlignmentPin);
document.getElementById("btnGuidedAlignment")?.addEventListener("click",guidedAlignment);
document.getElementById("btnScanTimingReview")?.addEventListener("click",scanTimingReview);
document.getElementById("timingReviewFilter")?.addEventListener("change",()=>refreshTimingReview(true));
document.getElementById("timingReviewList")?.addEventListener("change",()=>refreshTimingReview());
document.getElementById("btnTimingReviewPrev")?.addEventListener("click",()=>jumpTimingReview(-1));
document.getElementById("btnTimingReviewNext")?.addEventListener("click",()=>jumpTimingReview(1));
document.getElementById("btnTimingReviewJump")?.addEventListener("click",()=>jumpTimingReview());
document.getElementById("btnTimingReviewPin")?.addEventListener("click",()=>jumpTimingReview(0,true));

document.getElementById("btnJumpAlignmentAnchor")?.addEventListener("click",()=>{
  const a=selectedAlignmentAnchor();if(a)pinNumberedAlignmentBar(alignmentChartIndex(a));
});
document.getElementById("btnRemoveAlignmentAnchor")?.addEventListener("click",()=>removeAlignmentAnchor());
document.getElementById("btnClearAlignmentAnchors")?.addEventListener("click",()=>removeAlignmentAnchor(true));

// Meter pairing preview is read-only; accept as a single undoable timing edit.
document.getElementById("btnPreviewMeterPair")?.addEventListener("click", async () => {
  if (!timingEditAllowed() || state.importId) return showToast("Use a generated workspace with cached analysis.");
  if(alignmentAnchors().length)return showToast("Unlock alignment anchors before converting meter.");
  const range = document.getElementById("meterPairScope").value==="section" ? selectedSectionRange() : null;
  if (document.getElementById("meterPairScope").value==="section" && !range) return showToast("Select a section first.");
  const token=timingRequestStamp();
  const button=document.getElementById("btnPreviewMeterPair");
  const repair=document.getElementById("meterPairLegacyScroll");
  const repairLegacy=!!repair?.checked;
  button.disabled=true;
  try {
    const res=await fetch(`/api/songs/${encodeURIComponent(state.songId)}/grid/pair-meter`,{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({overrides:state.data.overrides,chart_snapshot:state.data.chart,section_range:range,repair_legacy_scroll:repairLegacy})
    });
    const data=await res.json();
    if(!timingRequestCurrent(token))return;
    if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Meter conversion rejected.");
    const q=data.summary;
    const detail=rows=>(rows||[]).map(r=>"#"+r.bar+" ("+r.reason.replaceAll("_"," ")+")").join(", ");
    const kept=detail(q.retained_bars);
    const legacyNote=q.legacy_scroll_bars ? ` One-time correction: halve the current scroll multiplier in ${q.legacy_scroll_bars} previously paired bars. Only apply if those bars are visibly doubled; deliberate later scroll changes will also be halved.` : "";
    const message=`${q.pairs} new 6/8 pairs; ${q.singletons} remaining bars converted to 3/8. ${q.old_bars} → ${q.new_bars} bars. Maximum note adjustment ${q.max_note_shift_ms} ms. Existing scroll multipliers preserved except explicit legacy correction.${legacyNote} Retained 3/4 bars: ${kept||"none in scope"}. All courses; no regeneration. Undo restores prior grid.`;
    const accepted=await labDialog("Apply 3/4 → 6/8 / 3/8",message,
      [["cancel","Cancel"],["apply","Apply paired meter","btn-accent"]]);
    if(accepted!=="apply"||!timingRequestCurrent(token))return;
    saveUndoPoint("Pair 3/4 bars into 6/8");
    clearSelection();
    state.gridAnchorIdx=null;
    state.data={...state.data,chart:data.chart,overrides:data.overrides,diagnostics:data.diagnostics};
    finishTimingEdit();
    populateChartControls();
    if(repair)repair.checked=false;
    editorDiagnostic("editor","Meter conversion applied: "+message+" Remainder source bars: "+(detail(q.singleton_bars)||"none"));
    showToast(`${q.pairs} pairs, ${q.singletons} remainders, ${q.legacy_scroll_bars} scroll repairs. Save/export when ready.`);
  }catch(error){if(timingRequestCurrent(token))showToast(error.message);}
  finally{button.disabled=false;}
});

// Per-Bar Time Signature Switcher: same duration, same slots, new meter/BPM.
document.getElementById("barMeterSelect")?.addEventListener("change", (e) => {
  const val = e.target.value;
  e.target.value = "";
  if (!val || !selectionOperationReady() || !timingEditAllowed()) return;
  if(alignmentAnchors().length)return showToast("Unlock alignment anchors before changing meter.");
  if((state.data.overrides.meter_pair_starts?.length || state.data.overrides.meter_pair_singletons?.length))return showToast("Per-bar meter changes on paired grids are not supported yet. Undo pairing first.");
  const [n,d] = val.split("/").map(Number);
  const course = getActiveCourse();
  if (!course?.measures.length) return;
  const times = timingRawBarlines(course);
  const curT = getCurrentTimeSec() - (state.importId ? getImportedOffsetDeltaSec() : (state.data.overrides.global_offset_ms || 0)/1000);
  const idx = times.findIndex((t,i) => i<times.length-1 && curT>=t && curT<times[i+1]);
  if (idx<0) return showToast("Move the playhead inside a bar first.");
  const meters = course.measures.map((m,i) => i===idx?[n,d]:[m.numerator,m.denominator]);
  const patch = state.importId ? {} : {custom_downbeats:meters.map(([numerator,denominator],i)=>({
    time_sec:times[i],numerator,denominator,locked:true
  }))};
  if (applyTimingBarlines(times, "Change Bar Meter", patch, meters)) {
    showToast(`Set bar #${idx} to ${n}/${d} (notes locked).`);
  }
});

document.getElementById("btnSnapTaps")?.addEventListener("click", async () => {
  const taps = state.data?.overrides?.custom_downbeats || [];
  if (taps.length < 2) return showToast("Record or seed at least 2 taps first.");
  if (await runTapTimingTool("snap",{taps,window_ms:45,tap_latency_ms:0},"Snap Taps")) showToast("Snapped taps (notes locked).");
});
document.getElementById("btnStraightenTaps")?.addEventListener("click", async () => {
  const taps = state.data?.overrides?.custom_downbeats || [];
  if (taps.length < 4) return showToast("Need at least 4 taps to straighten BPM.");
  if (await runTapTimingTool("straighten",{taps,tolerance_pct:5.5},"Straighten Taps")) showToast("Straightened taps (notes locked).");
});
document.getElementById("btnFillGaps")?.addEventListener("click", async () => {
  const taps = state.data?.overrides?.custom_downbeats || [];
  if (taps.length < 3) return;
  if (await runTapTimingTool("fill-gaps",{taps},"Fill Tap Gaps")) showToast("Filled tap gaps (notes locked).");
});
document.getElementById("btnClearTaps")?.addEventListener("click", async () => {
  if (await deriveTimingGrid({custom_downbeats:[],barline_times:[]}, "Clear Taps")) {
    state.sessionTaps = [];
    showToast("Cleared custom taps (notes locked).");
  }
});
document.querySelectorAll(".nudge-global").forEach(btn => {
  btn.addEventListener("click", () => {
    const inp = document.getElementById("globalOffsetInput");
    applyTimingOffset(Number(inp.value || 0)+Number(btn.dataset.ms));
  });
});
document.getElementById("globalOffsetInput").addEventListener("change", e => applyTimingOffset(Number(e.target.value || 0)));

document.querySelectorAll(".nudge-sec").forEach((btn) => {
  btn.addEventListener("click", () => {
    const inp = document.getElementById("secShiftMs");
    inp.value = parseFloat(inp.value || "0") + parseFloat(btn.dataset.ms);
    showToast("Section shift staged. Use Apply Section to rebuild.");
  });
});

document.getElementById("secDrumSens").addEventListener("input", (e) => {
  document.getElementById("lblDrumSens").textContent = `${Number(e.target.value).toFixed(2)}x`;
});
document.getElementById("secVocalSens")?.addEventListener("input", (e) => {
  const label = document.getElementById("lblVocalSens");
  if (label) label.textContent = Number(e.target.value).toFixed(2);
});
document.getElementById("secTripleDensity")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecTriples").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secDoubleDensity")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecDoubles").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secQuadDensity")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecQuads").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secSnareUpbeat")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecSnareUpbeat").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secSyncopation")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecSyncopation").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secDonKatBalance")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecDonKatBalance").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("btnSnapLaneZoom100")?.addEventListener("click", (e) => {
  document.getElementById("laneZoom").value = "340";
  e.currentTarget.blur();
  showToast("Lane Zoom snapped to 100%");
});
document.getElementById("secScrollMult")?.addEventListener("input", (e) => {
  document.getElementById("lblSecScrollMult").textContent = `${Number(e.target.value).toFixed(2)}x`;
});
document.getElementById("btnApplySectionSpeed")?.addEventListener("click", applySectionHighwaySpeedOnly);
document.querySelectorAll(".sec-speed-preset").forEach((btn) => {
  btn.addEventListener("click", () => {
    const val = Number(btn.dataset.speed || "1.0").toFixed(2);
    const inp = document.getElementById("secScrollMult");
    if (inp) {
      inp.value = val;
      document.getElementById("lblSecScrollMult").textContent = `${val}x`;
    }
  });
});
document.getElementById("secDensityScale")?.addEventListener("input", (e) => {
  document.getElementById("lblSecDensityScale").textContent = `${Math.round(Number(e.target.value))}%`;
});
for(const [id,label] of [["secStreamDensity","lblSecStreams"],["secBalloonShare","lblSecBalloonShare"]])document.getElementById(id)?.addEventListener("input",e=>{document.getElementById(label).textContent=Number(e.target.value)<0?"Auto":e.target.value+"%";});
document.getElementById("secBreathingRoom")?.addEventListener("input", e=>{
  document.getElementById("lblSecBreath").textContent=Number(e.target.value)<0?"Auto":e.target.value+"%";
});
document.getElementById("secFillRollDensity")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecRollDen").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secKusudamaDensity")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecKusuDen").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secBigNoteThresh")?.addEventListener("input", (e) => {
  document.getElementById("lblSecBigThresh").textContent = TaikoControlUI.format("secBigNoteThresh", e.target.value);
});
document.getElementById("secVocalMin")?.addEventListener("input", (e) => {
  document.getElementById("lblSecVocalMin").textContent = TaikoControlUI.format("secVocalMin", e.target.value);
});
document.getElementById("secGuitarMin")?.addEventListener("input", (e) => {
  document.getElementById("lblSecGuitarMin").textContent = TaikoControlUI.format("secGuitarMin", e.target.value);
});
document.getElementById("secCymbalSens")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecCymSens").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secQuietThresh")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecQuietThresh").textContent = v >= 0.10 ? v.toFixed(2) : "Auto";
});
document.getElementById("secTripleComp")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecTripleComp").textContent = v >= 0 ? `${Math.round(v)}%` : "Auto";
});
document.getElementById("secTripleMaxHits")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecTripleMaxHits").textContent = v >= 4 ? String(Math.round(v)) : "Auto";
});
document.getElementById("secBurstCeiling")?.addEventListener("input", e=>{
  document.getElementById("lblSecBurstCeiling").textContent=Number(e.target.value)>=120?e.target.value:"Auto";
});
document.getElementById("secTripleMaxBpm")?.addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("lblSecTripleMaxBpm").textContent = v >= 120 ? String(Math.round(v)) : "Auto";
});

document.getElementById("btnApplySection").addEventListener("click", () => {
  const secs = state.data?.overrides?.sections || [];
  const sec = secs[state.selectedSectionIdx];
  if (!sec) return;
  const activeDiff = document.getElementById("diffSelect").value;
  const mode = document.getElementById("secFollow").value;
  document.getElementById("lblSectionApplySummary").textContent =
    `Apply "${sec.label || `Part ${state.selectedSectionIdx + 1}`}" (${mode}) to the selected difficulties? The visible course settings are copied to each checked difficulty. Regenerates the selected section bars and replaces old note edits there; other bars stay unchanged. Timing changes require separate confirmation. This does not export to YataiDON.`;
  document.querySelectorAll(".sec-diff-chk").forEach((chk) => {
    chk.disabled = !state.data.chart.courses.some(c => c.difficulty === chk.value);
    chk.checked = !chk.disabled && chk.value === activeDiff;
  });
  document.getElementById("sectionApplyModal").classList.remove("hidden");
});

document.getElementById("btnCloseSectionApplyModal").addEventListener("click", () => {
  document.getElementById("sectionApplyModal").classList.add("hidden");
});
document.getElementById("btnSecDiffCurrent").addEventListener("click", () => {
  const activeDiff = document.getElementById("diffSelect").value;
  document.querySelectorAll(".sec-diff-chk").forEach((chk) => {
    chk.checked = chk.value === activeDiff;
  });
});
document.getElementById("btnSecDiffAll").addEventListener("click", () => {
  document.querySelectorAll(".sec-diff-chk").forEach((chk) => {
    chk.checked = !chk.disabled;
  });
});
document.getElementById("btnConfirmApplySection").addEventListener("click", async () => {
  const chosen = [...document.querySelectorAll(".sec-diff-chk")]
    .filter((chk) => chk.checked && !chk.disabled)
    .map((chk) => chk.value);
  if (!chosen.length) {
    showToast("Select at least one difficulty.");
    return;
  }
  if (state.importId || state.rebuildInFlight || editorBusy || chartBuilderDraft)
    return showToast("Finish the current operation; section rebuild requires cached analysis.");
  if(sectionMidiDirty&&["tracks","adjust"].includes(sectionMidiMode().value)){
    const draft=sectionMidiDraft,data=instrumentReferenceData;
    if((sectionMidiMode().value==="adjust"&&!sectionMidiAdjustment)||!draft||!data||draft.sha256!==data.sha256||!data.tracks.some(t=>draft.selected_ids.includes(t.id)&&(draft.role_weights[t.role]??100)>0&&(draft.track_weights[t.id]??100)>0))
      return showToast("Select at least one verified MIDI track with non-zero weight.");
  }
  const snapshot = cloneEditState("Rebuild Section");
  const acceptedSeq = state.editSeq;
  const accepted = state.data.overrides;
  const staged = sanitizeOverridesForClone(accepted);
  const idx = state.selectedSectionIdx;
  try {
    state.data.overrides = staged;
    readInspectorIntoSelected(chosen);
  } finally { state.data.overrides = accepted; }
  const sec = staged.sections[idx], old = accepted.sections[idx];
  if (!sec || !old) return;
  const changedTiming = ["offset_shift_ms","bpm","bpm_multiplier","numerator","denominator","free_timing"]
    .some(k => (sec[k] ?? null) !== (old[k] ?? null));
  document.getElementById("sectionApplyModal").classList.add("hidden");
  if (changedTiming) {
    if(alignmentAnchors().length)return showToast("Unlock alignment anchors before changing section timing.");
    // Existing timing-altering workflow is intentional, not a scoped arrangement operation.
    if (!await labConfirm("Apply timing changes?", "The section timing settings changed. This uses the existing whole-chart timing rebuild rather than a grid-locked replacement. Other notes may change. Undo is available.", "Apply timing")) return;
    if (state.data?.overrides !== accepted || state.editSeq !== acceptedSeq || state.rebuildInFlight || chartBuilderDraft) return;
    pushUndoSnapshot(snapshot);
    state.data.overrides = staged;
    state.editSeq += 1;
    await rebuildChart(false);
    return;
  }
  await rebuildSectionRanges(staged, [[sec.start_sec,sec.end_sec]], chosen, snapshot, idx);
});

document.getElementById("btnSplitHere").addEventListener("click", splitSectionAtPlayhead);
document.getElementById("btnSplitAtPlayhead").addEventListener("click", splitSectionAtPlayhead);
document.getElementById("btnSectionFromSel").addEventListener("click", createSectionFromSelection);
document.getElementById("btnTailFromHighway").addEventListener("click", () => {
  chooseHighwayTailCutoff();
  tailChoiceManual = true;
});
document.getElementById("trimCutoffSelect").addEventListener("focus", () => {
  if (!tailChoiceManual && !state.data?.overrides?.trim_end_sec) chooseHighwayTailCutoff();
});
document.getElementById("trimCutoffSelect").addEventListener("change", (event) => {
  tailChoiceManual = true;
  const selected = event.target.value;
  document.getElementById("btnApplyTailTrim").disabled =
    !getSharedTailTrimCutoffs().some((timeSec) => timeSec.toFixed(3) === selected);
});
document.getElementById("chkTrimFade").addEventListener("change", (event) => {
  document.getElementById("trimFadeDurationWrap").classList.toggle("hidden", !event.target.checked);
  document.getElementById("outroWrap").classList.toggle("hidden", event.target.checked);
});
document.getElementById("btnApplyTailTrim").addEventListener("click", async () => {
  if (!state.data) return;
  if (!tailChoiceManual && !state.data.overrides.trim_end_sec) chooseHighwayTailCutoff();
  const selectedEnd = document.getElementById("trimCutoffSelect").value;
  const cutoffSec = getSharedTailTrimCutoffs().find((t) => t.toFixed(3) === selectedEnd);
  if (!Number.isFinite(cutoffSec) || !getSharedTailTrimCutoffs().some((timeSec) => Math.abs(timeSec - cutoffSec) <= 0.025)) {
    showToast("Choose a barline shared by every difficulty.");
    return;
  }
  if(alignmentAnchors().some(a=>a.audio_time_sec-(Number(state.data.overrides.global_offset_ms)||0)/1000>=cutoffSec-.001))
    return showToast("Tail cutoff would remove a locked alignment anchor. Unlock it first.");
  const info = getTailTrimInfo(cutoffSec);
  const fadeDurationSec = document.getElementById("chkTrimFade").checked
    ? Number(document.getElementById("trimFadeDurationSec").value)
    : null;
  const outroBars = fadeDurationSec ? 0 : Number(document.getElementById("outroBars").value);
  const fadeText = fadeDurationSec
    ? (state.importId
      ? `\nShorten the audio and fade to silence over the last ${fadeDurationSec} seconds.`
      : `\nAfter the last playable bar, fade for up to ${fadeDurationSec} seconds. The chart ends at the cutoff; the fade affects audio only.`)
    : `\nKeep the full recording. Add ${outroBars} empty bars in the TJA. No extra hits.`;
  const confirmLabel = info.barIdx > 0
    ? `Bar #${info.lastKeptBar} (at #${info.barIdx})`
    : fmtTime(cutoffSec);
  if (!await labConfirm("Apply chart tail",
    (info.removedMeasures === 0 ? "Update audio at the current chart end?" :
`Trim every difficulty after ${confirmLabel} and remove ${info.removedMeasures} measures across ${info.courseCount} courses?`) +
    `${fadeText}\n\nThe original audio and section metadata will be kept. You can Undo this operation.`
  )) return;

  saveUndoPoint("Trim Chart Tail");
  state.data.overrides.trim_end_sec = cutoffSec;
  state.data.overrides.outro_bars = outroBars;
  if (fadeDurationSec) {
    state.data.overrides.audio_fade_duration_sec = fadeDurationSec;
  } else {
    delete state.data.overrides.audio_fade_duration_sec;
  }
  state.viewTime = Math.min(state.viewTime || 0, cutoffSec);
  state.editSeq += 1;
  await rebuildChart(false);
});
document.getElementById("btnClearTailTrim").addEventListener("click", async () => {
  if (!state.data?.overrides?.trim_end_sec) return;
  saveUndoPoint("Clear Chart Tail Trim");
  delete state.data.overrides.trim_end_sec;
  state.data.overrides.outro_bars = 0;
  delete state.data.overrides.audio_fade_duration_sec;
  state.editSeq += 1;
  await rebuildChart(false);
});
document.getElementById("btnQuantizeSection").addEventListener("click", straightenSelectedSectionBpm);
document.getElementById("secBpm").addEventListener("change", () => {
  showToast("Section BPM staged. Use Apply Section to rebuild.");
});

async function rebuildSectionRanges(staged, ranges, difficulties, snapshot, selectedIdx) {
  if (state.rebuildInFlight || editorBusy || chartBuilderDraft) return false;
  const originalData = state.data, songId = state.songId, seq = state.editSeq;
  state.rebuildInFlight = true;
  editorDiagnostic("rebuild","Section rebuild started · "+(difficulties?.join(", ")||"all courses")+" · "+JSON.stringify(ranges),songId);
  try {
    const response = await fetch(`/api/songs/${encodeURIComponent(songId)}/rebuild-locked`, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({overrides:staged, chart_snapshot:snapshot.chartSnapshot,
        difficulties, keep_manual_edits:false, recovery:true,
        recovery_overrides:snapshot.overrides, section_ranges:ranges})
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "Section rebuild failed.");
    window.TaikoDiagnostics?.report(payload,songId,"Section rebuild candidate");
    if (state.data !== originalData || state.songId !== songId || state.editSeq !== seq) {
      showToast("Editor changed; stale section rebuild discarded."); return false;
    }
    pushUndoSnapshot(snapshot);
    state.data = {...state.data, chart:payload.chart, overrides:payload.overrides, diagnostics:payload.diagnostics};
    if (staged.title) state.data.chart.title = staged.title;
    if (staged.artist) state.data.chart.subtitle = staged.artist;
    state.selectedSectionIdx = selectedIdx;
    clearSelection();
    renderSectionList(); renderRegions(false); populateChartControls();
    finishLocalNoteEdit();
    showToast("Section rebuilt in place — Undo and recovery available.");
    return true;
  } catch (error) {
    showToast(error.message || "Section rebuild failed.");
    return false;
  } finally { state.rebuildInFlight = false; }
}
document.getElementById("btnDeleteSection").addEventListener("click", async () => {
  const secs = state.data?.overrides?.sections || [];
  const idx = state.selectedSectionIdx;
  if (secs.length <= 1 || idx <= 0) return showToast("Cannot merge the first section");
  if (state.importId) return showToast("Merge and regenerate requires a generated project with cached analysis.");
  if (state.rebuildInFlight || chartBuilderDraft || editorBusy) return showToast("Finish the current operation first.");
  const snapshot = cloneEditState("Merge Section");
  const seq = state.editSeq, data = state.data;
  if (!await labConfirm("Merge and rebuild section?",
    "Merge into the previous section and regenerate both sections using the previous section's rules. All difficulties are affected. Old manual notes and rests inside the rebuilt bars are replaced; other bars, grid and audio stay unchanged. Undo and a recovery snapshot are available.", "Merge and rebuild")) return;
  if (state.data !== data || state.editSeq !== seq || state.selectedSectionIdx !== idx) return;
  const staged = snapshot.overrides;
  const current = staged.sections[idx];
  const previous = staged.sections[idx-1];
  previous.end_sec = current.end_sec;
  staged.sections.splice(idx,1);
  // Recovery must contain the original overrides, not the staged merge.
  const recovery = cloneEditState("Merge Section");
  await rebuildSectionRanges(staged, [[previous.start_sec,previous.end_sec]], null, recovery, idx-1);
});
document.getElementById("btnResetEdits").addEventListener("click", () => {
  if (!state.data) return;
  const difficulty = document.getElementById("diffSelect").value;
  const prefix = `${difficulty}:`;
  saveUndoPoint();
  state.data.overrides.note_edits = Object.fromEntries(
    Object.entries(state.data.overrides.note_edits || {}).filter(([key]) => !key.startsWith(prefix))
  );
  if (state.data.overrides.balloon_counts_by_course) {
    delete state.data.overrides.balloon_counts_by_course[difficulty];
  }
  clearSelection();
  state.editSeq += 1;
  rebuildChart(false);
  showToast(`${difficulty} manual edits cleared`);
});

document.getElementById("btnApplyStartupPreroll").addEventListener("click", () => void saveStartupPreroll(2));
document.getElementById("btnRemoveStartupPreroll").addEventListener("click", () => void saveStartupPreroll(0));
document.getElementById("btnExport").addEventListener("click", () => {
  if (!state.data) return;
  if (state.importId) {
    rebuildChart(true);
    return;
  }
  const baseId = state.songId || "song";
  editorField("lblExportDraftNote").textContent = state.activeProjectId
    ? `Draft “${state.activeProjectName}” · Base song: ${baseId}. Export as new keeps the base song intact.`
    : `Current folder: ${baseId}. Export as new creates a separate song.`;
  showName("exportDraft", readName("matrixName"));
  editorField("exportDraftIdInput").value = "";
  document.getElementById("exportDraftModal").classList.remove("hidden");
});

// --- Editable Star Rating (LEVEL) ---
document.getElementById("courseStarsInput").addEventListener("change", (e) => {
  if (!state.data) return;
  const diff = document.getElementById("diffSelect").value;
  const stars = Math.max(1, Math.min(12, Math.round(Number(e.target.value || "5"))));
  e.target.value = String(stars);
  saveUndoPoint();
  if (!state.data.overrides.difficulty_overrides) state.data.overrides.difficulty_overrides = {};
  const existing = state.data.overrides.difficulty_overrides[diff] || {};
  state.data.overrides.difficulty_overrides[diff] = { ...existing, star_rating: stars };
  const course = getActiveCourse();
  if (course) course.level_stars = stars;
  finishLocalNoteEdit();
});

// --- Course Copy / Move / Delete Modal ---
function renderCourseModal() {
  if (!state.data) return;
  const courses = state.data.chart.courses || [];
  const diags = state.data.diagnostics || [];
  const allDiffs = state.importId
    ? ["easy", "normal", "hard", "oni", ...(courses.some((c) => c.difficulty === "ura") ? ["ura"] : [])]
    : ["easy", "normal", "hard", "oni", "ura"];

  const summary = document.getElementById("courseSummaryList");
  summary.innerHTML = "";
  for (const diff of allDiffs) {
    const c = courses.find((item) => item.difficulty === diff);
    const d = diags.find((item) => item.difficulty === diff);
    const row = document.createElement("div");
    row.className = "course-summary-row";
    row.innerHTML = `<strong>${COURSE_LABELS[diff] || diff}</strong><span class="mono">${
      c ? `${c.level_stars}★ · ${d ? d.total_notes : 0} notes` : "Not present"
    }</span>`;
    summary.appendChild(row);
  }

  const srcSel = document.getElementById("courseSrcSelect");
  const dstSel = document.getElementById("courseDstSelect");
  const activeDiff = document.getElementById("diffSelect").value;
  srcSel.innerHTML = "";
  dstSel.innerHTML = "";
  for (const c of courses) {
    const opt = document.createElement("option");
    opt.value = c.difficulty;
    opt.textContent = `${COURSE_LABELS[c.difficulty] || c.difficulty} (${c.level_stars}★)`;
    srcSel.appendChild(opt);
  }
  for (const diff of allDiffs) {
    const opt = document.createElement("option");
    opt.value = diff;
    opt.textContent = COURSE_LABELS[diff] || diff;
    dstSel.appendChild(opt);
  }
  if (courses.some((c) => c.difficulty === activeDiff)) srcSel.value = activeDiff;
  const firstOther = allDiffs.find((d) => d !== srcSel.value) || allDiffs[0];
  dstSel.value = firstOther;
  const srcCourse = courses.find((c) => c.difficulty === srcSel.value);
  document.getElementById("courseTargetStars").value = String(srcCourse ? srcCourse.level_stars : 5);

  document.getElementById("btnCourseDeleteOnly").disabled = courses.length <= 1;
  const hasRemoved = Boolean(state.data.overrides?.disabled_courses?.length);
  document.getElementById("btnCourseRestoreAll").classList.toggle("hidden", Boolean(state.importId) || !hasRemoved);
}

document.getElementById("courseSrcSelect").addEventListener("change", (e) => {
  const c = (state.data?.chart?.courses || []).find((item) => item.difficulty === e.target.value);
  if (c) document.getElementById("courseTargetStars").value = String(c.level_stars);
});

async function applyCourseTransfer(removeSource) {
  if (!state.data) return;
  const src = document.getElementById("courseSrcSelect").value;
  const dst = document.getElementById("courseDstSelect").value;
  if (!src || !dst || src === dst) {
    showToast("Choose two different difficulties for Source and Target.");
    return;
  }
  const courses = state.data.chart.courses || [];
  if (removeSource && courses.length <= 1) {
    showToast("At least one course must remain.");
    return;
  }
  const stars = Math.max(1, Math.min(12, Math.round(Number(document.getElementById("courseTargetStars").value || "5"))));

  saveUndoPoint();
  const ov = state.data.overrides;
  if (!ov.note_edits) ov.note_edits = {};
  if (!ov.course_sources) ov.course_sources = {};
  if (!ov.disabled_courses) ov.disabled_courses = [];
  if (!ov.difficulty_overrides) ov.difficulty_overrides = {};
  if (!ov.balloon_counts_by_course) ov.balloon_counts_by_course = {};
  if (!ov.fill_rolls_by_course) ov.fill_rolls_by_course = {};

  const dstPrefix = `${dst}:`;
  const srcPrefix = `${src}:`;
  const cleaned = Object.fromEntries(
    Object.entries(ov.note_edits).filter(([k]) => !k.startsWith(dstPrefix))
  );
  for (const [k, v] of Object.entries(ov.note_edits)) {
    if (k.startsWith(srcPrefix)) {
      cleaned[dstPrefix + k.slice(srcPrefix.length)] = v;
    }
  }
  ov.note_edits = cleaned;

  const srcCourse = courses.find((c) => c.difficulty === src);
  const srcBalloons = ov.balloon_counts_by_course[src] ?? srcCourse?.balloon_counts ?? [];
  ov.balloon_counts_by_course[dst] = [...srcBalloons];

  ov.course_sources[dst] = ov.course_sources[src] || src;
  if (dst === "ura" && !state.importId) ov.include_ura = true;
  ov.disabled_courses = ov.disabled_courses.filter((d) => d !== dst);

  const srcDiffOv = ov.difficulty_overrides[src] || {};
  ov.difficulty_overrides[dst] = { ...srcDiffOv, star_rating: stars };
  if (ov.fill_rolls_by_course[src] !== undefined) {
    ov.fill_rolls_by_course[dst] = ov.fill_rolls_by_course[src];
  }

  if (removeSource) {
    ov.disabled_courses = [...new Set([...ov.disabled_courses, src])];
  }

  document.getElementById("courseModal").classList.add("hidden");
  clearSelection();
  state.editSeq += 1;
  await rebuildChart(false);
  document.getElementById("diffSelect").value = dst;
  renderDiagnostics();
  populateChartControls();
  showToast(removeSource ? `Moved ${src} → ${dst} and deleted ${src}` : `Copied ${src} → ${dst}`);
}

document.getElementById("btnManageCourses").addEventListener("click", () => {
  if (!state.data) return;
  renderCourseModal();
  document.getElementById("courseModal").classList.remove("hidden");
});
document.getElementById("btnCloseCourseModal").addEventListener("click", () => {
  document.getElementById("courseModal").classList.add("hidden");
});
document.getElementById("btnCourseCopyKeep").addEventListener("click", () => applyCourseTransfer(false));
document.getElementById("btnCourseMoveDelete").addEventListener("click", () => applyCourseTransfer(true));
document.getElementById("btnCourseDeleteOnly").addEventListener("click", async () => {
  if (!state.data) return;
  const courses = state.data.chart.courses || [];
  if (courses.length <= 1) {
    showToast("At least one course must remain.");
    return;
  }
  const src = document.getElementById("courseSrcSelect").value;
  saveUndoPoint();
  const ov = state.data.overrides;
  ov.disabled_courses = [...new Set([...(ov.disabled_courses || []), src])];
  document.getElementById("courseModal").classList.add("hidden");
  clearSelection();
  state.editSeq += 1;
  await rebuildChart(false);
  showToast(`Removed ${src} course`);
});
document.getElementById("btnCourseRestoreAll").addEventListener("click", async () => {
  if (!state.data || state.importId) return;
  saveUndoPoint();
  state.data.overrides.disabled_courses = [];
  state.data.overrides.course_sources = {};
  document.getElementById("courseModal").classList.add("hidden");
  state.editSeq += 1;
  await rebuildChart(false);
  showToast("Restored default courses");
});

// --- Save / Open Project Modal (workspace/saved_projects) ---
document.getElementById("btnCloseProjectModal").addEventListener("click", () => {
  afterDraftSave = null;
  document.getElementById("projectModal").classList.add("hidden");
});

document.getElementById("btnSaveProject").addEventListener("click", () => {
  if (!state.data) return;
  document.getElementById("projectModalTitle").textContent = "Save Project Draft";
  document.getElementById("projectSaveForm").classList.remove("hidden");
  document.getElementById("projectListWrap").classList.add("hidden");
  const defaultName = state.activeProjectId ? state.activeProjectName : (state.data.chart.title || "taiko-project");
  document.getElementById("projectNameInput").value = defaultName;
  document.getElementById("projectModal").classList.remove("hidden");
});

document.getElementById("btnConfirmSaveProject").addEventListener("click", async () => {
  if (!state.data) return;
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes before saving.");
  if (state.rebuildInFlight) return showToast("Wait for the preview to finish.");
  if (!state.importId && !commitName("matrixName")) return;
  const projectName = document.getElementById("projectNameInput").value.trim();
  if (!projectName) {
    showToast("Enter a project name.");
    return;
  }
  if (state.importId && !state.sourceTjaPath) {
    showToast("Cannot save an imported TJA project without its source file path.");
    return;
  }
  state.data.overrides.preset = document.getElementById("presetSelect").value;
  state.data.overrides.global_offset_ms = parseFloat(document.getElementById("globalOffsetInput").value || "0");
  const payload = {
    project_name: projectName,
    mode: state.importId ? "imported_tja" : "song",
    song_id: state.importId ? null : state.songId,
    source_tja_path: state.importId ? state.sourceTjaPath : null,
    overrides: state.data.overrides,
    chart_snapshot: state.data.chart,
    active_difficulty: document.getElementById("diffSelect").value,
    playhead_sec: Math.max(0, getCurrentTimeSec()),
    lane_zoom: parseFloat(document.getElementById("laneZoom").value || "340"),
  };
  const sentStamp = editStamp();
  const res = await guardedWrite("/api/projects/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res) return;
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not save project");
    return;
  }
  const saved = await res.json();
  state.activeProjectName = saved.project_name;
  state.activeProjectId = saved.project_id;
  if (!state.importId) {
    updateBuilderBackLink(state.songId, saved.project_id);
    await refreshSongAndProjectDropdown(`project:${saved.project_id}`);
  }
  updateSongModeBadge();
  document.getElementById("projectModal").classList.add("hidden");
  showToast(`Saved draft → ★ ${saved.project_name}`);
  const next = afterDraftSave;
  afterDraftSave = null;
  if (editStamp() !== sentStamp) return showToast("Draft saved. Newer changes are still unsaved.");
  checkpoint();
  if (next) await switchEditor(next);
});

async function refreshProjectList() {
  const res = await fetch("/api/projects");
  const listEl = document.getElementById("projectList");
  listEl.innerHTML = "";
  if (!res.ok) {
    showToast("Could not load saved projects");
    return;
  }
  const { projects } = await res.json();
  if (!projects.length) {
    listEl.innerHTML = '<div class="hint">No saved projects yet in workspace/saved_projects/.</div>';
  }
  const missing = await fetch("/api/editor/unlinked-exports");
  if (missing.ok) {
    for (const id of (await missing.json()).ids) {
      const row = document.createElement("div");
      row.className = "course-summary-row";
      row.textContent = "Game export only • " + id;
      const remove = document.createElement("button");
      remove.className = "btn-danger";
      remove.textContent = "Review removal";
      remove.onclick = () => removeEditorItem(null, id, "game");
      row.appendChild(remove);
      listEl.appendChild(row);
    }
  }
  for (const p of projects) {
    const row = document.createElement("div");
    row.className = "course-summary-row";
    row.innerHTML = `
      <div>
        <div><strong></strong></div>
        <div class="sec-meta"></div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn-accent btn-open-proj">Load</button>
        <button type="button" class="btn-danger btn-del-proj">Delete</button>
      </div>
    `;
    row.querySelector("strong").textContent = p.project_name;
    row.querySelector(".sec-meta").textContent = [p.mode === "imported_tja" ? "TJA" : p.song_id, p.active_difficulty, p.saved_at].join(" • ");
    row.querySelector(".btn-open-proj").onclick = () => switchEditor(() => loadSavedProject(p.project_id));
    row.querySelector(".btn-del-proj").onclick = () => removeEditorItem(p.project_id);
    listEl.appendChild(row);
  }
}

async function loadSavedProject(projectId) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/open`, { method: "POST" });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not open saved project");
    return;
  }
  const { project, import_id } = await res.json();
  document.getElementById("projectModal").classList.add("hidden");

  if (project.mode === "imported_tja" && import_id) {
    if (!await loadImportedTja(import_id, project.source_tja_path)) return;
  } else if (project.song_id) {
    if (!await loadSong(project.song_id, { skipSessionRestore: true })) return;
  } else return showToast("Draft has no source song.");

  state.activeProjectName = project.project_name;
  state.activeProjectId = projectId;
  if (project.mode === "song") updateBuilderBackLink(project.song_id, projectId);
  state.data.overrides = project.overrides;
  state.data.overrides.song_id = state.songId;
  if (project.chart_snapshot) state.data.chart = project.chart_snapshot;
  document.getElementById("globalOffsetInput").value = project.overrides.global_offset_ms || 0;
  document.getElementById("laneZoom").value = String(project.lane_zoom || 340);
  if (project.overrides.preset) {
    const presetSel = document.getElementById("presetSelect");
    if (presetSel) presetSel.value = project.overrides.preset;
  }
  selectOpeningCourse();
  state.editSeq += 1;
  state.pendingRebuild = null;
  if (project.chart_snapshot) {
    updateTapStatusBadge();
    renderSectionList();
    renderRegions(true);
    refreshLocalCourseDiagnostics();
    populateChartControls();
    populateInspector();
    updateSelectionUI();
    updateUndoButtons();
  } else if (project.mode === "imported_tja") {
    await rebuildChart(false);
  } else {
    showToast("Draft has no saved chart. Rebuild explicitly to generate notes.");
    return;
  }
  seekToSec(project.playhead_sec || 0);
  if (project.mode === "song") {
    await refreshSongAndProjectDropdown(`project:${projectId}`);
  }
  refreshEditorAudio();
  checkpoint();
  showToast(`Loaded draft ★ ${project.project_name}`);
}

document.getElementById("btnOpenProject").addEventListener("click", async () => {
  document.getElementById("projectModalTitle").textContent = "Open Saved Project (workspace/saved_projects)";
  document.getElementById("projectSaveForm").classList.add("hidden");
  document.getElementById("projectListWrap").classList.remove("hidden");
  document.getElementById("projectModal").classList.remove("hidden");
  await refreshProjectList();
});

refreshSliderProfiles();

// --- Section Customizer Matrix Modal & Save-As-New (-s) ---
const MATRIX_MODE_LABELS = {
  auto: "Inherit course",
  drums: "Drums only",
  vocals: "Vocals only",
  guitar: "Instruments only",
  drums_vocals: "Drums + Vocals",
  hybrid: "Drums + Instruments",
  vocals_guitar: "Vocals + Instruments",
  all_balanced: "All sources (drums lead)",
  chaos_roll: "Chaos drumroll",
};

function matrixChecksFromMode(mode) {
  const m = {
    drums: [true, false, false],
    vocals: [false, true, false],
    guitar: [false, false, true],
    drums_vocals: [true, true, false],
    hybrid: [true, false, true],
    vocals_guitar: [false, true, true],
    all_balanced: [true, true, true],
  };
  return m[mode] || [false, false, false];
}

function matrixModeFromChecks(d, v, g) {
  if (d && v && g) return "all_balanced";
  if (d && v) return "drums_vocals";
  if (d && g) return "hybrid";
  if (v && g) return "vocals_guitar";
  if (d) return "drums";
  if (v) return "vocals";
  if (g) return "guitar";
  return "auto";
}

function baselineRuleForSection(sec) {
  const courses = state.data?.chart?.courses || [];
  const activeDiff = document.getElementById("diffSelect").value;
  const baselineDiff = courses.some((c) => c.difficulty === "hard") ? "hard" : activeDiff;
  return sec.difficulty_rules?.[baselineDiff] || sec;
}

function renderSectionMatrixModal() {
  if (!state.data || state.importId) return;
  const courses = state.data.chart.courses || [];
  const targetBox = document.getElementById("matrixDiffTargets");
  targetBox.innerHTML = "";
  for (const c of courses) {
    const lbl = document.createElement("label");
    lbl.className = "inline-check";
    lbl.innerHTML = `<input type="checkbox" class="matrix-diff-chk" value="${c.difficulty}" checked /> ${COURSE_LABELS[c.difficulty] || c.difficulty}`;
    targetBox.appendChild(lbl);
  }

  const tbody = document.getElementById("sectionMatrixBody");
  tbody.innerHTML = "";
  const baseline = courses.some(c => c.difficulty === "hard") ? "hard" : document.getElementById("diffSelect").value;
  document.getElementById("matrixBaselineLabel").textContent =
    `Starting values: ${COURSE_LABELS[baseline] || baseline}. Edited rows update selected courses.`;
  const secs = state.data.overrides.sections || [];
  const baseTriplePct = "";
  const baseMaxHits = "";

  secs.forEach((sec, idx) => {
    const rule = baselineRuleForSection(sec);
    const mode = rule.follow_mode || "auto";
    const [bd, bv, bg] = matrixChecksFromMode(mode);
    const speedVal = Number(rule.scroll_multiplier ?? 1.0).toFixed(2);
    const densPct = Math.round((rule.density_scale ?? 1.0) * 100);
    const triVal = (rule.groove_triple_density !== null && rule.groove_triple_density !== undefined)
      ? String(Math.round(rule.groove_triple_density * 100))
      : baseTriplePct;
    const dblVal = (rule.groove_double_density !== null && rule.groove_double_density !== undefined)
      ? String(Math.round(rule.groove_double_density * 100))
      : "";
    const quadVal = (rule.groove_quad_density !== null && rule.groove_quad_density !== undefined)
      ? String(Math.round(rule.groove_quad_density * 100))
      : "";
    const compVal = (rule.groove_triple_complexity !== null && rule.groove_triple_complexity !== undefined)
      ? String(Math.round(rule.groove_triple_complexity * 100))
      : "";
    const syncVal = (rule.groove_syncopation_variety !== null && rule.groove_syncopation_variety !== undefined)
      ? String(Math.round(rule.groove_syncopation_variety * 100))
      : "";
    const snUpVal = (rule.snare_upbeat_triple_chance !== null && rule.snare_upbeat_triple_chance !== undefined)
      ? String(Math.round(rule.snare_upbeat_triple_chance * 100))
      : "";
    const dkVal = (rule.groove_don_kat_balance !== null && rule.groove_don_kat_balance !== undefined)
      ? String(Math.round(rule.groove_don_kat_balance * 100))
      : "";
    const tStyleVal = rule.groove_triple_style || "";
    const cadenceVal = rule.groove_phrase_cadence || "";
    const rollVal = (rule.fill_roll_density !== null && rule.fill_roll_density !== undefined)
      ? String(Math.round(rule.fill_roll_density * 100))
      : "";
    const kusuVal = (rule.kusudama_density !== null && rule.kusudama_density !== undefined)
      ? String(Math.round(rule.kusudama_density * 100))
      : "";
    const hitsVal = (rule.groove_triple_max_hits !== null && rule.groove_triple_max_hits !== undefined)
      ? String(rule.groove_triple_max_hits)
      : baseMaxHits;
    const invChecked = Boolean(rule.invert_colors);
    const gogoChecked = Boolean(rule.gogo_time);
    const barOffChecked = Boolean(rule.barline_off);
    const blendVal = rule.blend_style || "simultaneous";
    const leadVal = rule.phrasing_lead || "auto";

    const tr = document.createElement("tr");
    tr.dataset.secIdx = String(idx);
    tr.dataset.dirty = "0";
    tr.innerHTML = `
      <td>
        <div><strong class="matrix-section-name"></strong></div>
        <div class="sec-meta mono">${fmtTime(sec.start_sec)} – ${fmtTime(sec.end_sec)}</div>
      </td>
      <td>
        <div class="matrix-focus-cell">
          <div class="matrix-src-checks">
            <label class="inline-check"><input type="checkbox" title="Drums" aria-label="Drums" class="mx-src-d" ${bd ? "checked" : ""} /> D</label>
            <label class="inline-check"><input type="checkbox" title="Vocals" aria-label="Vocals" class="mx-src-v" ${bv ? "checked" : ""} /> V</label>
            <label class="inline-check"><input type="checkbox" title="Instruments" aria-label="Instruments" class="mx-src-g" ${bg ? "checked" : ""} /> I</label>
          </div>
          <select class="mx-follow">
            ${Object.entries(MATRIX_MODE_LABELS).map(([k, txt]) => `<option value="${k}" ${k === mode ? "selected" : ""}>${txt}</option>`).join("")}
          </select>
        </div>
      </td>
      <td>
        <div class="matrix-blend-cell">
          <select class="mx-blend" title="Simultaneous (layered) or Alternating call-and-response">
            <option value="simultaneous" ${blendVal === "simultaneous" ? "selected" : ""}>Simultaneous (Layered)</option>
            <option value="alt_2bar" ${blendVal === "alt_2bar" ? "selected" : ""}>Alt 2-Bar</option>
            <option value="alt_4bar" ${blendVal === "alt_4bar" ? "selected" : ""}>Alt 4-Bar</option>
            <option value="adaptive" ${blendVal === "adaptive" ? "selected" : ""}>Adaptive (Phrase)</option>
          </select>
          <select class="mx-lead" ${blendVal === "simultaneous" ? "disabled" : ""} title="Which source takes the lead first when alternating">
            <option value="auto" ${leadVal === "auto" ? "selected" : ""}>Lead: Auto</option>
            <option value="vocals" ${leadVal === "vocals" ? "selected" : ""}>Lead: Vocals</option>
            <option value="drums" ${leadVal === "drums" ? "selected" : ""}>Lead: Drums</option>
            <option value="instruments" ${leadVal === "instruments" ? "selected" : ""}>Lead: Instruments</option>
          </select>
        </div>
      </td>
      <td>
        <div class="matrix-blend-cell">
          <select class="mx-tstyle" title="Groove Phrase Style">
            <option value="" ${tStyleVal === "" ? "selected" : ""}>Style: Auto</option>
            <option value="pockets" ${tStyleVal === "pockets" ? "selected" : ""}>Pockets Only</option>
            <option value="full_phrases" ${tStyleVal === "full_phrases" ? "selected" : ""}>Full Phrases</option>
            <option value="hybrid" ${tStyleVal === "hybrid" ? "selected" : ""}>Classic Phrases + Pockets</option>
            <option value="universal" ${tStyleVal === "universal" ? "selected" : ""}>Universal</option>
            <option value="source_patterns" ${tStyleVal === "source_patterns" ? "selected" : ""}>Source-Locked Patterns</option>
            <option value="evidence_phrases" ${tStyleVal === "evidence_phrases" ? "selected" : ""}>Evidence-Guided Phrases</option>
            <option value="musical_hybrid" ${tStyleVal === "musical_hybrid" ? "selected" : ""}>Anchored Motifs</option>
            <option value="groove_aware" ${tStyleVal === "groove_aware" ? "selected" : ""} title="Opt-in Hard/Oni/Ura drums: recognize stable 4/4 backbeats (midtempo rock, driving grooves and gallops) across one- or two-bar patterns from MIDI + GP. Shape existing doubles/triples/quads/streams with breathing room, no invented hit times. Strict source rules and actual fills stay protected. When a groove is unrecognized or no playable pattern is possible, Classic Phrases + Pockets may reshape unprotected bars; strict sources, fills, and manual edits stay protected. Repeated GP sections reuse compatible chart motifs and plain bars. Cadence follows confirmed logical pairing; explicitly marked final choruses can use remaining budget with 4-Bar Escalation.">Groove-Aware (Shape Hits)</option>
            <option value="groove_expanded" ${tStyleVal === "groove_expanded" ? "selected" : ""} title="Opt-in Hard/Oni/Ura drums. Build doubles/triples/quads/streams around real kick/snare anchors. Confirmed fast grooves can use connected double/triple chains with rests and GP-relative repetition; ordinary kick/snare colors may change. Preserve backbeat timing, accents, fills and strict rules. Physical spacing and course density limits still apply. Falls back to Groove-Aware thinning within confirmed runs if expansion is unsafe. When a groove is unrecognized or no playable pattern is possible, Classic Phrases + Pockets may reshape unprotected bars; strict sources, fills, and manual edits stay protected. Repeated GP sections reuse compatible chart motifs and plain bars. Cadence follows confirmed logical pairing; explicitly marked final choruses can use remaining budget with 4-Bar Escalation.">Groove-Aware (Add Bursts)</option>
            <option value="groove_blocks" ${tStyleVal === "groove_blocks" ? "selected" : ""} title="Fast Hard/Oni/Ura drum grooves only. Alternate contiguous triple-chain calls and unchanged source-groove responses. Triples sets call duration; complexity sets color variation. Double/quad/stream sliders are not used in this experimental mode. Unsafe or unrecognized passages retain the source mapping.">Groove-Aware (Multi-Measure Calls)</option>
            <option value="dense_meter" ${tStyleVal === "dense_meter" ? "selected" : ""} title="Add source-anchored subdivisions using existing density, complexity and pattern sliders, without changing BPM or meter. Hard/Oni/Ura; preferred sources.">Dense Meter Development</option>
            <option value="compound_overlay" ${tStyleVal === "compound_overlay" ? "selected" : ""} title="Develop six equally spaced subdivisions per measure and finer multiples without changing bar duration, BPM or meter. Hard/Oni/Ura; preferred sources.">Compound Feel (Keep Meter)</option>
          </select>
          <select class="mx-cadence" title="Multi-Bar Cadence">
            <option value="" ${cadenceVal === "" ? "selected" : ""}>Cadence: Auto</option>
            <option value="classic_4bar" ${cadenceVal === "classic_4bar" ? "selected" : ""}>Classic 4-Bar</option>
            <option value="turnaround" ${cadenceVal === "turnaround" ? "selected" : ""}>Turnaround</option>
            <option value="escalate_4bar" ${cadenceVal === "escalate_4bar" ? "selected" : ""}>4-Bar Escalation</option>
            <option value="call_resp_8bar" ${cadenceVal === "call_resp_8bar" ? "selected" : ""}>8-Bar Call &amp; Resp</option>
            <option value="asymmetric" ${cadenceVal === "asymmetric" ? "selected" : ""}>Asymmetric</option>
          </select>
        </div>
      </td>
      <td><input type="number" class="matrix-num mx-speed" min="0.10" max="5.00" step="0.05" value="${speedVal}" title="Relative highway speed multiplier (0.10x crawl to 5.00x hyper)" /></td>
      <td><input type="number" class="matrix-num mx-density" min="30" max="250" step="5" value="${densPct}" title="Section note density %" /></td>
      <td><input type="number" class="matrix-num mx-triples" min="0" max="100" step="5" value="${triVal}" placeholder="Auto" title="Blank = inherit global/course triple %" /></td>
      <td><input type="number" class="matrix-num mx-doubles" min="0" max="100" step="5" value="${dblVal}" placeholder="Auto" title="Blank = inherit global/course double %" /></td>
      <td><input type="number" class="matrix-num mx-quads" min="0" max="100" step="5" value="${quadVal}" placeholder="Auto" title="Blank = inherit global/course quad &amp; stream %" /></td>
      <td>
        <div class="matrix-blend-cell" style="min-width:110px;">
          <label class="inline-check">Cpx <input type="number" class="matrix-num mx-comp" min="0" max="100" step="5" value="${compVal}" placeholder="Auto" /></label>
          <label class="inline-check">Syn <input type="number" class="matrix-num mx-syncopation" min="0" max="100" step="5" value="${syncVal}" placeholder="Auto" /></label>
        </div>
      </td>
      <td>
        <div class="matrix-blend-cell" style="min-width:110px;">
          <label class="inline-check">Snr <input type="number" class="matrix-num mx-snare-up" min="0" max="100" step="5" value="${snUpVal}" placeholder="Auto" /></label>
          <label class="inline-check">D/K <input type="number" class="matrix-num mx-donkat" min="0" max="100" step="5" value="${dkVal}" placeholder="Auto" /></label>
          <details class="matrix-tom-details"><summary title="Section tom color mapping; inherit leaves the shared setting unchanged.">Tom mapping</summary><div class="mx-tom-controls"></div></details>
        </div>
      </td>
      <td><input type="number" class="matrix-num mx-rolls" min="0" max="100" step="5" value="${rollVal}" placeholder="Auto" title="Blank = inherit global/course roll %" /></td>
      <td><input type="number" class="matrix-num mx-kusu" min="0" max="100" step="5" value="${kusuVal}" placeholder="Auto" title="Blank = inherit global Shaking Ball %" /></td>
      <td><input type="number" class="matrix-num mx-maxhits" min="4" max="10" step="1" value="${hitsVal}" placeholder="Auto" title="Max hits per bar eligible for triples (4-10)" /></td>
      <td>
        <div class="matrix-blend-cell">
          <label class="inline-check"><input type="checkbox" class="mx-invert" ${invChecked ? "checked" : ""} /> Invert Don&harr;Ka</label>
          <label class="inline-check"><input type="checkbox" class="mx-gogo" ${gogoChecked ? "checked" : ""} /> Go-Go Time</label>
          <label class="inline-check"><input type="checkbox" class="mx-baroff" ${barOffChecked ? "checked" : ""} /> Hide Barlines</label>
        </div>
      </td>
      <td><div class="mx-note-actions"><button type="button" class="btn-xs mx-jump" title="Seek to this section">Go</button><button type="button" class="btn-xs mx-remove-big" title="Convert existing Big Don/Ka in this row to small hits on the checked target difficulties. Apply pending row edits first. No rebuild; undoable.">Remove Big</button></div></td>
    `;

    tr.querySelector(".matrix-section-name").textContent = sec.label || `Part ${idx + 1}`;
    const profileSelect = document.createElement("select");
    profileSelect.className = "matrix-row-profile";
    profileSelect.setAttribute("aria-label", "Profile for " + (sec.label || `Part ${idx + 1}`));
    TaikoProfiles.populate(profileSelect, cachedBuiltinProfiles, cachedSliderProfiles, cachedProfileInfo, "Row profile…");
    tr.firstElementChild.append(profileSelect);
    const tomHost=tr.querySelector(".mx-tom-controls");
    TaikoTomUI.mount(tomHost,"mxTom"+idx,true,()=>{
      tr.dataset.tomDirty="1"; markDirty();
      tr.querySelector(".matrix-tom-details summary").textContent="Tom voicing • edited";
    });
    TaikoTomUI.write(tomHost,rule);
    const controls = [...tr.querySelectorAll("input,select, [data-tom=reset]")].filter(el => el !== profileSelect);
    let priorDirty = "0";
    let priorDisabled = [];
    let lastProfileKey="";
    profileSelect.addEventListener("change", () => {
      const profile = selectedProfile(profileSelect.value);
      let routing;
      try{routing=TaikoProfiles.midiRouting(profileSelect.value,cachedProfileInfo,instrumentReferenceData,profile);}
      catch(error){profileSelect.value=lastProfileKey;return showToast(error.message);}
      lastProfileKey=profileSelect.value;tr._stagedMidi=routing;
      if (profile && !tr._stagedProfile) {
        priorDirty = tr.dataset.dirty;
        priorDisabled = controls.map(el => el.disabled);
      }
      tr._stagedProfile = profile ? structuredClone(profile) : null;
      if (profile) {
        controls.forEach(el => el.disabled = true);
        markDirty();
        profileSelect.title = (cachedProfileInfo[TaikoProfiles.title(profileSelect.value)]?.description || "Saved profile") +
          " · Applies course-specific settings on Preview/Export. Other row fields are not changed.";
      } else {
        controls.forEach((el,i) => el.disabled = priorDisabled[i] || false);
        tr.dataset.dirty = priorDirty;
        tr.classList.toggle("matrix-row-dirty", priorDirty === "1");
        profileSelect.title = "Select a profile or edit settings manually.";
      }
      tr.classList.toggle("matrix-profile-staged", Boolean(profile));
    });
    const markDirty = () => {
      tr.dataset.dirty = "1";
      tr.classList.add("matrix-row-dirty");
    };
    const chkD = tr.querySelector(".mx-src-d");
    const chkV = tr.querySelector(".mx-src-v");
    const chkG = tr.querySelector(".mx-src-g");
    const selF = tr.querySelector(".mx-follow");

    [chkD, chkV, chkG].forEach((c) => c.addEventListener("change", () => {
      selF.value = matrixModeFromChecks(chkD.checked, chkV.checked, chkG.checked);
      tr.dataset.sourceDirty = "1";
      markDirty();
    }));
    selF.addEventListener("change", () => {
      const [nd, nv, ng] = matrixChecksFromMode(selF.value);
      chkD.checked = nd;
      chkV.checked = nv;
      chkG.checked = ng;
      tr.dataset.sourceDirty = "1";
      markDirty();
    });
    const selBlend = tr.querySelector(".mx-blend");
    const selLead = tr.querySelector(".mx-lead");
    selBlend.addEventListener("change", () => {
      selLead.disabled = selBlend.value === "simultaneous";
      markDirty();
    });
    tr.querySelectorAll(".mx-lead, .mx-tstyle, .mx-cadence, .mx-speed, .mx-density, .mx-triples, .mx-doubles, .mx-quads, .mx-comp, .mx-syncopation, .mx-snare-up, .mx-donkat, .mx-rolls, .mx-kusu, .mx-maxhits, .mx-invert, .mx-gogo, .mx-baroff").forEach((el) => {
      el.addEventListener("change", markDirty);
      if (el instanceof HTMLInputElement && el.type === "number") el.addEventListener("input", markDirty);
    });
    tr.querySelector(".mx-remove-big").addEventListener("click", () => {
      const targets = [...document.querySelectorAll(".matrix-diff-chk:checked")].map(c=>c.value);
      removeBigNotes(targets,sec);
    });
    tr.querySelector(".mx-jump").addEventListener("click", () => {
      selectSection(idx);
      seekToSec(sec.start_sec);
    });

    tbody.appendChild(tr);
  });
}

function applySectionMatrixToOverrides() {
  if (!state.data || state.importId) return 0;
  const targetDiffs = [...document.querySelectorAll(".matrix-diff-chk")]
    .filter((c) => c.checked)
    .map((c) => c.value);
  if (!targetDiffs.length) {
    showToast("Check at least one Target Difficulty.");
    return -1;
  }
  const allDiffs = (state.data.chart?.courses || []).map((c) => c.difficulty);
  const applyToAll = targetDiffs.length === allDiffs.length;
  const secs = state.data.overrides.sections || [];
  let dirtyCount = 0;

  document.querySelectorAll("#sectionMatrixBody tr").forEach((tr) => {
    if (tr.dataset.dirty !== "1") return;
    const idx = Number(tr.dataset.secIdx);
    const sec = secs[idx];
    if (!sec) return;
    dirtyCount += 1;
    if (tr._stagedProfile) {
      sec.difficulty_rules ||= {};
      for (const d of targetDiffs) {
        const prior = sec.difficulty_rules[d] || sec;
        const patch = TaikoProfiles.sectionPatch(tr._stagedProfile, d);
        if(tr._stagedMidi!==undefined){
          patch.midi_routing_mode=tr._stagedMidi?"tracks":"legacy";
          patch.midi_routing=structuredClone(tr._stagedMidi);
        }
        // Only arrangement fields, preserve per-course effects, speed and timing.
        sec.difficulty_rules[d] = {...prior, ...patch};
        for (const k of ["difficulty_rules","start_sec","end_sec","label","bpm","bpm_multiplier","offset_shift_ms","numerator","denominator"]) {
          delete sec.difficulty_rules[d][k];
        }
      }
      return;
    }

    const mode = tr.querySelector(".mx-follow").value;
    const scrollMult = Math.max(0.10, Math.min(5.0, parseFloat(tr.querySelector(".mx-speed").value || "1") || 1.0));
    const densScale = Math.max(0.30, Math.min(2.50, (parseFloat(tr.querySelector(".mx-density").value || "100") || 100) / 100.0));
    const triRaw = tr.querySelector(".mx-triples").value.trim();
    const triDen = triRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(triRaw) / 100.0)) : null;
    const dblRaw = tr.querySelector(".mx-doubles").value.trim();
    const dblDen = dblRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(dblRaw) / 100.0)) : null;
    const quadRaw = tr.querySelector(".mx-quads").value.trim();
    const quadDen = quadRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(quadRaw) / 100.0)) : null;
    const compRaw = tr.querySelector(".mx-comp").value.trim();
    const compVal = compRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(compRaw) / 100.0)) : null;
    const syncRaw = tr.querySelector(".mx-syncopation").value.trim();
    const syncVal = syncRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(syncRaw) / 100.0)) : null;
    const snUpRaw = tr.querySelector(".mx-snare-up").value.trim();
    const snUpVal = snUpRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(snUpRaw) / 100.0)) : null;
    const dkRaw = tr.querySelector(".mx-donkat").value.trim();
    const dkVal = dkRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(dkRaw) / 100.0)) : null;
    const tStyleVal = tr.querySelector(".mx-tstyle").value || null;
    const cadenceVal = tr.querySelector(".mx-cadence").value || null;
    const rollRaw = tr.querySelector(".mx-rolls").value.trim();
    const rollDen = rollRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(rollRaw) / 100.0)) : null;
    const kusuRaw = tr.querySelector(".mx-kusu").value.trim();
    const kusuDen = kusuRaw !== "" ? Math.max(0.0, Math.min(1.0, parseFloat(kusuRaw) / 100.0)) : null;
    const hitsRaw = tr.querySelector(".mx-maxhits").value.trim();
    const maxHits = hitsRaw !== "" ? Math.max(4, Math.min(10, parseInt(hitsRaw, 10))) : null;
    const invertColors = tr.querySelector(".mx-invert").checked;
    const gogoTime = tr.querySelector(".mx-gogo").checked;
    const barlineOff = tr.querySelector(".mx-baroff").checked;
    const blendStyle = tr.querySelector(".mx-blend").value;
    const phrasingLead = tr.querySelector(".mx-lead").value;

    const {
      difficulty_rules: _dropRules,
      start_sec: _dropStart,
      end_sec: _dropEnd,
      label: _dropLabel,
      bpm: _dropBpm,
      bpm_multiplier: _dropBpmMult,
      offset_shift_ms: _dropShift,
      numerator: _dropNum,
      denominator: _dropDen,
      ...baseRule
    } = baselineRuleForSection(sec) || {};
    const newRule = {
      ...baseRule,
      follow_mode: mode,
      source_policy: tr.dataset.sourceDirty === "1" ? (mode === "auto" ? null : "strict") : baseRule.source_policy || null,
      scroll_multiplier: scrollMult,
      density_scale: densScale,
      groove_triple_style: tStyleVal,
      groove_phrase_cadence: cadenceVal,
      groove_triple_density: triDen,
      groove_double_density: dblDen,
      groove_quad_density: quadDen,
      groove_triple_complexity: compVal,
      groove_syncopation_variety: syncVal,
      snare_upbeat_triple_chance: snUpVal,
      groove_don_kat_balance: dkVal,
      fill_roll_density: rollDen,
      kusudama_density: kusuDen,
      groove_triple_max_hits: maxHits,
      invert_colors: invertColors,
      gogo_time: gogoTime,
      barline_off: barlineOff,
      blend_style: blendStyle,
      phrasing_lead: phrasingLead,
    };

    if (!sec.difficulty_rules) sec.difficulty_rules = {};
    if (applyToAll) {
      if(tr.dataset.tomDirty==="1") Object.assign(sec,TaikoTomUI.read(tr.querySelector(".mx-tom-controls")));
      if (tr.dataset.sourceDirty === "1") {
        sec.follow_mode = mode;
        sec.source_policy = newRule.source_policy;
      }
      sec.scroll_multiplier = scrollMult;
      sec.density_scale = densScale;
      sec.groove_triple_style = tStyleVal;
      sec.groove_phrase_cadence = cadenceVal;
      sec.groove_triple_density = triDen;
      sec.groove_double_density = dblDen;
      sec.groove_quad_density = quadDen;
      sec.groove_triple_complexity = compVal;
      sec.groove_syncopation_variety = syncVal;
      sec.snare_upbeat_triple_chance = snUpVal;
      sec.groove_don_kat_balance = dkVal;
      sec.fill_roll_density = rollDen;
      sec.kusudama_density = kusuDen;
      sec.groove_triple_max_hits = maxHits;
      sec.invert_colors = invertColors;
      sec.gogo_time = gogoTime;
      sec.barline_off = barlineOff;
      sec.blend_style = blendStyle;
      sec.phrasing_lead = phrasingLead;
    }
    for (const d of targetDiffs) {
      const prior = sec.difficulty_rules[d] || sec;
      const tomRule=tr.dataset.tomDirty==="1"?TaikoTomUI.read(tr.querySelector(".mx-tom-controls")):TaikoTomUI.pick(sec.difficulty_rules[d] || {});
      const retainedPulse=Object.fromEntries(["rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling"].map(k=>[k,prior[k]??null]));
      sec.difficulty_rules[d] = tr.dataset.sourceDirty === "1" ? {...newRule,...tomRule,...retainedPulse}
        : {...newRule,...tomRule,...retainedPulse, follow_mode:prior.follow_mode || "auto", source_policy:prior.source_policy || null};
    }
  });
  return dirtyCount;
}

const matrixModal = document.getElementById("sectionMatrixModal");
const matrixWindow = matrixModal.querySelector(".modal-card");
const matrixMaxButton = document.getElementById("btnMatrixMaximize");
matrixMaxButton.addEventListener("click", () => {
  const maximized = matrixModal.classList.toggle("matrix-maximized");
  matrixWindow.style.removeProperty("width");
  matrixWindow.style.removeProperty("height");
  matrixMaxButton.textContent = maximized ? "Restore" : "Maximize";
  matrixMaxButton.setAttribute("aria-pressed", String(maximized));
});
document.getElementById("matrixColumnView").addEventListener("change", event => {
  matrixModal.querySelector(".matrix-table-wrap").dataset.view = event.target.value;
});

document.getElementById("btnOpenSectionMatrix").addEventListener("click", () => {
  if (!state.data || state.importId) return;
  renderSectionMatrixModal();
  document.getElementById("sectionMatrixModal").classList.remove("hidden");
  document.getElementById("btnCloseSectionMatrix").focus({preventScroll:true});
});
editorField("resetSongName").onclick = refreshSongInfo;
editorField("applySongName").onclick = () => {
  saveUndoPoint("Edit title and artist");
  if (!commitName("matrixName")) return;
  state.editSeq += 1;
  showName("matrixName");
  editorField("matrixNamePreview").textContent += " • Applied to editor. Save a draft or export to keep.";
};
let matrixClosePending = false;
async function closeSectionMatrix() {
  if (matrixClosePending || matrixModal.classList.contains("hidden")) return;
  if (state.rebuildInFlight) {
    showToast("Wait for the chart rebuild to finish before closing the matrix.");
    return;
  }
  matrixClosePending = true;
  try {
    if (hasPendingMatrixEdits()) {
      const answer = await labDialog("Unapplied Section Matrix edits",
        "These changes have not been applied to the chart. Close the matrix and discard them?",
        [["cancel","Keep editing"],["discard","Discard and close","btn-danger"]]);
      if (answer !== "discard") return;
      markMatrixRowsApplied();
    }
    matrixModal.classList.add("hidden");
    document.getElementById("btnOpenSectionMatrix")?.focus({preventScroll:true});
  } finally {
    matrixClosePending = false;
  }
}
document.getElementById("btnCloseSectionMatrix").addEventListener("click", closeSectionMatrix);
document.getElementById("btnMatrixAllDiffs").addEventListener("click", () => {
  document.querySelectorAll(".matrix-diff-chk").forEach((c) => { c.checked = true; });
});
document.getElementById("btnMatrixHardOni").addEventListener("click", () => {
  document.querySelectorAll(".matrix-diff-chk").forEach((c) => { c.checked = (c.value === "hard" || c.value === "oni"); });
});
document.getElementById("btnMatrixActiveOnly").addEventListener("click", () => {
  const active = document.getElementById("diffSelect").value;
  document.querySelectorAll(".matrix-diff-chk").forEach((c) => { c.checked = (c.value === active); });
});

document.getElementById("btnResetSectionMatrix").addEventListener("click", async () => {
  if (!state.data || state.importId) return;
  saveUndoPoint();
  (state.data.overrides.sections || []).forEach((sec) => {
    sec.scroll_multiplier = 1.0;
    sec.density_scale = 1.0;
    sec.groove_triple_style = null;
    sec.rhythm_pulse_multiplier=null;sec.rhythm_speed_mode=null;sec.burst_speed_ceiling=null;
    sec.groove_phrase_cadence = null;
    sec.groove_triple_density = null;
    sec.groove_double_density = null;
    sec.groove_quad_density = null;
    sec.groove_triple_complexity = null;
    sec.groove_syncopation_variety = null;
    sec.snare_upbeat_triple_chance = null;
    sec.groove_don_kat_balance = null;
    sec.fill_roll_density = null;
    sec.breathing_room = null;
    sec.recovery_cadence = null;
    sec.kusudama_density = null;
    sec.groove_triple_max_hits = null;
    sec.invert_colors = false;
    sec.gogo_time = false;
    sec.barline_off = false;
    sec.blend_style = "simultaneous";
    sec.phrasing_lead = "auto";
    sec.follow_mode = "auto";
    Object.assign(sec,TaikoTomUI.pick());
    sec.difficulty_rules = {};
  });
  renderSectionMatrixModal();
  state.editSeq += 1;
  await rebuildChart(false);
  showToast("Reset per-section customizations");
});

// Apply just the dirty matrix rows, rather than regenerating and overlaying the entire chart.
async function applyDirtyMatrixRows(namePrefix) {
  if (!state.data || state.importId || state.rebuildInFlight || editorBusy || chartBuilderDraft) return false;
  const rows = [...document.querySelectorAll('#sectionMatrixBody tr[data-dirty="1"]')];
  const targets = [...document.querySelectorAll(".matrix-diff-chk:checked")].map(c=>c.value);
  if (!rows.length) {
    const n = readName(namePrefix), old = currentName();
    if (!n.base) { labNotice("Enter a display title for the song."); return false; }
    if (n.title !== old.title || n.artist !== old.artist || n.tag !== old.tag) {
      saveUndoPoint("Edit title and artist");
      if (!commitName(namePrefix)) return false;
      state.editSeq += 1;
    }
    return true;
  }
  if (!targets.length) { showToast("Check at least one Target Difficulty."); return false; }
  const snapshot = cloneEditState("Rebuild Section Matrix");
  const data = state.data, seq = state.editSeq;
  if (!await labConfirm("Replace notes in modified sections?",
      "Rebuild only the modified section bars on the checked difficulties. Old manual note edits within those bars are replaced, including rests. Other bars and accepted timing stay unchanged. Undo and recovery are available.", "Rebuild sections")) return false;
  if (state.data !== data || state.editSeq !== seq || state.rebuildInFlight || chartBuilderDraft) return false;
  const n = readName(namePrefix);
  if (!n.base) { labNotice("Enter a display title for the song."); return false; }
  const staged = sanitizeOverridesForClone(data.overrides);
  n.artist ||= currentName().artist || "Unknown";
  Object.assign(staged,{title:n.title,artist:n.artist,editor_append_tag:n.tag});
  let changed;
  const accepted = data.overrides;
  try {
    data.overrides = staged;
    changed = applySectionMatrixToOverrides();
  } finally { data.overrides = accepted; }
  if (changed < 0) return false;
  const ranges = rows.map(row=>staged.sections[Number(row.dataset.secIdx)])
    .filter(Boolean).map(sec=>[sec.start_sec,sec.end_sec]);
  if (!ranges.length) return false;
  const ok = await rebuildSectionRanges(staged,ranges,targets,snapshot,state.selectedSectionIdx);
  if (ok) {
    markMatrixRowsApplied();
    renderSectionMatrixModal();
    document.querySelectorAll(".matrix-diff-chk").forEach(c=>c.checked=targets.includes(c.value));
    showToast(`Applied ${changed} modified section(s) — other chart bars preserved.`);
  }
  return ok;
}
document.getElementById("btnPreviewSectionMatrix").addEventListener("click", async () => {
  await applyDirtyMatrixRows("matrixName");
});

document.getElementById("btnSaveSectionMatrixPrompt").addEventListener("click", () => {
  if (!state.data || state.importId) return;
  showName("saveAs", readName("matrixName"));
  editorField("saveAsIdInput").value = "";
  document.getElementById("saveAsModal").classList.remove("hidden");
});

document.getElementById("btnCloseSaveAsModal").addEventListener("click", () => {
  document.getElementById("saveAsModal").classList.add("hidden");
});

document.getElementById("btnMatrixOverwrite").addEventListener("click", async () => {
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes before exporting.");
  if (!await applyDirtyMatrixRows("saveAs")) return;
  document.getElementById("saveAsModal").classList.add("hidden");
  document.getElementById("sectionMatrixModal").classList.add("hidden");
  state.editSeq += 1;
  await rebuildChart(true);
});

document.getElementById("btnMatrixSaveAsNew").addEventListener("click", async () => {
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes before exporting.");
  if (!await applyDirtyMatrixRows("saveAs")) return;
  const newTitle = state.data.overrides.title;
  const newId = document.getElementById("saveAsIdInput").value.trim();
  state.data.overrides.preset = document.getElementById("presetSelect").value;
  state.data.overrides.global_offset_ms = parseFloat(document.getElementById("globalOffsetInput").value || "0");
  state.data.overrides.tap_latency_ms = parseFloat(document.getElementById("tapLatencyInput")?.value || "0");

  const res = await fetch(`/api/songs/${encodeURIComponent(state.songId)}/save-as`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      new_song_id: newId || null,
      new_title: newTitle,
      overrides: state.data.overrides,
      chart_snapshot: state.data.chart,
      export_to_sim: true,
    }),
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not save sectioned chart");
    return;
  }
  const payload = await res.json();
  document.getElementById("saveAsModal").classList.add("hidden");
  document.getElementById("sectionMatrixModal").classList.add("hidden");
  await adoptNewSong(payload);
});

async function adoptNewSong(payload) {
  state.activeProjectId = null;
  state.songId = payload.song_id;
  state.activeProjectName = payload.chart.title;
  state.data = payload;
  state.editSeq += 1;
  state.editUndo = [];
  state.editRedo = [];
  state.referenceHits = payload.reference_hits || [];
  void loadInstrumentReferences(payload.song_id);
  state.selectedSectionIdx = 0;
  state.lastRegionKey = "";
  clearSelection();
  updateUndoButtons();
  await refreshSongAndProjectDropdown(payload.song_id);
  updateBuilderBackLink(payload.song_id);
  renderSectionList();
  renderRegions(true);
  renderDiagnostics();
  populateChartControls();
  populateInspector();
  refreshEditorAudio();
  checkpoint();
  history.replaceState(null, "", window.location.pathname + "?song=" + encodeURIComponent(payload.song_id));
  showToast("Saved separate chart • " + payload.chart.title);
}

editorField("btnDeleteSong").onclick = manageFiles;

function updateSongModeBadge() {
  const badge = document.getElementById("songModeBadge");
  if (!badge) return;
  const del = editorField("btnDeleteSong");
  del.disabled = !state.data;
  const menu = editorField("menuDeleteChart");
  del.textContent = "Delete / Archive…";
  if (menu) menu.textContent = del.textContent;
  del.title = "Review archive options for the game export, workspace, drafts, or entire project.";
  if (state.activeProjectId) {
    badge.textContent = "★ DRAFT";
    badge.className = "badge mode-badge-draft";
    badge.title = "Unexported draft project. Export will ask before overwriting the base song.";
  } else {
    badge.textContent = "LIVE";
    badge.className = "badge mode-badge-live";
    badge.title = "Workspace song.";
  }
}

async function refreshSongAndProjectDropdown(selectValue = null) {
  const [songsRes, projRes] = await Promise.all([fetch("/api/songs?labels=true"), fetch("/api/projects")]);
  if (!songsRes.ok || !projRes.ok) {
    showToast("Could not refresh song/project list. Existing selection kept.");
    return [];
  }
  const songsJson = await songsRes.json();
  const projJson = await projRes.json();
  const compare = (a, b) => String(a ?? "").localeCompare(String(b ?? ""), undefined, { sensitivity: "base", numeric: true });
  const songs = [...(songsJson.songs || [])].sort((a, b) => compare(a.label || a.song_id, b.label || b.song_id) || compare(a.song_id, b.song_id));
  const tjaCharts = [...(songsJson.tja_charts || [])].sort((a, b) => compare(`${a.song_id} / ${a.filename}`, `${b.song_id} / ${b.filename}`));
  const projects = (projJson.projects || []).filter((p) => p.mode === "song").sort((a, b) => compare(a.project_name, b.project_name) || compare(a.project_id, b.project_id));

  const sel = document.getElementById("songSelect");
  const prev = selectValue ?? sel.value;
  sel.innerHTML = "";

  const grpSongs = document.createElement("optgroup");
  grpSongs.label = "Songs (Workspace)";
  songs.forEach((s) => {
    const opt = document.createElement("option");
    opt.value = s.song_id;
    const title=String(s.title||s.label?.split(" — ")[0]||s.song_id);
    const tag=s.tag||"";
    const base=(tag&&title.endsWith(" "+tag)?title.slice(0,-tag.length-1):title).replace(/\s*--?auto[\s-]*v?\d+(?:[.\-]\d+)*$/i,"").trim();
    const artist=s.artist||s.label?.split(" — ").slice(1).join(" — ")||"";
    const rev=s.song_id.match(/-v(\d+)$/i)?.[1]||"1";
    opt.textContent=[base,artist].filter(Boolean).join(" — ")+"  ·  v"+rev+(s.recovered?"  ·  Recovered":"")+(tag&&!/^--?auto/i.test(tag)?"  ·  "+tag:"");
    opt.title = s.song_id;
    grpSongs.appendChild(opt);
  });
  sel.appendChild(grpSongs);

  if (tjaCharts.length > 0) {
    const grpTja = document.createElement("optgroup");
    grpTja.label = "Workspace TJA Charts";
    tjaCharts.forEach((chart) => {
      const opt = document.createElement("option");
      opt.value = `workspace-tja:${encodeURIComponent(chart.song_id)}:${encodeURIComponent(chart.filename)}`;
      opt.textContent = `${chart.song_id} / ${chart.filename} (TJA)`;
      grpTja.appendChild(opt);
    });
    sel.appendChild(grpTja);
  }

  if (projects.length > 0) {
    const grpDrafts = document.createElement("optgroup");
    grpDrafts.label = "Draft Projects (★ Unexported)";
    projects.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = `project:${p.project_id}`;
      opt.textContent = `★ ${p.project_name}`;
      grpDrafts.appendChild(opt);
    });
    sel.appendChild(grpDrafts);
  }

  if (prev && [...sel.options].some((o) => o.value === prev)) {
    sel.value = prev;
  }
  return songs;
}

document.getElementById("btnCloseExportDraftModal").addEventListener("click", () => {
  document.getElementById("exportDraftModal").classList.add("hidden");
});
document.getElementById("btnExportDraftOverwrite").addEventListener("click", async () => {
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes before exporting.");
  if (!commitName("exportDraft")) return;
  document.getElementById("exportDraftModal").classList.add("hidden");
  await rebuildChart(true);
});
document.getElementById("btnExportDraftAsNew").addEventListener("click", async () => {
  if (chartBuilderDraft) return showToast("Apply or discard Chart Rebuilder changes before exporting.");
  if (!state.data || !state.songId) return;
  if (!commitName("exportDraft")) return;
  const newTitle = state.data.overrides.title;
  const newId = document.getElementById("exportDraftIdInput").value.trim();
  state.data.overrides.preset = document.getElementById("presetSelect").value;
  state.data.overrides.global_offset_ms = parseFloat(document.getElementById("globalOffsetInput").value || "0");
  state.data.overrides.tap_latency_ms = parseFloat(document.getElementById("tapLatencyInput")?.value || "0");
  const res = await fetch(`/api/songs/${encodeURIComponent(state.songId)}/save-as`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      new_song_id: newId || null,
      new_title: newTitle,
      overrides: state.data.overrides,
      chart_snapshot: state.data.chart,
      export_to_sim: true,
    }),
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not export draft as new song");
    return;
  }
  const payload = await res.json();
  document.getElementById("exportDraftModal").classList.add("hidden");
  await adoptNewSong(payload);
});

document.getElementById("btnAttachTjaAudio").addEventListener("click", () => {
  if (!state.importId) return;
  document.getElementById("tjaAudioFileInput").click();
});

document.getElementById("tjaAudioFileInput").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  e.target.value = "";
  if (!file || !state.importId) return;
  const res = await fetch(`/api/imported/${encodeURIComponent(state.importId)}/upload-audio?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not attach audio");
    return;
  }
  // Imported TJA audio has only a Full Mix; keep the selector disabled.
  populateStemAudioSelector(["mix"], true);
  document.getElementById("btnPlay").disabled = false;
  document.getElementById("btnLoopSec").disabled = false;
  const audioUrl = getEditorAudioUrl("mix");
  initWaveSurfer(`${audioUrl}${audioUrl.includes("?") ? "&" : "?"}t=${Date.now()}`);
  showToast(`Attached audio: ${file.name}`);
});

document.getElementById("tjaFileInput")?.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  e.target.value = "";
  if (!file) return;
  const res = await fetch(`/api/upload-tja?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { "Content-Type": "text/plain" },
    body: file,
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Could not open TJA");
    return;
  }
  const info = await res.json();
  await switchEditor(async () => {
    if (!await loadImportedTja(info.import_id)) return;
  if (!info.has_audio) {
    if (await labConfirm("Attach audio",`"${file.name}" opened without audio. Select its audio file (.mp3/.ogg/.wav/.flac) now?`)) {
      document.getElementById("tjaAudioFileInput")?.click();
    }
  }
  });
});
init();
bindRhythmSourceChecks();


// Section inspector views are presentation only: staged rules survive tab changes.
(() => {
  const tabs=[...document.querySelectorAll("#sectionInspectorTabs [role=tab]")];
  const groups=[...document.querySelectorAll("#inspectorBody [data-inspector-page]")];
  function select(tab,focus=false){
    for(const t of tabs){const active=t===tab;t.setAttribute("aria-selected",String(active));t.tabIndex=active?0:-1;}
    for(const g of groups)g.hidden=g.dataset.inspectorPage!==tab.dataset.page;
    if(focus)tab.focus();
  }
  for(const tab of tabs){
    tab.addEventListener("click",()=>select(tab));
    tab.addEventListener("keydown",e=>{
      const i=tabs.indexOf(tab);
      const next=e.key==="ArrowRight"?(i+1)%tabs.length:e.key==="ArrowLeft"?(i+tabs.length-1)%tabs.length:e.key==="Home"?0:e.key==="End"?tabs.length-1:-1;
      if(next<0)return;e.preventDefault();e.stopPropagation();select(tabs[next],true);
    });
  }
  if(tabs.length)select(tabs[0]);
})();

// Fixed-position action surfaces do not change the highway geometry.
(() => {
  const triggers=[...document.querySelectorAll(".lane-popup-trigger")];
  let active=null;
  function close(restore=false){
    if(!active)return;
    const {trigger,panel}=active;active=null;
    panel.hidden=true;trigger.setAttribute("aria-expanded","false");
    if(restore)trigger.focus({preventScroll:true});
  }
  function open(trigger,focus){
    if(active?.trigger===trigger){close(true);return;}
    close();
    const panel=document.getElementById(trigger.getAttribute("aria-controls"));
    panel.hidden=false;trigger.setAttribute("aria-expanded","true");
    const r=trigger.getBoundingClientRect();
    panel.style.left="0px";panel.style.top="0px";
    // Account for browser fallback CSS zoom as well as native WebView zoom.
    const bounds=panel.getBoundingClientRect(),w=bounds.width,h=bounds.height;
    const scale=panel.offsetWidth?w/panel.offsetWidth:1;
    const top=r.bottom+h+4<=window.innerHeight?r.bottom+4:Math.max(4,r.top-h-4);
    panel.style.left=(Math.max(4,Math.min(r.left,window.innerWidth-w-4))/scale)+"px";
    panel.style.top=(top/scale)+"px";
    active={trigger,panel};
    if(focus)panel.querySelector("button:not(:disabled),select:not(:disabled)")?.focus({preventScroll:true});
  }
  for(const trigger of triggers){
    trigger.addEventListener("click",event=>open(trigger,event.detail===0));
    const panel=document.getElementById(trigger.getAttribute("aria-controls"));
    panel.addEventListener("click",event=>{
      if(event.target.closest("button:not(:disabled)"))close();
    });
  }
  document.addEventListener("pointerdown",event=>{
    if(active&&!active.panel.contains(event.target)&&!active.trigger.contains(event.target))close();
  },true);
  window.addEventListener("resize",()=>close());
  window.addEventListener("scroll",event=>{if(active&&!active.panel.contains(event.target instanceof Node?event.target:null))close();},true);
  window.addEventListener("keydown",event=>{
    if(active&&event.key==="Escape"){event.preventDefault();event.stopImmediatePropagation();close(true);}
  },true);
  document.addEventListener("focusin",event=>{
    if(active&&!active.panel.contains(event.target)&&!active.trigger.contains(event.target))close();
  });
  for(const id of ["diffSelect","songSelect"])document.getElementById(id).addEventListener("change",()=>close());
})();


// Workbench side panels: reuse accepted editor controls, never rebuild merely by opening a panel.
(() => {
  const panel=document.getElementById("editorSidePanel");
  const root=document.body;
  const title=document.getElementById("editorSideTitle");
  const pin=document.getElementById("btnPinSidePanel");
  const grip=document.getElementById("editorSideResize");
  const buttons=[...document.querySelectorAll("[data-side-open]")];
  const pages=[...panel.querySelectorAll("[data-side-page]")];
  const labels={selection:"Selection Inspector",timing:"Timing Tools",alignment:"Alignment Review",tail:"Chart Tail",diagnostics:"Chart Diagnostics"};
  const defaults={selection:340,timing:365,alignment:415,tail:365,diagnostics:440};
  const widths={};
  let pinned=false;
  try{
    const saved=JSON.parse(localStorage.getItem("taikolab-side-panels")||"{}");
    for(const key of Object.keys(labels)){
      if(Number.isFinite(saved.widths?.[key]))widths[key]=Math.max(260,Math.min(680,saved.widths[key]));
    }
    pinned=typeof saved.pinned==="boolean"?saved.pinned:Object.values(saved.pinned||{}).some(v=>v===true);
  }catch(_e){}
  let active=null,drag=null;
  const persist=()=>{try{localStorage.setItem("taikolab-side-panels",JSON.stringify({widths,pinned}));}catch(_e){}};
  const zoom=()=>Number.parseFloat(getComputedStyle(document.documentElement).zoom)||1;
  function limitWidth(w){return Math.max(220,Math.min(680,Math.max(220,window.innerWidth/zoom()-68),w));}
  function sync(){
    const visible=Boolean(active);
    panel.hidden=!visible;
    const menu=document.querySelector(".menubar");
    root.style.setProperty("--side-panel-top", Math.max(40,(menu?.getBoundingClientRect().height||0)/zoom()+6)+"px");
    const docked=visible&&pinned&&window.innerWidth/zoom()>=900;
    root.classList.toggle("side-panel-docked",docked);
    root.style.setProperty("--side-panel-width",visible?limitWidth(widths[active]||defaults[active])+"px":"0px");
    pin.setAttribute("aria-pressed",String(docked));
    pin.textContent=docked?"Unpin":"Pin";
    pin.disabled=window.innerWidth/zoom()<900;
    for(const page of pages)page.hidden=page.dataset.sidePage!==active;
    for(const button of buttons)button.setAttribute("aria-expanded",String(button.dataset.sideOpen===active));
    if(active)title.textContent=labels[active];
  }
  const selectionActions=[...panel.querySelectorAll("[data-side-action]")];
  const bigScope=document.getElementById("sideRemoveBigScope");
  const bigAction=document.getElementById("sideRemoveBig");
  const bigTarget=()=>document.getElementById(bigScope.value==="selection"?"btnSmallSelection":"btnRemoveBigNotes");
  function refreshActionStates(){
    for(const proxy of selectionActions){
      const original=document.getElementById(proxy.dataset.sideAction);
      proxy.disabled=original.disabled;
      proxy.title=original.title;
    }
    bigAction.disabled=bigTarget().disabled;
  }
  for(const proxy of selectionActions){
    proxy.type="button";
    proxy.addEventListener("click",()=>document.getElementById(proxy.dataset.sideAction).click());
    new MutationObserver(refreshActionStates).observe(document.getElementById(proxy.dataset.sideAction),{attributes:true,attributeFilter:["disabled"]});
  }
  new MutationObserver(refreshActionStates).observe(document.getElementById("btnRemoveBigNotes"),{attributes:true,attributeFilter:["disabled"]});
  bigScope.addEventListener("change",refreshActionStates);
  bigAction.addEventListener("click",()=>{
    if(bigScope.value!=="selection")document.getElementById("removeBigScope").value=bigScope.value;
    bigTarget().click();
  });
  refreshActionStates();
  function refreshSelection(){
    if(active!=="selection")return;
    refreshComparisonControls();
    refreshActionStates();
    const target=document.getElementById("sideSelectionStats");
    const count=state.selectedKeys.size,rollCount=state.selectedRollKeys.size,course=getActiveCourse();
    if(!course||!count){target.textContent=rollCount?rollCount+" selected roll(s). No ordinary notes selected.":"No notes selected.";return;}
    const selected=computeFlattenedEvents(course).notes.filter(n=>state.selectedKeys.has(n.key));
    const ka=selected.filter(n=>n.code===2||n.code===4).length;
    const big=selected.filter(n=>n.code===3||n.code===4).length;
    const bars=new Set(selected.map(n=>n.mIdx)).size;
    target.textContent=count+" hits · "+rollCount+" rolls · "+bars+" bars | "+(selected.length-ka)+" Don / "+ka+" Ka · "+big+" big hits";
  }
  function refreshDiagnostics(){
    if(active!=="diagnostics")return;
    document.getElementById("sideDiagnosticSummary").textContent=document.getElementById("diagBar").innerText.trim()||"No accepted chart loaded.";
  }
  function open(key,{automatic=false}={}){
    if(!labels[key])return;
    if(automatic&&active&&active!==key&&pinned)return;
    active=key;sync();refreshSelection();refreshDiagnostics();
  }
  function close(){active=null;drag=null;sync();}
  function toggle(key){if(active===key)close();else open(key);}
  for(const button of buttons)button.addEventListener("click",()=>toggle(button.dataset.sideOpen));
  document.getElementById("btnCloseSidePanel").addEventListener("click",close);
  pin.addEventListener("click",()=>{if(!active)return;pinned=!pinned;sync();persist();});
  grip.addEventListener("pointerdown",event=>{
    if(!active||event.button!==0)return;
    event.preventDefault();drag={key:active,start:event.clientX,width:limitWidth(widths[active]||defaults[active])};
    grip.setPointerCapture(event.pointerId);
  });
  grip.addEventListener("pointermove",event=>{
    if(!drag||drag.key!==active)return;
    widths[active]=limitWidth(drag.width+(drag.start-event.clientX)/zoom());sync();
  });
  for(const type of ["pointerup","pointercancel","lostpointercapture"])grip.addEventListener(type,()=>{if(drag){drag=null;persist();}});
  grip.addEventListener("keydown",event=>{
    if(!active||!["ArrowLeft","ArrowRight"].includes(event.key))return;
    event.preventDefault();widths[active]=limitWidth((widths[active]||defaults[active])+(event.key==="ArrowLeft"?20:-20));sync();persist();
  });
  document.addEventListener("pointerdown",event=>{
    if(!active||root.classList.contains("side-panel-docked")||drag)return;
    if(event.target.closest(".editor-side-panel,.editor-tool-rail,.editor-page [data-side-open],#btnShowTimingPanel,dialog,.modal-backdrop,.lab-overlay,.lane-context-menu"))return;
    close();
  },true);
  window.addEventListener("resize",sync);
  const menubar=document.querySelector(".menubar");
  if(menubar&&window.ResizeObserver)new ResizeObserver(sync).observe(menubar);
  // A closing panel does not change chart state or selection. Matrices/dialogs retain higher z-order.
  new MutationObserver(refreshDiagnostics).observe(document.getElementById("diagBar"),{childList:true,characterData:true,subtree:true});
  window.TaikoSidePanels={open,close,toggle,refreshSelection};
  sync();
})();

// Arrangement Studio transfers settings only; the existing editor transaction owns preview and apply.
function arrangementGridKey(chart) {
  return JSON.stringify((chart?.courses||[]).map(c=>[c.difficulty,c.measures.map(m=>[
    m.measure_idx,m.start_sec,m.end_sec,m.bpm,m.numerator,m.denominator
  ])]));
}
function consumeArrangementStudioHandoff(){
  const url=new URL(location.href);
  if(!url.searchParams.has("arrangement"))return;
  url.searchParams.delete("arrangement");
  history.replaceState(null,"",url);
  let handoff;
  try{
    handoff=JSON.parse(sessionStorage.getItem("taikolab-arrangement-handoff")||"null");
    sessionStorage.removeItem("taikolab-arrangement-handoff");
  }catch(_e){}
  if(!handoff||!state.data||state.importId||handoff.song!==state.songId||
     (handoff.draft||"")!==(state.activeProjectId||"")||
     handoff.grid!==arrangementGridKey(state.data.chart)){
    showToast("Arrangement Studio target or grid changed. Reopen the correct saved chart and try again.");
    return;
  }
  const draft=beginChartBuilderDraft(false);
  if(!draft)return;
  draft.studioHandoff={profileName:typeof handoff.profileName==="string"?handoff.profileName.slice(0,100):"",showControls:false};
  setChartBuilderLiveEnabled(false);
  setChartBuilderVisible(false);
  // The handoff contains only changed arrangement fields, never note edits, sections, or timing.
  const scalar=new Set([
    "target_highway_speed","big_note_threshold","quiet_guitar_rms_threshold","quiet_guitar_behavior",
    "groove_phrase_cadence","snare_upbeat_triple_chance","groove_syncopation_variety","groove_don_kat_balance",
/* STUDIO_COLOR_CONTROLS_BEGIN */
    "stream_rate_limit",
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
    "pattern_pockets_per_bar",
/* STUDIO_COLOR_CONTROLS_END */
/* STUDIO_COLOR_CONTROLS_BEGIN */
    "isolated_cymbal_ka_ratio","unknown_drum_ka_ratio","audio_found_ka_ratio","source_balloon_share",
/* STUDIO_COLOR_CONTROLS_END */
    "kusudama_density","groove_triple_ramp","groove_triple_style","groove_triple_max_hits","groove_triple_max_bpm",
    "rhythm_pulse_multiplier","rhythm_speed_mode","burst_speed_ceiling",
    "section_phrase_variety","enable_big_notes","fold_blasts_to_rolls","ride_cymbal_mode","hihat_mode",
    "vocal_min_strength","guitar_min_strength","cymbal_sensitivity","default_blend_style","default_phrasing_lead",
    "selective_phrase_parts",...Object.keys(TaikoTomUI.defaults||{})
  ]);
  const maps=new Set(["target_highway_speed_by_course","breathing_room_by_course","recovery_cadence_by_course","fill_roll_density_by_course","groove_triple_density_by_course","groove_double_density_by_course",
    "groove_quad_density_by_course","groove_stream_density_by_course","groove_triple_complexity_by_course"]);
  const courses=new Set(["easy","normal","hard","oni","ura"]);
  for(const [key,value] of Object.entries(handoff.changes||{})){
    if(key==="midi_routing"){
      draft.overrides.midi_routing=value;
    }else if(key==="source_arrangement"){
      // Source intent is an atomic staged value, not a per-field merge.
      draft.overrides.source_arrangement=structuredClone(value);
    }else if(key==="hori_overrides"){
      draft.overrides.hori_overrides=value;
      draft.horiChanged=true;
    }else if(scalar.has(key))draft.overrides[key]=value;
    else if(maps.has(key)){
      draft.overrides[key]||={};
      for(const [course,v] of Object.entries(value))if(courses.has(course)){
        draft.overrides[key][course]=v;
        // Match existing density staging: remove an obsolete per-course roll count.
        if(key==="fill_roll_density_by_course"&&draft.overrides.fill_rolls_by_course)
          delete draft.overrides.fill_rolls_by_course[course];
      }
    }else if(key==="difficulty_overrides"){
      draft.overrides[key]||={};
      for(const [course,rule] of Object.entries(value))if(courses.has(course)){
        draft.overrides[key][course]||={};
        for(const field of ["follow_mode","source_policy","density_scale","phrase_variation"])
          if(Object.hasOwn(rule,field))draft.overrides[key][course][field]=rule[field];
      }
    }
  }
  // A Studio stage is an explicit rebuild request, even when all displayed
  // controls already match the accepted chart.
  draft.arrangementChanged=true;
  document.getElementById("chartBuilderLiveScope").value="all";
  populateChartControls(draft.overrides);
  invalidateChartBuilderPreview();
  updateChartBuilderStatus("Studio settings staged — "+(draft.studioHandoff.profileName||"Custom settings")+" · all existing difficulties.");
  // The existing confirmation is the sole decision point. No generation or
  // accepted-state mutation occurs until the user explicitly applies it.
  void applyChartBuilder().catch(error=>{
    if(chartBuilderDraft===draft){
      draft.applying=false;draft.studioHandoff.showControls=true;
      updateChartBuilderStatus("Review failed — "+error.message);
    }
  });
}
