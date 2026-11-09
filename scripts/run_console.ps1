param([int]$Port=8017)
$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path '.venv/Scripts/python.exe')) { throw 'Run setup_windows.ps1 first' }
if (Test-Path '../toolchain/manifest.json') { . ./scripts/use_toolchain.ps1 }
$env:BEER_MODE='live'
$env:BEER_HOST='127.0.0.1'
$env:BEER_PORT=[string]$Port
& ./.venv/Scripts/python.exe -m beer_system.cli init
if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed' }
Write-Host "Real-source console: http://127.0.0.1:$Port (no automatic App actions)"
& ./.venv/Scripts/python.exe -m beer_system.cli serve
if ($LASTEXITCODE -ne 0) { throw 'Console startup failed; check the port' }

