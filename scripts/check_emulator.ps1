param([string]$Serial = 'emulator-5554')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
. ./scripts/use_toolchain.ps1
if ($Serial -notmatch '^emulator-\d+$') { throw 'Invalid emulator serial' }
function Read-Adb([string[]]$Arguments) {
    $output = & adb.exe -s $Serial @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) { throw "ADB diagnostic failed: $Arguments" }
    return ($output -join "`n").Trim()
}
$state = Read-Adb @('get-state')
if ($state -ne 'device') { throw "Device not ready: $state" }
$runtime = if (Test-Path data/emulator_runtime.json) { Get-Content data/emulator_runtime.json -Raw | ConvertFrom-Json } else { $null }
$graphics = @()
if ($runtime -and $runtime.serial -eq $Serial) {
    $graphics = @(Get-Content (Join-Path $runtime.log_directory 'stdout.log') | Select-String 'Graphics Adapter |Graphics API Version|WHPX|Boot completed in' | ForEach-Object { $_.Line })
}
$report = [ordered]@{
    observed_at=(Get-Date -Format o);serial=$Serial;device_state=$state;
    boot_completed=(Read-Adb @('shell','getprop','sys.boot_completed'));
    android=(Read-Adb @('shell','getprop','ro.build.version.release'));
    device_time=(Read-Adb @('shell','date','+%Y-%m-%dT%H:%M:%S%z'));
    device_timezone=(Read-Adb @('shell','getprop','persist.sys.timezone'));
    guest_memory=(((Read-Adb @('shell','cat','/proc/meminfo')) -split "`n" | Select-String '^MemTotal:') -join "`n").Trim();
    display_size=(Read-Adb @('shell','wm','size'));display_density=(Read-Adb @('shell','wm','density'));
    app_version=(((Read-Adb @('shell','dumpsys','package','com.sankuai.meituan')) -split "`n" | Select-String 'versionName=') -join "`n").Trim();
    foreground=(((Read-Adb @('shell','dumpsys','activity','activities')) -split "`n" | Select-String 'mResumedActivity:') -join "`n").Trim();
    graphics_log=$graphics;launch_manifest=$runtime;
    business_ui_verified=$false;collection_started=$false
}
New-Item -ItemType Directory -Force data/diagnostics | Out-Null
$path = 'data/diagnostics/emulator-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.json'
$report | ConvertTo-Json -Depth 7 | Set-Content $path -Encoding utf8
$report | ConvertTo-Json -Depth 7
Write-Output "Saved read-only diagnosis: $path"
