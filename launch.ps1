$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "TaikoLab's virtual environment was not found. Run START_TAIKOLAB.bat first."
}

Set-Location -LiteralPath $Root
Write-Host "Starting TaikoLab Server & Opening Auto Chart Builder..." -ForegroundColor Cyan
$Server = Start-Process `
    -FilePath $Python `
    -ArgumentList @("-m", "taikolab.cli", "serve", "--host", "127.0.0.1", "--port", "8000") `
    -WorkingDirectory $Root `
    -PassThru

$Ready = $false
for ($Attempt = 0; $Attempt -lt 50; $Attempt++) {
    if ($Server.HasExited) {
        break
    }

    $Client = New-Object System.Net.Sockets.TcpClient
    try {
        $Client.Connect("127.0.0.1", 8000)
        $Ready = $true
        break
    }
    catch {
        Start-Sleep -Milliseconds 200
    }
    finally {
        $Client.Dispose()
    }
}

if (-not $Ready) {
    if (-not $Server.HasExited) {
        Stop-Process -Id $Server.Id
    }
    throw "TaikoLab server did not start on http://127.0.0.1:8000/. Check the server window for errors."
}

Start-Process "http://127.0.0.1:8000/"
Write-Host "TaikoLab is running at http://127.0.0.1:8000/."
