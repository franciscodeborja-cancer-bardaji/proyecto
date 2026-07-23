$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
Set-Location $projectRoot

if (Test-Path -LiteralPath $pythonPath) {
    & $pythonPath -m app.cli sync
} else {
    & uv run python -m app.cli sync
}

exit $LASTEXITCODE
