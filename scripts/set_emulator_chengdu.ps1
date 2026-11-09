# Explicit user-requested emulator startup location; not a delivery confirmation.
param([string]$Serial='emulator-5554')
$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
. ./scripts/use_toolchain.ps1
if ($Serial -notmatch '^emulator-\d+$') { throw 'Only an Android emulator may be configured' }
$emulatorState = & adb.exe -s $Serial get-state
if ($LASTEXITCODE -ne 0 -or $emulatorState -ne 'device') { throw 'Emulator is not online' }
& adb.exe -s $Serial emu geo fix 104.07 30.67 0 8
if ($LASTEXITCODE -ne 0) { throw 'Emulator location command failed' }
$locationReport = [ordered]@{
    city='成都市'; city_code='510100'; longitude='104.07'; latitude='30.67'
    device_id=$Serial; location_kind='emulator_simulated_city_reference'
    configured_at=[DateTimeOffset]::Now.ToString('o'); user_requested=$true
    coordinate_source='https://ungegn.un.org/dashboard/cities/details?id=1953'
    delivery_verified=$false
}
$locationReport | ConvertTo-Json | Set-Content -LiteralPath data/emulator_location.json -Encoding utf8
Write-Output 'Configured Chengdu simulator reference; App address/delivery still requires native readback.'
