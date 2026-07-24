# Base de Datos y Modelos

Este documento detalla la estructura de la base de datos utilizada en el Atera Dashboard MVP, así como su gestión mediante SQLAlchemy.

## Configuración y Conexión (`app/db.py`)

La aplicación utiliza **SQLAlchemy** 2.0+ como ORM (Object-Relational Mapper) y, por defecto, se conecta a una base de datos **SQLite** local.

*   **Archivo físico**: Se crea automáticamente en `data/atera_dashboard.sqlite` en la raíz del proyecto (gestionado por la variable de entorno `DATABASE_URL`).
*   **Inicialización**: La función `init_db()` se llama al arrancar la aplicación (`main.py`) para asegurar que todas las tablas existan llamando a `Base.metadata.create_all()`.
*   **Inyección de dependencias**: La función `get_db()` provee una sesión (`Session`) para las peticiones de FastAPI (yield-based).

## Esquema y Modelos (`app/models/__init__.py`)

El esquema de datos está diseñado para ser un almacén local rápido de los datos obtenidos desde Atera.

### 1. Modelo `CompanyModel` (`companies`)
Almacena la información de los clientes (empresas).
*   `id`: String. ID de la empresa en Atera (ej. "122").
*   `name`: Nombre de la empresa.
*   `status`: Estado general calculado ("correcto", "alerta", etc.).
*   `priority_score`: Puntuación numérica que indica la urgencia/criticidad de la empresa.
*   `last_sync_at`: Cuándo fue la última vez que se sincronizó desde Atera.

### 2. Modelo `DeviceModel` (`devices`)
Almacena la información de los equipos o agentes monitoreados por Atera.
*   `id`: ID del dispositivo en Atera.
*   `company_id`: Clave foránea a `companies.id`.
*   `name`: Nombre del equipo en la red (hostname).
*   `device_type`: Tipo de dispositivo (ej. Servidor, Estación de trabajo).
*   `os`, `ip`, `last_seen`: Datos básicos de red y sistema.
*   `is_server`: Booleano, de vital importancia para el cálculo de prioridades (los servidores tienen mayor peso).
*   `pending_patches`: Número de parches faltantes.
*   `pending_reboot`: Indica si el equipo requiere un reinicio.

### 3. Modelo `AlertModel` (`alerts`)
Almacena las alertas disparadas en los equipos.
*   `id`: ID interno único generado para la alerta.
*   `external_id`: ID original de la alerta en Atera.
*   `company_id`, `company_name`: Relación y nombre redundante para consultas rápidas.
*   `device_id`, `device_name`: Relación y nombre del equipo afectado.
*   `alert_type`: El tipo o categoría de la alerta (ej. "CPU Usage", "Disk Space").
*   `title`: Mensaje o descripción de la alerta.
*   `severity`: Gravedad de la alerta ("Critical", "Warning", etc.).
*   `status`: Estado de la alerta ("Open", "Resolved").
*   `created_at_atera`: Momento de creación reportado por Atera.
*   `resolved_at_atera`: Momento de resolución reportado por Atera o, cuando la
    API solo devuelve alertas abiertas, primera sincronización correcta en la
    que la alerta dejó de aparecer. En este último caso es una aproximación.
*   `first_seen_at`, `last_seen_at`: Tiempos de registro locales en nuestra base de datos.
*   `raw_json`: Guarda la respuesta cruda de la API de Atera en formato JSON para posible depuración futura.

Las alertas no se eliminan cuando dejan de estar abiertas. Tras cada
sincronización real correcta se conservan como histórico y pasan a estado
`resolved`. Un fallo de Atera o una carga de datos mock nunca resuelve alertas
reales.

### 4. Modelo `DeviceDailySnapshotModel` (`device_daily_snapshots`)

Guarda una única fotografía por equipo y día tras una sincronización real
correcta. Incluye estado, última conexión, último reinicio, parches pendientes,
sistema operativo, versión, build, procesador y memoria. Las sincronizaciones
posteriores del mismo día actualizan esa fotografía en lugar de duplicarla.

### 5. Modelo `DevicePatchModel` (`device_patches`)

Conserva el ciclo de vida de cada parche observado por equipo: nombre, KB,
clasificación, estado indicado por Atera, primera y última detección y momento
en el que dejó de aparecer. La ausencia se registra como `is_active=false`; no
se interpreta automáticamente como instalación completada.

### 6. Modelo `PendingRebootEventModel` (`pending_reboot_events`)

Registra el ultimo estado diario enviado por PowerShell para cada empresa y
equipo. Conserva `detected_at`, el indicador `pending`, las observaciones y la
fuente. La restriccion unica por empresa, equipo y dia hace que ejecuciones
repetidas actualicen el registro en vez de duplicarlo.

### 7. Modelo `SyncRunModel` (`sync_runs`)
Almacena el historial de las sincronizaciones ejecutadas. Es un log para saber qué pasó y cuándo.
*   `id`: Autoincremental.
*   `source`: Origen de la sincronización (ej. "Atera API").
*   `started_at`, `finished_at`: Control de tiempos.
*   `success`: Indica si la sincronización terminó con éxito o falló.
*   `customers_count`, `devices_count`, `alerts_count`: Métricas de la cantidad de registros procesados.
*   `error_message`: Si `success` es `False`, contiene la traza o mensaje del error.

### 8. Modelo `MonthlyReportModel` (`monthly_reports`)

Guarda un unico borrador por empresa, ano y mes. Conserva los campos manuales
del informe comun: tecnico responsable, visitas y actuaciones, observaciones y
conclusiones. Los indicadores automaticos no se duplican en esta tabla; se
calculan desde las alertas, parches y fotografias diarias del periodo.

### 9. Modelo `MonthlyReportContentModel` (`monthly_report_contents`)

Complementa al informe mensual con la seleccion realizada por el tecnico y el
contenido congelado al cerrar el mes.

* `report_id`: relacion uno a uno con `monthly_reports`.
* `selection_json`: identificadores de incidencias agrupadas, parches y equipos
  elegidos, clasificaciones, estados y fechas confirmadas de parches aplicados,
  y reinicios introducidos por el tecnico mientras el informe sigue en borrador.
* `frozen_data_json`: copia completa de los datos seleccionados y de los campos
  manuales en el momento del cierre.
* `closed_at`: fecha y hora del cierre.

Un informe cerrado se lee siempre desde `frozen_data_json`. Las sincronizaciones
posteriores pueden actualizar el historico general, pero no cambian esa version.
La accion de reabrir devuelve el informe a borrador y elimina la instantanea
cerrada para permitir incorporar datos nuevos y cerrar otra version del mismo
periodo. Los Word descargados previamente no se modifican.

## Consideraciones Adicionales

*   **Zonas horarias**: Todos los campos de fecha y hora (`DateTime`) utilizan la zona horaria UTC (`timezone=True`) y se inicializan con `datetime.now(UTC)`.
*   **Índices**: Se ha definido un índice compuesto explícito en la tabla `alerts`: `Index("ix_alerts_company_device_type", AlertModel.company_id, AlertModel.device_name, AlertModel.alert_type)`. Este índice optimiza considerablemente las consultas de agrupación de alertas que se muestran en el dashboard y detalle de empresas.
*   **Persistencia**: El archivo SQLite no se destruye entre reinicios. Si necesitas empezar de cero durante el desarrollo local, simplemente detén el servidor, elimina `data/atera_dashboard.sqlite` y reinicia. La base se recreará en blanco.
