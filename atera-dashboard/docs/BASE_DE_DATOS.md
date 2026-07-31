# Base de datos

## Conexión y ciclo de vida

Por defecto SQLAlchemy abre `data/atera_dashboard.sqlite`. `app/db.py` resuelve una URL `sqlite:///./...` desde la raíz `atera-dashboard`, crea el directorio padre y configura `check_same_thread=False`. Cada petición obtiene una sesión mediante `get_db()` y la cierra al terminar.

`init_db()` se ejecuta durante el lifespan de FastAPI y antes de los comandos CLI. Importa `app.models` y llama a `Base.metadata.create_all()`. Esto solo crea objetos ausentes: no renombra, elimina ni añade columnas a una tabla existente. No hay Alembic.

## Tablas

| Tabla/modelo | Clave e identidad | Contenido y ciclo de vida |
|---|---|---|
| `companies` / `CompanyModel` | `id` externo | Nombre, estado, puntuación y última sincronización. |
| `devices` / `DeviceModel` | `id` externo | Empresa, equipo, SO, IP, conexión, tipo, parches y reinicio actual. |
| `alerts` / `AlertModel` | ID interno determinista; `external_id` indexado | Identidad externa, empresa/equipo, título, severidad, estado, fechas Atera/locales y `raw_json`. Se conserva al resolverse. |
| `device_daily_snapshots` / `DeviceDailySnapshotModel` | entero; único `(device_id, snapshot_date)` | Una fotografía real por equipo/día con estado, reinicio, parches y hardware. Se actualiza si hay otra sync ese día. |
| `device_patches` / `DevicePatchModel` | ID determinista por equipo/parche | Nombre, KB, clase, estado del proveedor y primera/última observación. `is_active=false` significa que dejó de reportarse, no que se instaló. |
| `pending_reboot_events` / `PendingRebootEventModel` | entero; único `(company_id, device_name, detected_on)` | Último estado diario recibido, observaciones, fuente y recepción. |
| `sync_runs` / `SyncRunModel` | entero autoincremental | Origen, inicio/fin, éxito, contadores y error seguro. |
| `monthly_reports` / `MonthlyReportModel` | entero; único `(company_id, report_year, report_month)` | Estado `draft/closed`, responsable y textos manuales. |
| `monthly_report_contents` / `MonthlyReportContentModel` | `report_id` uno a uno | `selection_json`, instantánea `frozen_data_json` y fecha de cierre. |

Las claves foráneas enlazan empresas, equipos e informes. El modelo declara índices para agrupación de alertas, fotografías por empresa/fecha, parches activos y reinicios por empresa/fecha. SQLAlchemy no define relaciones ORM; las consultas usan IDs y selects explícitos.

## Semántica histórica

- Una sincronización real correcta actualiza abiertos/resueltos y puede marcar como resuelta una alerta que desaparece. Si Atera proporciona fecha de archivo se conserva; en caso contrario la reconciliación es una aproximación temporal.
- Un fallo externo o una carga mock nunca resuelve alertas reales ni crea fotografías operativas.
- Si falla la consulta de parches de un equipo, sus parches anteriores no se marcan ausentes.
- `Machine Status Unknown` se conserva para histórico, pero se filtra en dashboard, detalle e informe.
- Un informe cerrado se lee desde `frozen_data_json`; no se reconstruye con el estado vivo. Reabrir elimina esa instantánea para crear una versión nueva.

`raw_json` puede contener información sensible del proveedor. No debe exportarse ni copiarse a logs o fixtures sin anonimización.

## Cambios de esquema

Para cualquier cambio en una base que deba conservar histórico:

1. detén procesos de escritura y crea/verifica una copia;
2. documenta esquema origen, destino, transformación y reversión;
3. implementa una migración idempotente sobre una copia de prueba;
4. comprueba recuentos, restricciones, rutas e informes antes y después;
5. despliega una sola vez y conserva la copia hasta validar operación.

Borrar `data/atera_dashboard.sqlite` solo es aceptable para una base local descartable. Añadir una columna al modelo y reiniciar no migra la tabla existente.

## Copias y restauración

`python -m app.cli backup` llama a `sqlite3.Connection.backup()`, que produce una copia consistente incluso con la aplicación abierta. No copies el archivo SQLite activo con una operación de archivos como mecanismo habitual. La retención elimina únicamente `atera_dashboard_*.sqlite` antiguos en `BACKUP_DIR`.

Para verificar una copia, ábrela con SQLite en un entorno aislado y ejecuta al menos `PRAGMA integrity_check;`, recuentos de tablas críticas y una lectura de informe cerrado. Para restaurar, detén servidor y tareas, conserva el archivo actual y coloca una copia verificada en la ruta de `DATABASE_URL`.

## Evolución

SQLite encaja con una instancia y baja concurrencia. Antes de múltiples procesos, alta escritura o acceso en red, migra a una base servidor con transacciones y backups administrados. El servicio de backup actual rechaza motores que no sean SQLite en disco y tendrá que sustituirse junto con esa migración.
