param(
    [string]$RepoRoot = (Get-Location).Path
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$appJsPath = Join-Path $RepoRoot "src\taikolab\ui\static\app.js"
$indexPath = Join-Path $RepoRoot "src\taikolab\ui\static\index.html"

foreach ($path in @($appJsPath, $indexPath)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required file not found: $path"
    }
}

$app = [System.IO.File]::ReadAllText($appJsPath)
$html = [System.IO.File]::ReadAllText($indexPath)

if (-not $app.Contains("const TAIKOLAB_PERF = (() =>")) {
    throw "TAIKOLAB_PERF is missing from app.js. No changes made."
}
if ($app.Contains("[PERF] startup probe")) {
    throw "Startup probe is already installed. No changes made."
}

$oldReturn = '  return { enabled, time, record, setContext, finish };'
$newReturn = @'
  if (enabled) {
    const startup = {
      href: window.location.href,
      appJsLoadedAt: new Date().toISOString(),
      userAgent: navigator.userAgent,
    };
    const message = `[PERF] startup probe ${JSON.stringify(startup)}`;
    console.info("[TaikoLab PERF]", message);
    fetch("/api/client-log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level: "info", message }),
    }).catch((error) => {
      console.error("[TaikoLab PERF] Startup probe could not reach /api/client-log", error);
    });
  }

  return { enabled, time, record, setContext, finish };
'@

if (([regex]::Matches($app, [regex]::Escape($oldReturn))).Count -ne 1) {
    throw "Expected exactly one profiler return anchor in app.js. No changes made."
}
$app = $app.Replace($oldReturn, $newReturn)

$oldScriptTag = '<script src="/static/app.js"></script>'
$newScriptTag = '<script src="/static/app.js?perf-probe=20261214-1"></script>'
if (([regex]::Matches($html, [regex]::Escape($oldScriptTag))).Count -ne 1) {
    throw "Expected exactly one app.js script tag in index.html. No changes made."
}
$html = $html.Replace($oldScriptTag, $newScriptTag)

function Get-BackupPath([string]$Path, [string]$Suffix) {
    $candidate = "$Path.$Suffix"
    if (Test-Path -LiteralPath $candidate) {
        $candidate = "$Path.$Suffix-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    }
    return $candidate
}

$appBackup = Get-BackupPath $appJsPath "perf-probe-backup"
$htmlBackup = Get-BackupPath $indexPath "perf-probe-backup"

[System.IO.File]::Copy($appJsPath, $appBackup, $false)
[System.IO.File]::Copy($indexPath, $htmlBackup, $false)

$encoding = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($appJsPath, $app, $encoding)
[System.IO.File]::WriteAllText($indexPath, $html, $encoding)

Write-Host ""
Write-Host "Installed the profiler startup probe and cache-busted app.js."
Write-Host "app.js backup:   $appBackup"
Write-Host "index.html backup: $htmlBackup"
Write-Host ""
Write-Host "Fully exit TaikoLab, reopen it, and open the embedded editor."
Write-Host "The runtime log should immediately receive a '[PERF] startup probe' entry."
Write-Host "After 5 seconds, normal aggregated [PERF] frame metrics should follow."
