param(
    [string]$Name,
    [ValidateSet('baseline','gpu-auto-trial','gpu-host-trial')][string]$Profile,
    [switch]$Visible,
    [switch]$WaitForBoot,
    [switch]$PlanOnly
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
. ./scripts/use_toolchain.ps1
$config = Get-Content config/emulator_profiles.json -Raw | ConvertFrom-Json
if (-not $Name) { $Name = $config.avd }
if ($Name -notmatch '^[A-Za-z0-9_.-]+$') { throw 'Invalid AVD name' }
if (-not $Profile) { $Profile = $config.default_profile }
$selected = $config.profiles.$Profile
if (-not $selected -or $selected.gpu -notin @('software','auto','host')) { throw 'Invalid GPU profile' }
if ($selected.memory_mb -lt 2048 -or $selected.memory_mb -gt 8192) { throw 'Invalid memory budget' }
if ($selected.cores -lt 1 -or $selected.cores -gt 8) { throw 'Invalid CPU budget' }
if ($config.port -lt 5554 -or $config.port -gt 5682 -or $config.port % 2) { throw 'Invalid emulator port' }
if ($config.boot_timeout_seconds -lt 10 -or $config.boot_timeout_seconds -gt 300) { throw 'Invalid boot timeout' }
if ($config.timezone -ne 'Asia/Shanghai') { throw 'Unexpected collection timezone' }
$serial = "emulator-$($config.port)"
$emulatorArgs = @('-avd', $Name, '-port', [string]$config.port, '-no-snapshot-load', '-no-snapshot-save',
    '-gpu', $selected.gpu, '-memory', [string]$selected.memory_mb, '-cores', [string]$selected.cores, '-no-boot-anim')
if (-not $Visible) { $emulatorArgs += '-no-window' }
if ($PlanOnly) {
    [ordered]@{avd=$Name;profile=$Profile;serial=$serial;arguments=$emulatorArgs;collection_auto_start=$false} | ConvertTo-Json -Depth 5
    return
}
New-Item -ItemType Directory -Force data | Out-Null
$deviceList = & adb.exe devices
if ($LASTEXITCODE -ne 0) { throw 'ADB failed' }
foreach ($line in $deviceList) {
    if ($line -match '^(emulator-\d+)\s+(device|offline)') {
        $foundSerial = $Matches[1]; $foundState = $Matches[2]
        if ($foundState -eq 'offline') { throw "Offline emulator exists: $foundSerial; diagnose before launching another instance" }
        $runningName = & adb.exe -s $foundSerial emu avd name
        if ($runningName -contains $Name) {
            Write-Output "Already running: $foundSerial ($Name); requested profile NOT applied"
            return
        }
        if ($foundSerial -eq $serial) { throw "Port occupied by another AVD: $foundSerial" }
    }
}
if (Test-Path data/emulator.pid) {
    $previousPid = [int](Get-Content data/emulator.pid -Raw)
    $previous = Get-Process -Id $previousPid -ErrorAction SilentlyContinue
    if ($previous -and $previous.ProcessName -match 'emulator|qemu') { throw 'Previous emulator process is still starting; do not launch twice' }
}
$avdNames = & emulator.exe -list-avds
if ($avdNames -notcontains $Name) { throw "AVD does not exist: $Name" }
$logDirectory = Join-Path (Get-Location) ('data/emulator-runs/' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Force $logDirectory | Out-Null
$windowStyle = if ($Visible) { 'Normal' } else { 'Hidden' }
$emulatorProcess = Start-Process -FilePath (Join-Path $env:ANDROID_HOME 'emulator/emulator.exe') -ArgumentList $emulatorArgs -WindowStyle $windowStyle -PassThru -RedirectStandardOutput "$logDirectory/stdout.log" -RedirectStandardError "$logDirectory/stderr.log"
$emulatorProcess.Id | Set-Content data/emulator.pid
$manifest = [ordered]@{started_at=(Get-Date -Format o);avd=$Name;serial=$serial;profile=$Profile;
    requested_gpu=$selected.gpu;memory_mb=$selected.memory_mb;cores=$selected.cores;timezone=$config.timezone;visible=[bool]$Visible;
    pid=$emulatorProcess.Id;log_directory=$logDirectory;arguments=$emulatorArgs;collection_auto_start=$false}
$manifest | ConvertTo-Json -Depth 5 | Set-Content "$logDirectory/launch.json" -Encoding utf8
$manifest | ConvertTo-Json -Depth 5 | Set-Content data/emulator_runtime.json -Encoding utf8
Write-Output "Started AVD $Name; profile=$Profile; serial=$serial; logs=$logDirectory"
if ($WaitForBoot) {
    $deadline = (Get-Date).AddSeconds($config.boot_timeout_seconds)
    do {
        if ($emulatorProcess.HasExited) { throw "Emulator exited; inspect $logDirectory" }
        $boot = & adb.exe -s $serial shell getprop sys.boot_completed 2>$null
        if ($LASTEXITCODE -eq 0 -and "$boot".Trim() -eq '1') {
            & adb.exe -s $serial shell cmd alarm set-timezone $config.timezone
            if ($LASTEXITCODE -ne 0) { throw 'Boot completed but timezone configuration failed' }
            $actualTimezone = & adb.exe -s $serial shell getprop persist.sys.timezone
            if ("$actualTimezone".Trim() -ne $config.timezone) { throw 'Timezone readback mismatch' }
            Write-Output "Boot ready: $serial; timezone=$actualTimezone (Android only; business/login not verified)"
            return
        }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)
    throw "Boot timeout; emulator left intact for diagnosis: $serial"
}

