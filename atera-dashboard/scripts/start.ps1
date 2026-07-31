param([Parameter(ValueFromRemainingArguments = $true)][string[]]$UvicornArguments)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "runtime.ps1")
Set-Location -LiteralPath $projectRoot

try {
    $pythonPath = Get-AteraRuntimePython -ProjectRoot $projectRoot
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path -LiteralPath (Join-Path $projectRoot ".env"))) {
    Write-Host "AVISO: no existe .env; se usaran los valores por defecto." -ForegroundColor Yellow
}

$arguments = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000")
if ($UvicornArguments) {
    $arguments += $UvicornArguments
}

Write-Host "Atera Dashboard disponible en http://127.0.0.1:8000"
Write-Host "Para detenerlo, pulsa Ctrl+C en esta ventana."
Write-Host ""
& $pythonPath @arguments
exit $LASTEXITCODE
