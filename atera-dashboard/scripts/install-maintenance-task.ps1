param(
    [string]$SyncTaskName = "Atera Dashboard - Sincronizacion cada 2 horas",
    [string]$BackupTaskName = "Atera Dashboard - Copia diaria",
    [string]$BackupTime = "07:30"
)

$ErrorActionPreference = "Stop"
try {
    $backupAt = [datetime]::Today.Add([timespan]::Parse($BackupTime))
} catch {
    throw "BackupTime debe tener formato HH:mm, por ejemplo 07:30."
}

$syncScriptPath = Join-Path $PSScriptRoot "run-sync.ps1"
$backupScriptPath = Join-Path $PSScriptRoot "run-backup.ps1"
$syncArguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$syncScriptPath`""
$backupArguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$backupScriptPath`""
$syncAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $syncArguments
$backupAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $backupArguments
$syncTriggers = 0..11 | ForEach-Object {
    New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours($_ * 2))
}
$backupTrigger = New-ScheduledTaskTrigger -Daily -At $backupAt
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -Hidden

Register-ScheduledTask -TaskName $SyncTaskName -Action $syncAction -Trigger $syncTriggers -Principal $principal -Settings $settings -Force | Out-Null
Register-ScheduledTask -TaskName $BackupTaskName -Action $backupAction -Trigger $backupTrigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Output "Tarea registrada: $SyncTaskName (00:00, 02:00, ..., 22:00)."
Write-Output "Tarea registrada: $BackupTaskName a las $($backupAt.ToString('HH:mm'))."
