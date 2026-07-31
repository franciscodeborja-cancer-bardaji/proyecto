$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "runtime.ps1")
$pythonPath = Get-AteraRuntimePython -ProjectRoot $projectRoot
Set-Location -LiteralPath $projectRoot

& $pythonPath -m unittest discover -s tests
exit $LASTEXITCODE
