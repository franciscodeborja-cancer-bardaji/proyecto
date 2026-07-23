param(
    [switch]$SkipBackup
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

& (Join-Path $PSScriptRoot "run-sync.ps1")
$syncExitCode = $LASTEXITCODE

if (-not $SkipBackup) {
    & (Join-Path $PSScriptRoot "run-backup.ps1")
    $backupExitCode = $LASTEXITCODE
} else {
    $backupExitCode = 0
}

if ($syncExitCode -ne 0 -or $backupExitCode -ne 0) {
    exit 1
}
