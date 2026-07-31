$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "runtime.ps1")
$pythonPath = Get-AteraRuntimePython -ProjectRoot $projectRoot
Set-Location $projectRoot

& $pythonPath -m app.cli backup

exit $LASTEXITCODE
