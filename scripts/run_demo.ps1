$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path '.venv\Scripts\python.exe')) { throw 'Run scripts/setup_windows.ps1 first' }
$env:BEER_MODE='demo'
& .\.venv\Scripts\python.exe -m beer_system.cli seed-demo
if ($LASTEXITCODE -ne 0) { throw 'Demo seed failed' }
if (-not $env:BEER_PORT) { $env:BEER_PORT='8000' }
Write-Host "WebUI: http://127.0.0.1:$env:BEER_PORT  (Ctrl+C to stop)" -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m beer_system.cli serve
if ($LASTEXITCODE -ne 0) { throw 'Demo server failed; check BEER_PORT' }
