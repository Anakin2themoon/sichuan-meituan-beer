# Dot-source this file: . ./scripts/use_toolchain.ps1
$toolchainRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../toolchain'))
$manifestPath = Join-Path $toolchainRoot 'manifest.json'
if (-not (Test-Path -LiteralPath $manifestPath)) { throw 'Run bootstrap_toolchain.py first' }
$toolchainManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$env:JAVA_HOME = $toolchainManifest.java
$env:ANDROID_HOME = $toolchainManifest.sdk
$env:ANDROID_SDK_ROOT = $toolchainManifest.sdk
$env:ANDROID_USER_HOME = Join-Path $toolchainRoot 'android-user'
$env:ANDROID_AVD_HOME = Join-Path $env:ANDROID_USER_HOME 'avd'
$env:APPIUM_HOME = Join-Path $toolchainRoot 'appium-home'
$env:PYTHONUTF8 = '1'
$toolchainPaths = @(
    $toolchainManifest.node,
    (Join-Path $env:JAVA_HOME 'bin'),
    (Join-Path $env:ANDROID_HOME 'cmdline-tools/latest/bin'),
    (Join-Path $env:ANDROID_HOME 'platform-tools'),
    (Join-Path $env:ANDROID_HOME 'emulator'),
    (Join-Path $toolchainRoot 'appium/node_modules/.bin')
)
$env:PATH = ($toolchainPaths -join ';') + ';' + $env:PATH
$deviceRuntimePath = Join-Path (Split-Path -Parent $PSScriptRoot) 'data/device_runtime.json'
if (Test-Path -LiteralPath $deviceRuntimePath) {
    $deviceRuntime = Get-Content -LiteralPath $deviceRuntimePath -Raw | ConvertFrom-Json
    $env:ANDROID_UDID = $deviceRuntime.udid
    $env:FLASH_PACKAGE = $deviceRuntime.package
    $env:FOOD_PACKAGE = $deviceRuntime.package
    $env:FLASH_ACTIVITY = $deviceRuntime.launch_activity
    $env:FOOD_ACTIVITY = $deviceRuntime.launch_activity
}

