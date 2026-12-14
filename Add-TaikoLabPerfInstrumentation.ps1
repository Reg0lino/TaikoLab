param(
    [string]$RepoRoot = (Get-Location).Path
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$appJsPath = Join-Path $RepoRoot "src\taikolab\ui\static\app.js"
if (-not (Test-Path -LiteralPath $appJsPath -PathType Leaf)) {
    throw "Could not find app.js at: $appJsPath`nRun this from the TaikoLab repository root or pass -RepoRoot."
}

$original = [System.IO.File]::ReadAllText($appJsPath)
if ($original.Contains("const TAIKOLAB_PERF = (() =>")) {
    throw "Performance instrumentation is already present. No changes were made."
}
$hadCrLf = $original.Contains("`r`n")
$text = $original.Replace("`r`n", "`n")

function Replace-Once {
    param([string]$Source, [string]$Find, [string]$Replacement, [string]$Label)
    $first = $Source.IndexOf($Find, [System.StringComparison]::Ordinal)
    if ($first -lt 0) { throw "Patch anchor not found ($Label). No file was written." }
    $second = $Source.IndexOf($Find, $first + $Find.Length, [System.StringComparison]::Ordinal)
    if ($second -ge 0) { throw "Patch anchor is not unique ($Label). No file was written." }
    return $Source.Substring(0, $first) + $Replacement + $Source.Substring($first + $Find.Length)
}

$perfBlock = @'
// Opt-in renderer profiling: append ?perf=1 to the editor URL.
// Samples are aggregated every five seconds and written to deployment-logs/runtime.log.
const TAIKOLAB_PERF = (() => {
  const enabled = new URLSearchParams(window.location.search).get("perf") === "1";
  const samples = Object.create(null);
  let lastFrameEnd = null;
  let lastReportAt = performance.now();
  let contextKey = "";
  let context = {};

  function time() {
    return enabled ? performance.now() : 0;
  }

  function record(name, durationMs) {
    if (!enabled || !Number.isFinite(durationMs)) return;
    (samples[name] ||= []).push(durationMs);
  }

  function setContext(key, nextContext) {
    if (!enabled || key === contextKey) return;
    contextKey = key;
    context = nextContext;
  }

  function summarize(values) {
    if (!values.length) return null;
    const sorted = [...values].sort((a, b) => a - b);
    const total = values.reduce((sum, value) => sum + value, 0);
    const p95Index = Math.min(sorted.length - 1, Math.ceil(sorted.length * 0.95) - 1);
    return {
      samples: values.length,
      avgMs: Number((total / values.length).toFixed(3)),
      p95Ms: Number(sorted[p95Index].toFixed(3)),
      maxMs: Number(sorted[sorted.length - 1].toFixed(3)),
    };
  }

  function flush(now) {
    const metrics = {};
    for (const [name, values] of Object.entries(samples)) {
      const summary = summarize(values);
      if (summary) metrics[name] = summary;
      values.length = 0;
    }

    const frameInterval = metrics.frameIntervalMs;
    const report = {
      type: "render-performance",
      elapsedMs: Math.round(now - lastReportAt),
      ...context,
      approximateFps: frameInterval?.avgMs
        ? Number((1000 / frameInterval.avgMs).toFixed(1))
        : null,
      metrics,
    };

    const message = `[PERF] ${JSON.stringify(report)}`;
    console.info("[TaikoLab PERF]", report);
    fetch("/api/client-log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level: "info", message }),
    }).catch(() => {});
  }

  function finish(frameStart) {
    if (!enabled) return;
    const frameEnd = performance.now();
    if (lastFrameEnd !== null) record("frameIntervalMs", frameEnd - lastFrameEnd);
    lastFrameEnd = frameEnd;
    record("frameWorkMs", frameEnd - frameStart);
    if (frameEnd - lastReportAt >= 5000) {
      flush(frameEnd);
      lastReportAt = frameEnd;
    }
  }

  return { enabled, time, record, setContext, finish };
})();
'@

$text = Replace-Once $text 'const NOTE_COLORS = {' ($perfBlock + "`nconst NOTE_COLORS = {") "insert profiler helper"
$text = Replace-Once $text 'function drawLoop() {' @'
function drawLoop() {
  const perfFrameStart = TAIKOLAB_PERF.time();
  let perfStageStart = perfFrameStart;
'@ "start frame timing"

$find = @'
  if (course) {
    const { notes, rolls } = computeFlattenedEvents(course);
'@
$replace = @'
  if (course) {
    TAIKOLAB_PERF.record("preChartMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();

    const { notes, rolls } = computeFlattenedEvents(course);
    TAIKOLAB_PERF.record("flattenMs", TAIKOLAB_PERF.time() - perfStageStart);
    const perfContextKey = `${state.songId || state.importId || ""}|${document.getElementById("diffSelect")?.value || ""}|${state.editSeq}`;
    TAIKOLAB_PERF.setContext(perfContextKey, {
      song: state.songId || state.activeProjectName || state.importId || "",
      difficulty: document.getElementById("diffSelect")?.value || "",
      measures: course.measures.length,
      noteEvents: notes.length,
      rollEvents: rolls.length,
      referenceEvents: state.referenceHits.length,
    });
    perfStageStart = TAIKOLAB_PERF.time();
'@
$text = Replace-Once $text $find $replace "time chart flattening"

$text = Replace-Once $text '    state.lastPlayTime = curT;' @'
    state.lastPlayTime = curT;
    TAIKOLAB_PERF.record("schedulerMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();
'@ "time playback scheduler"

$text = Replace-Once $text '    state.laneTimeMap.originDistance = laneDistanceAtTime(curT, state.laneTimeMap);' @'
    state.laneTimeMap.originDistance = laneDistanceAtTime(curT, state.laneTimeMap);
    TAIKOLAB_PERF.record("laneMapMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();
'@ "time lane map"

$find = @'
    if (course.measures.length > 0) {
      const lastIdx = course.measures.length;
'@
$replace = @'
    TAIKOLAB_PERF.record("measuresAndSlotsMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();

    if (course.measures.length > 0) {
      const lastIdx = course.measures.length;
'@
$text = Replace-Once $text $find $replace "time measure and grid drawing"

$text = Replace-Once $text '    for (const r of rolls) {' @'
    TAIKOLAB_PERF.record("measureTailMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();

    for (const r of rolls) {
'@ "separate measure tail timing"

$text = Replace-Once $text '    for (let i = notes.length - 1; i >= 0; i--) {' @'
    TAIKOLAB_PERF.record("rollDrawingMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();

    for (let i = notes.length - 1; i >= 0; i--) {
'@ "time roll drawing"

$text = Replace-Once $text '    ctx.fillStyle = snapOn ? "#b5c1d3" : "#F74828";' @'
    TAIKOLAB_PERF.record("noteDrawingMs", TAIKOLAB_PERF.time() - perfStageStart);
    perfStageStart = TAIKOLAB_PERF.time();

    ctx.fillStyle = snapOn ? "#b5c1d3" : "#F74828";
'@ "time note drawing"

$find = @'
  }

  requestAnimationFrame(drawLoop);
}

function subdivisionsForMeasure(measure) {
'@
$replace = @'
  }

  TAIKOLAB_PERF.record("referenceAndOverlayMs", TAIKOLAB_PERF.time() - perfStageStart);
  TAIKOLAB_PERF.finish(perfFrameStart);
  requestAnimationFrame(drawLoop);
}

function subdivisionsForMeasure(measure) {
'@
$text = Replace-Once $text $find $replace "finish frame timing"

$text = Replace-Once $text 'function initWaveSurfer(audioUrl) {' @'
function initWaveSurfer(audioUrl) {
  const waveLoadStartedAt = TAIKOLAB_PERF.time();
'@ "start waveform load timing"

$find = @'
  wavesurfer.on("ready", () => {
    wavesurfer.setVolume(parseFloat(document.getElementById("musicVol").value || "0.55"));
'@
$replace = @'
  wavesurfer.on("ready", () => {
    TAIKOLAB_PERF.record("waveReadyMs", TAIKOLAB_PERF.time() - waveLoadStartedAt);
    wavesurfer.setVolume(parseFloat(document.getElementById("musicVol").value || "0.55"));
'@
$text = Replace-Once $text $find $replace "record waveform ready time"

$text = Replace-Once $text '  const res = await fetch(`/api/songs/${songId}`);' @'
  const songRequestStartedAt = TAIKOLAB_PERF.time();
  const res = await fetch(`/api/songs/${songId}`);
  TAIKOLAB_PERF.record("songApiMs", TAIKOLAB_PERF.time() - songRequestStartedAt);
'@ "time song API request"

$find = @'
  state.data = await res.json();
  state.referenceHits = state.data.reference_hits || [];
'@
$replace = @'
  const songJsonStartedAt = TAIKOLAB_PERF.time();
  state.data = await res.json();
  TAIKOLAB_PERF.record("songJsonMs", TAIKOLAB_PERF.time() - songJsonStartedAt);
  state.referenceHits = state.data.reference_hits || [];
'@
$text = Replace-Once $text $find $replace "time song response parsing"

$find = @'
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(requestBody),
    });
    if (!res.ok) {
'@
$replace = @'
  try {
    const arrangeRequestStartedAt = TAIKOLAB_PERF.time();
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(requestBody),
    });
    TAIKOLAB_PERF.record("arrangeApiMs", TAIKOLAB_PERF.time() - arrangeRequestStartedAt);
    if (!res.ok) {
'@
$text = Replace-Once $text $find $replace "time arrange API request"

$text = Replace-Once $text '    const payload = await res.json();' @'
    const arrangeJsonStartedAt = TAIKOLAB_PERF.time();
    const payload = await res.json();
    TAIKOLAB_PERF.record("arrangeJsonMs", TAIKOLAB_PERF.time() - arrangeJsonStartedAt);
'@ "time arrange response parsing"

if ($hadCrLf) { $text = $text.Replace("`n", "`r`n") }

$backupPath = "$appJsPath.perf-backup"
if (Test-Path -LiteralPath $backupPath) {
    $backupPath = "$appJsPath.perf-backup-$(Get-Date -Format 'yyyyMMdd_HHmmss')"
}
[System.IO.File]::Copy($appJsPath, $backupPath, $false)
[System.IO.File]::WriteAllText($appJsPath, $text, [System.Text.UTF8Encoding]::new($false))

Write-Host ""
Write-Host "Performance instrumentation added."
Write-Host "Updated: $appJsPath"
Write-Host "Backup:  $backupPath"
Write-Host ""
Write-Host "Launch the editor with ?perf=1 in its URL."
Write-Host "Profiling summaries are written every 5 seconds to deployment-logs\runtime.log."
