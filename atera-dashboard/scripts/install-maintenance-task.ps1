param(
    [string]$TaskName = "Atera Dashboard - Mantenimiento diario",
    [string]$Time = "07:30"
)

$ErrorActionPreference = "Stop"
try {
    $runAt = [datetime]::Today.Add([timespan]::Parse($Time))
} catch {
    throw "Time debe tener formato HH:mm, por ejemplo 07:30."
}

$scriptPath = Join-Path $PSScriptRoot "run-maintenance.ps1"
$arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$scriptPath`""
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments
$trigger = New-ScheduledTaskTrigger -Daily -At $runAt
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Output "Tarea registrada: $TaskName a las $($runAt.ToString('HH:mm'))."
