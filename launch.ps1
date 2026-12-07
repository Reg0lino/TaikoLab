$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Launcher = Join-Path $Root "scripts\run_desktop.ps1"

if (-not (Test-Path -LiteralPath $Launcher -PathType Leaf)) {
    throw "TaikoLab's embedded desktop launcher is missing: $Launcher"
}

& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Launcher
if ($LASTEXITCODE -ne 0) {
    throw "TaikoLab embedded desktop exited with code $LASTEXITCODE."
}
