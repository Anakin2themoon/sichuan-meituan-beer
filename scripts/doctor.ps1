Set-Location (Split-Path -Parent $PSScriptRoot)
if (Test-Path '../toolchain/manifest.json') { . ./scripts/use_toolchain.ps1 }
if (Test-Path '.venv\Scripts\python.exe') { & .\.venv\Scripts\python.exe -m beer_system.cli doctor --output data/doctor.json }
else { python -m beer_system.cli doctor }
Write-Host 'Ensure AVD is running and adb devices -l lists it. Check Appium driver compatibility with Appium server.'
