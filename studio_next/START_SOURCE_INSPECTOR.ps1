$ErrorActionPreference = "Stop"
$Python = Join-Path (Split-Path -Parent $PSScriptRoot) ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) { throw "Reference virtual environment not found." }
& $Python (Join-Path $PSScriptRoot "launch_studio.py") --source-inspector
if ($LASTEXITCODE -ne 0) { throw "Source Inspector exited with code $LASTEXITCODE" }
