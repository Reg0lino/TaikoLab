param()

$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Branch = "master"
$ArchiveUri = "https://github.com/Reg0lino/TaikoLab/archive/refs/heads/$Branch.zip"
$TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("TaikoLab-Update-" + [guid]::NewGuid())
$ArchivePath = Join-Path $TempRoot "TaikoLab.zip"
$ExtractPath = Join-Path $TempRoot "source"

if ((Test-Path (Join-Path $Root ".venv")) -and -not (Test-Path (Join-Path $Root ".taikolab-managed-venv"))) {
    throw "The existing .venv is not marked as TaikoLab-managed. Update stopped without changing files."
}

New-Item -ItemType Directory -Path $ExtractPath -Force | Out-Null

try {
    Write-Host "Downloading TaikoLab branch '$Branch'..."
    Invoke-WebRequest -Uri $ArchiveUri -OutFile $ArchivePath -UseBasicParsing
    Expand-Archive -LiteralPath $ArchivePath -DestinationPath $ExtractPath

    $SourceRoot = Get-ChildItem -LiteralPath $ExtractPath -Directory | Select-Object -First 1
    if (-not $SourceRoot) {
        throw "The downloaded TaikoLab archive did not contain a source folder."
    }

    foreach ($Required in @(
        "pyproject.toml",
        "requirements.txt",
        "requirements-ml.txt",
        "START_TAIKOLAB.bat",
        "scripts\setup_deployment.ps1",
        "scripts\run_desktop.ps1",
        "scripts\create_taikolab_shortcut.ps1",
        "deployment\cpu-constraints.txt",
        "deployment\gpu-constraints.txt"
    )) {
        if (-not (Test-Path -LiteralPath (Join-Path $SourceRoot.FullName $Required) -PathType Leaf)) {
            throw "Downloaded update is missing required file: $Required"
        }
    }

    Write-Host "Updating TaikoLab files while preserving local songs, settings, and environments..."
    $RoboArgs = @(
        $SourceRoot.FullName,
        $Root,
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
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".tox",
        "__pycache__",
        "build",
        "dist",
        "/XF",
        "UPDATE_TAIKOLAB.bat",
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
        "githubcopilotmem.md",
        "/NFL",
        "/NDL",
        "/NP"
    )
    & robocopy @RoboArgs
    if ($LASTEXITCODE -ge 8) {
        throw "TaikoLab file update failed with Robocopy exit code $LASTEXITCODE."
    }

    Write-Host "Updating Python dependencies..."
    & powershell.exe -NoProfile -ExecutionPolicy Bypass `
        -File (Join-Path $Root "scripts\setup_deployment.ps1") -Update
    if ($LASTEXITCODE -ne 0) {
        throw "Dependency update failed. Review deployment-logs\setup.log."
    }

    Write-Host "TaikoLab update completed. Run START_TAIKOLAB.bat to launch." -ForegroundColor Green
}
finally {
    if (Test-Path -LiteralPath $TempRoot -PathType Container) {
        Remove-Item -LiteralPath $TempRoot -Recurse -Force
    }
}
