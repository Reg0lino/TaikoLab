param(
    [string]$DesktopPath
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $Root "run_app.bat"
$Icon = Join-Path $Root "src\taikolab\ui\static\assets\icon.ico"

if (-not (Test-Path -LiteralPath $Launcher -PathType Leaf)) {
    throw "TaikoLab launcher not found: $Launcher"
}

if ([string]::IsNullOrWhiteSpace($DesktopPath)) {
    $Desktop = [Environment]::GetFolderPath("DesktopDirectory")
}
else {
    if (-not (Test-Path -LiteralPath $DesktopPath -PathType Container)) {
        throw "Desktop test directory does not exist: $DesktopPath"
    }
    $Desktop = (Resolve-Path -LiteralPath $DesktopPath).Path
}

if ([string]::IsNullOrWhiteSpace($Desktop) -or
    -not (Test-Path -LiteralPath $Desktop -PathType Container)) {
    throw "Could not locate the Windows Desktop folder."
}

$ShortcutFile = Join-Path $Desktop "TaikoLab.lnk"

# Never silently overwrite an existing desktop shortcut.
if (Test-Path -LiteralPath $ShortcutFile -PathType Leaf) {
    while ($true) {
        $Answer = Read-Host "A TaikoLab shortcut already exists. Replace it? (Y/N)"

        if ($Answer.Trim() -match '^(y|yes)$') {
            break
        }
        elseif ($Answer.Trim() -match '^(n|no)$') {
            Write-Host "Existing shortcut left unchanged." -ForegroundColor Yellow
            return
        }
        else {
            Write-Host "Please enter Y or N." -ForegroundColor Yellow
        }
    }
}

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutFile)

$Shortcut.TargetPath = $Launcher
$Shortcut.Arguments = ""
$Shortcut.WorkingDirectory = $Root
$Shortcut.Description = "TaikoLab Auto Builder"

if (Test-Path -LiteralPath $Icon -PathType Leaf) {
    $Shortcut.IconLocation = "$Icon,0"
}

$Shortcut.Save()

Write-Host "Created desktop shortcut: $ShortcutFile" -ForegroundColor Green
Write-Host "Target: $Launcher"
