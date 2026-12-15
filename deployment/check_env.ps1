param(
    [ValidateSet("Standard", "ML")]
    [string]$Edition = "Standard"
)

$ErrorActionPreference = "Continue"
$Root = Split-Path $PSScriptRoot -Parent
$Python = Join-Path $Root ".venv\Scripts\python.exe"

Write-Host ""
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host " TaikoLab $Edition Deployment Diagnostics"
Write-Host "=========================================="

if (-not (Test-Path $Python)) {
    Write-Warning "Deployment Python was not found."
    exit 1
}

Write-Host ""
Write-Host "Python:"
& $Python --version

if ($Edition -eq "ML") {
    Write-Host ""
    Write-Host "NVIDIA driver and GPU:"
    $Nvidia = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($Nvidia) { & nvidia-smi }
    else { Write-Warning "nvidia-smi not found. CUDA device access is not verified." }
}

Write-Host ""
Write-Host "Python packages and runtime:"

$DiagnosticCode = @"
import importlib.metadata as metadata
import importlib.util
import torch

edition = "$Edition"
modules = [
    "numpy", "pydantic", "yaml", "librosa", "soundfile", "scipy",
    "fastapi", "uvicorn", "keyring", "mutagen", "pretty_midi",
    "synctoolbox", "torchaudio", "beat_this", "adtof_pytorch", "demucs"
]
errors = []

for name in modules:
    try:
        installed = importlib.util.find_spec(name) is not None
        print(name + ":", "installed" if installed else "missing")
    except Exception as exc:
        print(name + ": diagnostic error:", exc)

print()
print("PyTorch:", torch.__version__)
print("CUDA build:", torch.version.cuda)
print("CUDA available:", torch.cuda.is_available())

if edition == "Standard":
    if torch.version.cuda is not None:
        errors.append("Standard edition must use CPU-only PyTorch, but this is a CUDA build.")
    if importlib.util.find_spec("beat_this") is None:
        errors.append("Beat This is missing from the Standard analysis profile.")
    if importlib.util.find_spec("adtof_pytorch") is None:
        errors.append("ADTOF is missing from the Standard analysis profile.")
    if importlib.util.find_spec("torchaudio") is None:
        errors.append("Torchaudio is missing from the Standard analysis profile.")
    if importlib.util.find_spec("demucs") is not None:
        errors.append("Demucs should not be installed in the Standard profile.")
    nvidia = sorted({
        (dist.metadata.get("Name") or "")
        for dist in metadata.distributions()
        if (dist.metadata.get("Name") or "").lower().startswith("nvidia-")
    })
    if nvidia:
        errors.append("CUDA/NVIDIA Python packages remain installed: " + ", ".join(nvidia))
    if not errors:
        print("Standard CPU analysis profile: PASS")
else:
    if torch.version.cuda is None:
        errors.append("ML edition must use the CUDA-enabled PyTorch build.")
    if importlib.util.find_spec("demucs") is None:
        errors.append("Demucs is missing from the ML profile.")
    if torch.cuda.is_available():
        print("GPU:", torch.cuda.get_device_name(0))
        a = torch.rand(256, 256, device="cuda")
        b = a @ a
        torch.cuda.synchronize()
        print("GPU computation: PASS", tuple(b.shape))
    else:
        print("CUDA runtime installed; no usable CUDA device detected on this PC.")

if errors:
    for error in errors:
        print("ERROR:", error)
    raise SystemExit(1)
"@

$DiagnosticCode | & $Python -
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Python diagnostics failed for the $Edition profile."
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "WebView2:"
$WebViewFound = $false
$WebViewPaths = @(
    "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application",
    "$env:ProgramFiles\Microsoft\EdgeWebView\Application"
)
foreach ($Path in $WebViewPaths) {
    if (Test-Path $Path) {
        $Runtime = Get-ChildItem -Path $Path -Filter "msedgewebview2.exe" -Recurse -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($Runtime) { $WebViewFound = $true; break }
    }
}
if ($WebViewFound) { Write-Host "WebView2 detected." -ForegroundColor Green }
else { Write-Warning "WebView2 was not detected." }

Write-Host ""
Write-Host "Diagnostics completed."