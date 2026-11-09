$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$stamp=Get-Date -Format 'yyyyMMdd-HHmmss'
$target="data\prices_$stamp.csv"
Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/v1/exports/prices.csv?include_demo=false' -OutFile $target
Write-Host "Exported production-only data: $target"
