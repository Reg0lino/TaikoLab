$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Pythonw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Desktop = [Environment]::GetFolderPath("DesktopDirectory")

foreach ($RequiredPath in @($Pythonw)) {
    if (-not (Test-Path -LiteralPath $RequiredPath -PathType Leaf)) {
        throw "Cannot create TaikoLab shortcut; required file is missing: $RequiredPath"
    }
}

if ([string]::IsNullOrWhiteSpace($Desktop)) {
    throw "Could not locate the current user's Desktop folder."
}

$ShortcutPath = Join-Path $Desktop "TaikoLab.lnk"
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Pythonw
$Shortcut.Arguments = "-m taikolab.ui.desktop"
$Shortcut.WorkingDirectory = $Root
$Shortcut.Description = "TaikoLab Auto Builder"
$Shortcut.Save()

Write-Host "Created or refreshed desktop shortcut: $ShortcutPath" -ForegroundColor Green

$LegacyShortcutPath = Join-Path $Desktop "TaikoLab Wizard.lnk"
if (Test-Path -LiteralPath $LegacyShortcutPath -PathType Leaf) {
    $LegacyShortcut = $Shell.CreateShortcut($LegacyShortcutPath)
    $TargetsLegacyWizard = $LegacyShortcut.TargetPath -like "*\pythonw.exe" -and
        $LegacyShortcut.Arguments -eq "-m taikolab.ui.wizard"
    $IsDuplicateAutoBuilder = $LegacyShortcut.TargetPath -like "*\pythonw.exe" -and
        $LegacyShortcut.Arguments -eq "-m taikolab.ui.desktop"
    if ($TargetsLegacyWizard -or $IsDuplicateAutoBuilder) {
        Remove-Item -LiteralPath $LegacyShortcutPath -Force
        Write-Host "Removed the obsolete or duplicate shortcut: $LegacyShortcutPath" -ForegroundColor Yellow
    }
}
