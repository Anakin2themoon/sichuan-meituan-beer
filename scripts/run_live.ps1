param([switch]$Once)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not $Once) {
    Write-Output 'No automatic province loop. Use -Once to execute one queued, guarded food collection task.'
    Write-Output 'Configure a fresh native address and use the collection console/API to enqueue work first.'
    return
}
. ./scripts/use_toolchain.ps1
$env:BEER_MODE='live'
& ./.venv/Scripts/python.exe -m beer_system.cli collection-worker-once
if ($LASTEXITCODE -ne 0) { throw 'Collection stopped; inspect the local report and device gate before continuing' }
