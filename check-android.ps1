# Run from an extracted Neuro Shield source folder with one Android emulator open.
[CmdletBinding()]
param([string]$DeviceId = "", [switch]$Screenshots)

$ErrorActionPreference = "Stop"
$expected = "DB389F45FD2F412AABC2A422FB130DAD1C9C3AD8FE3B7C5A537390CE96AB581E"
$model = Join-Path $PSScriptRoot "neuro-shield.onnx"
if ((Get-FileHash -LiteralPath $model -Algorithm SHA256).Hash -ne $expected) {
    throw "The bundled Android model has changed. Check the extracted project files."
}
if ($env:ORG_GRADLE_PROJECT_neuroShieldModel) {
    throw "A profiling model override is active. Clear the override before testing the bundled demo."
}
if (-not (Get-Command flutter -ErrorAction SilentlyContinue)) {
    throw "Flutter is missing from PATH. Use a terminal where flutter doctor works."
}
Push-Location -LiteralPath (Join-Path $PSScriptRoot "app")
try {
    $devices = flutter devices --machine
    if ($LASTEXITCODE -ne 0) { throw "Flutter could not list devices. Run flutter doctor -v." }
    $emulators = @(($devices -join [Environment]::NewLine | ConvertFrom-Json) | Where-Object {
        $_.emulator -and $_.targetPlatform -like 'android-*' -and $_.isSupported -and
            (!$DeviceId -or $_.id -eq $DeviceId)
    })
    if ($emulators.Count -ne 1) {
        throw "Start one supported Android emulator in Android Studio. If several are running, select one with -DeviceId emulator-5554 using its ID from flutter devices."
    }
    $target = $emulators[0].id
    Write-Host "Testing the six-record demo on $target"
    flutter pub get --enforce-lockfile
    if ($LASTEXITCODE -ne 0) { throw "Flutter package setup failed." }
    if ($Screenshots) {
        flutter drive --no-pub --driver=test_driver/demo.dart --target=integration_test/offline_demo_test.dart --dart-define=DEMO_SCREENSHOTS=true -d $target
    } else {
        flutter test --no-pub integration_test/offline_demo_test.dart -d $target --reporter expanded
    }
    if ($LASTEXITCODE -ne 0) { throw "Android demo failed. Review the first error above." }
    Write-Host "PASS - Android demo scored six records, flagged 2 and 4, and explained record 2."
} finally {
    Pop-Location
}
