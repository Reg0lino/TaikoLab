$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "TaikoLab's virtual environment was not found. Run START_TAIKOLAB.bat first."
}

Set-Location -LiteralPath $Root
& $Python -m taikolab.ui.desktop
if ($LASTEXITCODE -ne 0) {
    throw "TaikoLab desktop exited with code $LASTEXITCODE."
}
