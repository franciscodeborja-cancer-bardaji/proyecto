# Operacion diaria

Esta aplicacion debe ejecutarse con `USE_MOCK_DATA=false` y un token Atera de solo lectura.
Las sincronizaciones fallidas se guardan como historial, pero no sustituyen los datos reales
ya almacenados por datos mock.

## Primer arranque operativo

1. Crea o actualiza `.env` desde `.env.example`.
2. Ejecuta una sincronizacion manual y revisa que el dashboard indique `Correcto` y `Datos sincronizados`:

```powershell
uv run python -m app.cli sync
```

3. Crea una copia manual y comprueba que aparece un fichero SQLite en `data/backups`:

```powershell
uv run python -m app.cli backup
```

4. Registra la sincronizacion cada dos horas y la copia diaria. Solo se
   ejecutaran mientras el usuario de Windows tenga sesion iniciada:

```powershell
.\scripts\install-maintenance-task.ps1 -BackupTime "07:30"
```

La primera tarea sincroniza a las horas pares (00:00, 02:00, ..., 22:00). La
segunda crea una copia diaria independiente a la hora indicada. Las copias de
mas de 30 dias se eliminan automaticamente. Cambia `BACKUP_DIR`,
`BACKUP_RETENTION_DAYS` o `SYNC_STALE_AFTER_MINUTES` en `.env` si hace falta.
Ambas tareas se registran como ocultas y usan PowerShell no interactivo, por lo
que no deben abrir una ventana de consola durante su ejecucion automatica.

La sincronizacion manual sigue disponible desde el boton `Sincronizar ahora` y
desde consola con `uv run python -m app.cli sync`.

## Reinicios pendientes desde PowerShell

En el mismo equipo donde se ejecuta la aplicacion:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\send-pending-reboot.ps1 -CompanyId "41"
```

El script envia tanto `pending=true` como `pending=false` a
`http://127.0.0.1:8000/internal/reboots`. Para ejecutarlo desde otro equipo,
configura `PENDING_REBOOT_INGEST_TOKEN` en la aplicacion y facilita el mismo
secreto mediante el parametro `-Token`. El endpoint valida que la empresa
exista antes de escribir en SQLite. Para conexiones remotas usa HTTPS o una red
privada; no envies el token por Internet mediante HTTP sin cifrar.

## Comprobacion diaria

1. Abre el dashboard y revisa el bloque `Estado de sincronizacion`.
2. Si el ultimo intento falla, consulta el detalle mostrado y `Exportaciones > Historial de sincronizaciones CSV`.
3. No tomes decisiones con el estado `Datos requieren sincronizacion`; ejecuta la sincronizacion
   de nuevo y corrige antes la causa del error.

## Validacion durante siete dias

El objetivo es validar el mapeo, no modificar alertas desde la aplicacion.

1. El dia 1, descarga `Resumen de empresas CSV`, `Alertas CSV` y `Alertas agrupadas CSV` tras
   una sincronizacion real.
2. Cada dia compara en Atera tres empresas, rotando hasta cubrir las nueve: numero de equipos,
   alertas abiertas, severidad y parches pendientes.
3. Para cada empresa, contrasta al menos un equipo con alertas y un equipo sin alertas. Anota
   diferencias con la fecha, empresa, equipo, titulo exacto de Atera y valor esperado.
4. Clasifica cada diferencia como datos de Atera no expuestos, mapeo incorrecto o regla de
   prioridad discutible. Solo las dos ultimas categorias justifican un cambio de codigo.
5. Al dia 7, agrupa las diferencias repetidas y ajusta una regla cada vez, con un caso de prueba
   que reproduzca el dato real anonimizado.

No registres tokens, nombres de usuario ni informacion sensible en el informe de validacion.
