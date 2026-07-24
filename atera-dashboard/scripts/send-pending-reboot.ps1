param(
    [Parameter(Mandatory = $true)]
    [string]$CompanyId,
    [string]$DeviceName = $env:COMPUTERNAME,
    [string]$Endpoint = "http://127.0.0.1:8000/internal/reboots",
    [string]$Token = $env:PENDING_REBOOT_INGEST_TOKEN
)

$ErrorActionPreference = "Stop"
$registryPath = "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager"
$registryValue = Get-ItemPropertyValue `
    -LiteralPath $registryPath `
    -Name "PendingFileRenameOperations" `
    -ErrorAction SilentlyContinue
$pending = $null -ne $registryValue -and @($registryValue).Count -gt 0
$payload = @{
    company_id = $CompanyId
    device_name = $DeviceName
    detected_at = [datetime]::UtcNow.ToString("o")
    pending = $pending
    observations = if ($pending) { "Urgente reiniciar" } else { "Sin reinicio pendiente" }
    source = "powershell-registry"
} | ConvertTo-Json

$headers = @{}
if ($Token) {
    $headers["X-Reboot-Ingest-Token"] = $Token
}

$response = Invoke-RestMethod `
    -Uri $Endpoint `
    -Method Post `
    -ContentType "application/json; charset=utf-8" `
    -Headers $headers `
    -Body $payload

Write-Output "Reinicio enviado: $DeviceName / pendiente=$pending / registro=$($response.id)"
