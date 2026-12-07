@echo off
setlocal
cd /d "%~dp0"

echo.
echo Updating TaikoLab from the gaming-PC deployment branch...
echo Close TaikoLab before continuing.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update_deployment.ps1"

set "RESULT=%ERRORLEVEL%"

if not "%RESULT%"=="0" (
    echo.
    echo TaikoLab could not be updated.
    echo Review deployment-logs\setup.log or the PowerShell error above.
    pause
)

exit /b %RESULT%
