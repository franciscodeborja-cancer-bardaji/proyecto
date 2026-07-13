param(
    [switch]$SkipBackup
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

& uv run python -m app.cli sync
$syncExitCode = $LASTEXITCODE

if (-not $SkipBackup) {
    & uv run python -m app.cli backup
    $backupExitCode = $LASTEXITCODE
} else {
    $backupExitCode = 0
}

if ($syncExitCode -ne 0 -or $backupExitCode -ne 0) {
    exit 1
}
