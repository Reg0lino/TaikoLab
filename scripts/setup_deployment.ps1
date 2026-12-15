param(
    [switch]$Launch,
    [switch]$Update,
    [ValidateSet("Standard", "ML")]
    [string]$Edition = "Standard",
    [switch]$KeepCache
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$EditionWasExplicit = $PSBoundParameters.ContainsKey("Edition")
$EditionMarker = Join-Path $Root ".taikolab-edition"

# A packaged ZIP contains its selected profile in .taikolab-edition. Reuse that
# value on first install and preserve it on updates unless -Edition is explicit.
if (-not $EditionWasExplicit -and (Test-Path -LiteralPath $EditionMarker -PathType Leaf)) {
    $SavedEdition = (Get-Content -LiteralPath $EditionMarker -Raw).Trim()
    if ($SavedEdition -in @("Standard", "ML")) {
        $Edition = $SavedEdition
    }
}

if ($Edition -eq "ML") {
    $RequirementName = "requirements-ml.txt"
    $ConstraintName = "deployment\gpu-constraints.txt"
}
else {
    $RequirementName = "requirements.txt"
    $ConstraintName = "deployment\cpu-constraints.txt"
}
$RequirementPath = Join-Path $Root $RequirementName
$ConstraintPath = Join-Path $Root $ConstraintName

$Tools = Join-Path $Root ".tools"
$PythonDir = Join-Path $Root ".python"
$Venv = Join-Path $Root ".venv"
$Logs = Join-Path $Root "deployment-logs"
$Marker = Join-Path $Root ".taikolab-managed-venv"

$Uv = Join-Path $Tools "uv.exe"
$Python = Join-Path $Venv "Scripts\python.exe"

# Protect existing development environments.
if ((Test-Path $Venv) -and -not (Test-Path $Marker)) {
    throw @"
An existing .venv was found, but it was not created by the TaikoLab
deployment installer.

To protect your development environment, installation has stopped.

Use a clean Git clone or a separate deployment folder.
No existing virtual environment has been modified.
"@
}

foreach ($Required in @(
    (Join-Path $Root "pyproject.toml"),
    $RequirementPath,
    $ConstraintPath
)) {
    if (-not (Test-Path $Required)) {
        throw "Required file missing: $Required"
    }
}

New-Item -ItemType Directory -Path $Tools -Force | Out-Null
New-Item -ItemType Directory -Path $PythonDir -Force | Out-Null
New-Item -ItemType Directory -Path $Logs -Force | Out-Null

$LogFile = Join-Path $Logs "setup.log"
Start-Transcript -Path $LogFile -Append | Out-Null

try {
    Set-Location $Root

    # Keep uv, Python and caches local to this project.
    $env:UV_PYTHON_INSTALL_DIR = $PythonDir
    $env:UV_CACHE_DIR = Join-Path $Root ".uv-cache"
    $env:UV_INSTALL_DIR = $Tools
    $env:UV_NO_MODIFY_PATH = "1"

    # Download uv locally if necessary.
    if (-not (Test-Path $Uv)) {
        Write-Host "Downloading uv..."

        $Installer = Join-Path $Tools "install-uv.ps1"

        Invoke-WebRequest `
            -Uri "https://astral.sh/uv/install.ps1" `
            -OutFile $Installer `
            -UseBasicParsing

        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Installer

        if (-not (Test-Path $Uv)) {
            throw "uv installation failed."
        }
    }

    # Create a dedicated managed Python environment.
    if (-not (Test-Path $Venv)) {
        Write-Host "Installing Python 3.12..."

        & $Uv python install 3.12
        if ($LASTEXITCODE -ne 0) {
            throw "Python installation failed."
        }

        Write-Host "Creating isolated virtual environment..."

        & $Uv venv --python 3.12 $Venv
        if ($LASTEXITCODE -ne 0) {
            throw "Virtual environment creation failed."
        }

        # Record ownership immediately after successful creation.
        Set-Content -LiteralPath $Marker -Value (Get-Date -Format o) -Encoding UTF8
    }

    if (-not (Test-Path $Python)) {
        throw "Deployment Python executable was not found."
    }

    # Remove the previous edition's Torch/CUDA/Demucs packages when changing
    # profiles, including the first migration from the old all-in-one install.
    $PreviousEdition = $null
    if (Test-Path -LiteralPath $EditionMarker -PathType Leaf) {
        $PreviousEdition = (Get-Content -LiteralPath $EditionMarker -Raw).Trim()
    }

    if ($PreviousEdition -ne $Edition) {
        Write-Host "Preparing the $Edition dependency profile..." -ForegroundColor Cyan
        # Emit one package name per line. This avoids Windows PowerShell 5.1
        # wrapping a JSON array as one nested System.Object[] value when passed
        # to uv through argument splatting.
        $PackageListCode = @"
import importlib.metadata as metadata
remove_exact = {"torch", "torchaudio", "torchvision", "demucs", "triton", "torchtriton"}
names = set()
for dist in metadata.distributions():
    name = (dist.metadata.get("Name") or "").strip()
    normalized = name.lower().replace("_", "-")
    if normalized in remove_exact or normalized.startswith("nvidia-"):
        names.add(name)
for name in sorted(names):
    print(name)
"@
        $PackageListOutput = @($PackageListCode | & $Python -)
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect installed GPU packages before changing editions."
        }
        $PackagesToRemove = @(
            $PackageListOutput |
                ForEach-Object { ([string]$_).Trim() } |
                Where-Object { $_ -match '^[A-Za-z0-9][A-Za-z0-9._-]*$' } |
                Select-Object -Unique
        )
        if ($PackagesToRemove.Count -gt 0) {
            Write-Host ("Removing previous GPU packages: " + ($PackagesToRemove -join ", "))
            & $Uv pip uninstall --python $Python --yes @PackagesToRemove
            if ($LASTEXITCODE -ne 0) {
                throw "Could not remove the previous edition's Torch/GPU packages."
            }
        }
    }

    Write-Host ""
    if ($Update) {
        Write-Host "Updating TaikoLab $Edition dependencies from $RequirementName..." -ForegroundColor Cyan
        & $Uv pip install --upgrade --python $Python `
            --index-strategy unsafe-best-match `
            --requirement $RequirementPath
    }
    else {
        Write-Host "Installing TaikoLab $Edition dependencies from $RequirementName..." -ForegroundColor Cyan
        & $Uv pip install --python $Python `
            --index-strategy unsafe-best-match `
            --requirement $RequirementPath
    }

    if ($LASTEXITCODE -ne 0) {
        throw "Dependency installation failed."
    }

    # Check WebView2.
    $WebViewFound = $false

    $WebViewPaths = @(
        "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application",
        "$env:ProgramFiles\Microsoft\EdgeWebView\Application"
    )

    foreach ($Path in $WebViewPaths) {
        if (Test-Path $Path) {
            $Runtime = Get-ChildItem -Path $Path -Filter "msedgewebview2.exe" -Recurse -ErrorAction SilentlyContinue |
                Select-Object -First 1

            if ($Runtime) {
                $WebViewFound = $true
                break
            }
        }
    }

    if (-not $WebViewFound) {
        Write-Warning "Microsoft Edge WebView2 Runtime was not detected."

        $Answer = Read-Host "Download and install WebView2 now? (Y/N)"

        if ($Answer -match '^(Y|YES)$') {
            $Bootstrapper = Join-Path $Tools "MicrosoftEdgeWebView2Setup.exe"

            Invoke-WebRequest `
                -Uri "https://go.microsoft.com/fwlink/p/?LinkId=2124703" `
                -OutFile $Bootstrapper `
                -UseBasicParsing

            Start-Process -FilePath $Bootstrapper `
                -ArgumentList "/silent", "/install" -Wait
        }
    }

    # Run diagnostics.
    Write-Host ""
    Write-Host "Checking the deployment environment..."

    $CheckScript = Join-Path $Root "deployment\check_env.ps1"

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $CheckScript -Edition $Edition

    if ($LASTEXITCODE -ne 0) {
        throw "Environment diagnostics failed."
    }

    Set-Content -LiteralPath $EditionMarker -Value $Edition -Encoding ASCII

    if ($KeepCache) {
        Write-Host "Keeping the local uv download cache as requested." -ForegroundColor DarkGray
    }
    else {
        Write-Host "Clearing downloaded package cache to reclaim disk space..." -ForegroundColor Cyan
        & $Uv cache clean
        if ($LASTEXITCODE -eq 0) {
            Write-Host "uv download cache cleared." -ForegroundColor Green
        }
        else {
            Write-Warning "Could not clear the uv cache automatically. Remove .uv-cache manually if needed."
        }
    }

    # Ask about a desktop shortcut during initial installation only.
    if (-not $Update) {
        $CreateShortcut = $false
        $ValidShortcutAnswer = $false

        while (-not $ValidShortcutAnswer) {
            $ShortcutAnswer = Read-Host "Create a TaikoLab desktop shortcut? (Y/N)"

            if ($ShortcutAnswer.Trim() -match '^(y|yes)$') {
                $CreateShortcut = $true
                $ValidShortcutAnswer = $true
            }
            elseif ($ShortcutAnswer.Trim() -match '^(n|no)$') {
                $ValidShortcutAnswer = $true
            }
            else {
                Write-Host "Please enter Y or N." -ForegroundColor Yellow
            }
        }

        if ($CreateShortcut) {
            $ShortcutScript = Join-Path $Root "scripts\create_taikolab_shortcut.ps1"
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ShortcutScript

            if ($LASTEXITCODE -ne 0) {
                throw "Could not create the TaikoLab desktop shortcut."
            }
        }
        else {
            Write-Host "Skipping desktop shortcut creation." -ForegroundColor Yellow
        }
    }
    else {
        Write-Host "Skipping desktop shortcut prompt during dependency update." -ForegroundColor DarkGray
    }
    # Launch the embedded desktop Auto Builder.
    if ($Launch) {
        Write-Host ""
        Write-Host "Launching TaikoLab..."

        $Launcher = Join-Path $Root "scripts\run_desktop.ps1"

        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Launcher

        if ($LASTEXITCODE -ne 0) {
            throw "TaikoLab desktop exited with an error."
        }
    }
    else {
        Write-Host "Environment setup completed." -ForegroundColor Green
    }
}
catch {
    Write-Host ""
    Write-Host "SETUP FAILED:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "See deployment-logs\setup.log."
    exit 1
}
finally {
    Stop-Transcript | Out-Null
}