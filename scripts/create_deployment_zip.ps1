param(
    [string]$OutputPath,
    [ValidateSet("Standard", "ML")]
    [string]$Edition = "Standard"
)

$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Parent = Split-Path $Root -Parent

if ([string]::IsNullOrWhiteSpace($OutputPath)) {
    $Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $OutputPath = Join-Path $Parent "TaikoLab-$Edition-Deployment-$Stamp.zip"
}
else {
    $OutputPath = [System.IO.Path]::GetFullPath($OutputPath)
    if ([System.IO.Path]::GetExtension($OutputPath) -ne ".zip") {
        $OutputPath += ".zip"
    }
}

if (Test-Path -LiteralPath $OutputPath) {
    throw "Refusing to overwrite an existing archive: $OutputPath"
}

$OutputDirectory = Split-Path $OutputPath -Parent
if (-not (Test-Path -LiteralPath $OutputDirectory -PathType Container)) {
    throw "Archive output directory does not exist: $OutputDirectory"
}

$Stage = Join-Path ([System.IO.Path]::GetTempPath()) ("TaikoLab-Deployment-" + [guid]::NewGuid())
$ArchiveCreated = $false

try {
    New-Item -ItemType Directory -Path $Stage | Out-Null

    $RoboArgs = @(
        $Root,
        $Stage,
        "/E",
        "/COPY:DAT",
        "/DCOPY:DAT",
        "/R:2",
        "/W:2",
        "/XJ",
        "/XD",
        ".git",
        ".venv",
        "venv",
        "env",
        ".vscode",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".tox",
        "__pycache__",
        "build",
        "dist",
        "*.egg-info",
        "workspace",
        "incoming_midi",
        ".taikolab_patch_backup",
        "deployment-backups",
        "staging-for-delete",
        ".tools",
        ".python",
        ".uv-cache",
        "deployment-logs",
        "dev_notes",
        "_patch_backups",
        "logs",
        "/XF",
        "Apply_*.ps1",
        "Fix_*.ps1",
        "Prepare_*.ps1",
        "*.pyc",
        "*.pyo",
        "*.log",
        "*.tmp",
        "*.bak",
        ".env",
        ".env.*",
        "wizard_settings.json",
        "source_library_roots.json",
        "source_browse_folders.json",
        "songs_to_download.txt",
        "HANDOVER.md",
        "githubcopilotmem.md",
        "releasedraft1.txt",
        "README2.md",
        "TODO.md",
        "handover12-6.md",
        "mario.png",
        ".taikolab-managed-venv",
        ".taikolab-edition",
        "run_ui.ps1",
        "run_wizard.ps1",
        "Thumbs.db",
        ".DS_Store",
        "/NFL",
        "/NDL",
        "/NP"
    )

    Write-Host "Copying current TaikoLab source into a clean staging folder..."
    & robocopy @RoboArgs
    $CopyExitCode = $LASTEXITCODE
    if ($CopyExitCode -ge 8) {
        throw "Robocopy failed with exit code $CopyExitCode."
    }

    # The installer reads this marker so a fresh Standard or ML package starts
    # with the correct dependency profile without requiring manual arguments.
    Set-Content -LiteralPath (Join-Path $Stage ".taikolab-edition") -Value $Edition -Encoding ASCII

    # Exclude root-only development scripts from .gitignore.
    Get-ChildItem -LiteralPath $Stage -File -Filter "_*.py" -ErrorAction SilentlyContinue |
        Remove-Item -Force
    $RequiredFiles = @(
        "pyproject.toml",
        "README.md",
        ".taikolab-edition",
        "requirements.txt",
        "requirements-ml.txt",
        "START_TAIKOLAB.bat",
        "UPDATE_TAIKOLAB.bat",
        "run_app.bat",
        "scripts\setup_deployment.ps1",
        "scripts\update_deployment.ps1",
        "scripts\run_desktop.ps1",
        "launch.ps1",
        "scripts\create_taikolab_shortcut.ps1",
        "deployment\cpu-constraints.txt",
        "deployment\gpu-constraints.txt",
        "deployment\check_env.ps1",
        "src\taikolab\ui\static\assets\icon.ico"
    )

    $EnvExampleSource = Join-Path $Root ".env.example"
    if (Test-Path -LiteralPath $EnvExampleSource -PathType Leaf) {
        Copy-Item -LiteralPath $EnvExampleSource `
            -Destination (Join-Path $Stage ".env.example") -Force
        $RequiredFiles += ".env.example"
        Write-Host "Included .env.example template."
    }

    foreach ($RelativePath in $RequiredFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $Stage $RelativePath) -PathType Leaf)) {
            throw "Required deployment file is missing: $RelativePath"
        }
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $Stage,
        $OutputPath,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $false
    )
    $ArchiveCreated = $true

    $Zip = [System.IO.Compression.ZipFile]::OpenRead($OutputPath)
    try {
        $Entries = @($Zip.Entries | ForEach-Object { $_.FullName.Replace("\", "/") })
        foreach ($RelativePath in $RequiredFiles) {
            $ZipPath = $RelativePath.Replace("\", "/")
            if ($Entries -notcontains $ZipPath) {
                throw "Archive is missing required file: $ZipPath"
            }
        }
        $PackagedEdition = (Get-Content -LiteralPath (Join-Path $Stage ".taikolab-edition") -Raw).Trim()
        if ($PackagedEdition -ne $Edition) {
            throw "Archive edition marker mismatch. Expected $Edition, found $PackagedEdition."
        }

        $ForbiddenPatterns = @(
            '(^|/)\.git(/|$)',
            '(^|/)\.venv(/|$)',
            '(^|/)workspace(/|$)',
            '(^|/)incoming_midi(/|$)',
            '(^|/)\.taikolab_patch_backup(/|$)',
            '(^|/)deployment-backups(/|$)',
            '(^|/)deployment-logs(/|$)',
            '(^|/)staging-for-delete(/|$)',
            '(^|/)\.env$',
            '(^|/)\.env\.(?!example$)[^/]+$',
            '(^|/)(releasedraft1\.txt|README2\.md)$',
            '(^|/)TODO\.md$',
            '(^|/)handover12-6\.md$',
            '(^|/)mario\.png$',
            '(^|/)\.taikolab-managed-venv$',

            '(^|/)(run_ui|run_wizard)\.ps1$',
            '(^|/)Thumbs\.db$',
            '(^|/)\.DS_Store$',
            '(^|/)(Apply_|Fix_|Prepare_)[^/]*\.ps1$',
            '^_[^/]+\.py$',
            '(^|/)[^/]+\.egg-info(/|$)',
            '(^|/)(githubcopilotmem\.md|songs_to_download\.txt|HANDOVER\.md)$'
        )
        foreach ($Entry in $Entries) {
            foreach ($Pattern in $ForbiddenPatterns) {
                if ($Entry -match $Pattern) {
                    throw "Archive unexpectedly contains excluded local data: $Entry"
                }
            }
        }
    }
    finally {
        $Zip.Dispose()
    }

    $Archive = Get-Item -LiteralPath $OutputPath
    Write-Host ""
    Write-Host "$Edition deployment archive created and verified:" -ForegroundColor Green
    Write-Host $Archive.FullName
    Write-Host ("Size: {0:N1} MB; files: {1}" -f ($Archive.Length / 1MB), $Entries.Count)
    Write-Host "Extract it on the target PC and run START_TAIKOLAB.bat."
    Write-Host "For future app and dependency updates, run UPDATE_TAIKOLAB.bat."
}
catch {
    if ($ArchiveCreated -and (Test-Path -LiteralPath $OutputPath)) {
        Remove-Item -LiteralPath $OutputPath -Force
    }
    throw
}
finally {
    if (Test-Path -LiteralPath $Stage -PathType Container) {
        Remove-Item -LiteralPath $Stage -Recurse -Force
    }
}
