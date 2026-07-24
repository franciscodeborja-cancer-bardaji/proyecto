# Servicios y Lógica de Negocio

La carpeta `app/services/` contiene el "cerebro" del Atera Dashboard. Aquí reside toda la lógica independiente de la base de datos o de las rutas HTTP.

* `reboot_ingest.py`: valida y guarda en SQLite los estados diarios de reinicio
  recibidos desde PowerShell, actualizando de forma idempotente el registro del
  mismo equipo y dia.

## Resumen de Módulos

### `atera_client.py`
Este módulo actúa como el cliente de la API oficial de Atera.
*   Utiliza `httpx` para hacer peticiones HTTP (GET).
*   Se encarga de inyectar las cabeceras de autorización (`ATERA_API_KEY`) definidas en la configuración (`app/config.py`).
*   Implementa una lógica de paginación implícita para obtener listas completas (como `/customers`, `/agents`, y `/alerts`).
*   Solo maneja la extracción de datos crudos (en forma de diccionarios) y lanza errores en caso de respuestas no exitosas.

### `sync_service.py`
El orquestador de la sincronización de datos.
*   Crea una instancia de `AteraClient`.
*   Obtiene empresas (Customers), equipos (Agents) filtrados por los IDs de cliente configurados (`ATERA_CUSTOMER_IDS`), y alertas activas.
*   Mapea los datos crudos a modelos de SQLAlchemy y los guarda en SQLite en transacciones seguras.
*   Conserva como histórico las alertas que desaparecen de una respuesta real
    correcta, marcándolas como resueltas en el momento de la reconciliación.
    Los fallos de Atera y los datos mock no alteran el estado de alertas reales.
*   Guarda una fotografía diaria por equipo y mantiene el ciclo de vida de los
    parches. Si falla la consulta de parches de un equipo, no marca sus parches
    anteriores como desaparecidos.
*   Actualiza el modelo `SyncRunModel` para mantener un registro de si la sincronización tuvo éxito o falló.

### `scoring.py`
Responsable del cálculo de "puntos de dolor" o urgencia (`priority_score`).
*   Analiza equipos para buscar características críticas: si es servidor (`is_server`), si necesita parches (`pending_patches`), o si necesita reinicio.
*   Analiza alertas para asignarles peso dependiendo de su severidad (ej. "Critical", "Warning") y su tipo.
*   El objetivo final es sumar estos puntos a nivel de `Empresa` para que en el Dashboard, las empresas más afectadas o en mayor riesgo aparezcan primero (estado `alerta` vs `correcto`).

### `alert_grouping.py`
Atera genera múltiples alertas que muchas veces son repetitivas (ej. "CPU usage high" 10 veces en un día para el mismo equipo).
*   Este servicio toma una lista plana de alertas y las agrupa por `Empresa` -> `Equipo` -> `Tipo de Alerta`.
*   Cuenta la frecuencia de aparición, y calcula las fechas desde que se vio por primera vez hasta la última vez.
*   Esto limpia la interfaz y permite a los técnicos ver los problemas reales subyacentes.

### `data_provider.py` y `mock_data.py`
Patrón de abstracción crucial del proyecto.
*   `DataProvider` define la interfaz para obtener los datos que la UI necesita (listas de empresas, detalle de una empresa, exportaciones CSV).
*   `DbDataProvider` extrae y formatea esta información consultando la base de datos local SQLite mediante SQLAlchemy.
*   `MockDataProvider` (usando `mock_data.py`) genera datos falsos al vuelo.
*   La lógica decide cuál usar: si hay sincronizaciones previas en SQLite, usa `DbDataProvider`. Si no las hay, e intentar conectar con Atera falla o está en modo desarrollo (`USE_MOCK_DATA=true`), inyecta el `MockDataProvider`.

### `dashboard_data.py`
Un módulo orquestador intermedio que utiliza el proveedor de datos configurado para empaquetar toda la información (empresas calculadas, estadísticas, agrupar alertas) en un solo diccionario gigante estructurado que se pasará directamente al contexto de Jinja2 para su renderización en la página principal (`/`).

### `datetime_utils.py` y `runtime_data.py`
*   `datetime_utils`: Pequeñas utilidades para formatear fechas y calcular diferencias de tiempo (ej. "hace 2 horas") en español para la UI.
*   `runtime_data`: Variables globales simples (como si se está usando Mock Data o el estado de la última sincronización en memoria) para mostrar indicadores globales en el layout.
