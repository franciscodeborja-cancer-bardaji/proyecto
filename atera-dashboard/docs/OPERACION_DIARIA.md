# Operación diaria

En operación configura `USE_MOCK_DATA=false`. La aplicación conserva el último estado real si un intento falla; el fallback simulado puede mantener visible una interfaz vacía, pero nunca debe interpretarse como dato operativo.

## Arranque y parada

Ejecuta `iniciar.bat` y abre <http://127.0.0.1:8000>. La ventana debe permanecer abierta. Para detener de forma ordenada pulsa `Ctrl+C` y espera a que Uvicorn termine. No copies ni reemplaces SQLite mientras otro proceso escribe; usa el comando de backup consistente.

Después de modificar `.env`, reinicia el proceso: la configuración está cacheada durante su vida.

## Comprobación diaria

1. Revisa el bloque de estado de sincronización y la hora del último éxito.
2. Si está desactualizado o el último intento falló, descarga `/exports/sync-runs.csv` y ejecuta `scripts/run-sync.ps1` desde una consola para ver el error.
3. Comprueba que el dashboard no muestra aviso de datos simulados antes de tomar decisiones.
4. Revisa espacio libre en el volumen que contiene `data`, copias e informes.
5. No pegues claves ni payloads reales en incidencias de soporte.

## Sincronización y copia manual

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-sync.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-backup.ps1
```

También existen `scripts/run-sync.ps1`, `run-backup.ps1` y `run-maintenance.ps1`. Leen `.atera-runtime` para usar el último entorno validado por el instalador y conservan fallback a los nombres estándar. Los comandos devuelven código distinto de cero ante error, por lo que pueden monitorizarse.

Las copias usan la API de backup de SQLite y se guardan por defecto en `data/backups/atera_dashboard_AAAAMMDDThhmmssZ.sqlite`. La limpieza solo afecta a ese patrón y respeta `BACKUP_RETENTION_DAYS`. Verifica periódicamente una restauración, no solo la existencia del archivo.

## Tareas programadas de Windows

En PowerShell, con el usuario que operará la aplicación:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-maintenance-task.ps1 -BackupTime "07:30"
```

El script registra una sincronización cada dos horas y una copia diaria. Las tareas son ocultas, no permiten instancias simultáneas y usan inicio de sesión interactivo: solo se ejecutan mientras ese usuario tiene sesión iniciada. Revisa en el Programador de tareas el resultado y la próxima ejecución. El instalador usa `-Force`; volver a ejecutarlo reemplaza tareas con los mismos nombres.

Para cambiar nombres u hora:

```powershell
.\scripts\install-maintenance-task.ps1 `
  -SyncTaskName "Atera - Sync" `
  -BackupTaskName "Atera - Backup" `
  -BackupTime "08:00"
```

La instalación de tareas no arranca el servidor web. Si se necesita disponibilidad continua, configura el proceso mediante un mecanismo supervisado y autenticado; una ventana iniciada manualmente no es un servicio de producción.

## Reinicios pendientes

Desde el mismo equipo del servidor:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\send-pending-reboot.ps1 -CompanyId "41"
```

El script consulta `PendingFileRenameOperations` y envía `pending=true/false` a `/internal/reboots`. En localhost se admite sin token. Para otro equipo configura `PENDING_REBOOT_INGEST_TOKEN` en el servidor y facilita el mismo secreto mediante `-Token` o una variable de entorno. Usa HTTPS o una red privada; el script no cifra HTTP por sí mismo. El endpoint exige que la empresa exista y conserva una fila por empresa, equipo y día.

## Informes mensuales

1. Sincroniza y confirma que los datos no están obsoletos.
2. Selecciona empresa y periodo en `/reports`.
3. Revisa candidatos y campos manuales; AIKIT solo genera un borrador de conclusiones.
4. Guarda y valida. Al cerrar se congela la versión.
5. Descarga y abre el Word, revisando portada, tablas, fechas y conclusiones antes de distribuir.

Si falta la plantilla o el informe no está cerrado, la descarga falla de forma explícita. Conserva los Word distribuidos como versiones documentales independientes.

## Incidencias habituales

| Síntoma | Comprobación | Acción segura |
|---|---|---|
| No arranca | entorno indicado por `.atera-runtime`, tipos de `.env`, puerto 8000 | Ejecutar `instalar.bat`; corregir configuración; identificar el proceso que usa el puerto. |
| Atera 401/403 | estado y permisos de la clave | Rotar/revisar el secreto sin imprimirlo. |
| Datos obsoletos | último `SyncRun`, conectividad y IDs | Ejecutar sync manual y validar una empresa. |
| Copia fallida | existencia de SQLite, destino y permisos | No borrar la base; corregir ruta/permisos y repetir. |
| AIKIT falla | clave, presupuesto, timeout y mensaje seguro | Conservar el borrador y redactar manualmente; no bloquear el informe. |
| Word falla | plantilla y estado cerrado | Restaurar la plantilla/ruta y volver a descargar. |

## Restauración de SQLite

Detén el servidor y las tareas. Conserva la base afectada con otro nombre, copia una copia verificada a la ruta configurada y arranca. Comprueba dashboard, último histórico e informe conocido antes de reactivar tareas. Una restauración reemplaza el estado posterior a la copia; debe autorizarla el propietario de los datos.
