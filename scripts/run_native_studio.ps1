$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "TaikoLab's virtual environment was not found."
}
Set-Location -LiteralPath $Root
& $Python -m taikolab.ui.native_studio
if ($LASTEXITCODE -ne 0) { throw "Native Studio exited with code $LASTEXITCODE." }
