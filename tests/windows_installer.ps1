# Exercise the installed pilot from outside the checkout.
$ErrorActionPreference = 'Stop'
$setup = (Get-Item build/installer/*.exe).FullName
$destination = Join-Path $env:RUNNER_TEMP 'Grazetrace installed'
$installation = Start-Process $setup -ArgumentList "/VERYSILENT /NORESTART /DIR=`"$destination`"" -Wait -PassThru
if ($installation.ExitCode) { throw "Setup exited with $($installation.ExitCode)" }

try {
    python -m grazetrace.fetch
    if ($LASTEXITCODE) { throw 'Reference astronomy and terrain preparation failed' }
    python tests/installed_export.py "$destination/Grazetrace.exe" "$env:RUNNER_TEMP/field-sheet.html"
    if ($LASTEXITCODE) { throw 'Installed field-sheet export failed' }
    # Independent provider check. Always report its outcome beside the offline export.
    $roads = Join-Path $env:RUNNER_TEMP 'overture-test.geojson'
    $worker = Start-Process "$destination/Grazetrace.exe" -ArgumentList "--overture download --bbox=13.16,52.32,13.17,52.33 --type=segment -f geojson -o `"$roads`"" -PassThru
    if (!$worker.WaitForExit(120000)) { $worker.Kill(); $worker.WaitForExit() }
    if ($worker.ExitCode -or !(Test-Path $roads)) {
        Write-Output '::warning::Live Overture acquisition failed. Check the provider and frozen worker before distributing the pilot.'
    }
} finally {
    $uninstall = Start-Process "$destination/unins000.exe" -ArgumentList '/VERYSILENT /NORESTART' -Wait -PassThru
    if ($uninstall.ExitCode) { throw "Uninstall exited with $($uninstall.ExitCode)" }
}
