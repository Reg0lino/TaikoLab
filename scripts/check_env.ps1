param(
    [ValidateSet("Standard", "ML")]
    [string]$Edition = "Standard"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$CheckScript = Join-Path $Root "deployment\check_env.ps1"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $CheckScript -Edition $Edition
exit $LASTEXITCODE