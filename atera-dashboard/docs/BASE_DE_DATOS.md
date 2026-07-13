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
*   `created_at_atera`, `resolved_at_atera`: Tiempos reportados por Atera.
*   `first_seen_at`, `last_seen_at`: Tiempos de registro locales en nuestra base de datos.
*   `raw_json`: Guarda la respuesta cruda de la API de Atera en formato JSON para posible depuración futura.

### 4. Modelo `SyncRunModel` (`sync_runs`)
Almacena el historial de las sincronizaciones ejecutadas. Es un log para saber qué pasó y cuándo.
*   `id`: Autoincremental.
*   `source`: Origen de la sincronización (ej. "Atera API").
*   `started_at`, `finished_at`: Control de tiempos.
*   `success`: Indica si la sincronización terminó con éxito o falló.
*   `customers_count`, `devices_count`, `alerts_count`: Métricas de la cantidad de registros procesados.
*   `error_message`: Si `success` es `False`, contiene la traza o mensaje del error.

## Consideraciones Adicionales

*   **Zonas horarias**: Todos los campos de fecha y hora (`DateTime`) utilizan la zona horaria UTC (`timezone=True`) y se inicializan con `datetime.now(UTC)`.
*   **Índices**: Se ha definido un índice compuesto explícito en la tabla `alerts`: `Index("ix_alerts_company_device_type", AlertModel.company_id, AlertModel.device_name, AlertModel.alert_type)`. Este índice optimiza considerablemente las consultas de agrupación de alertas que se muestran en el dashboard y detalle de empresas.
*   **Persistencia**: El archivo SQLite no se destruye entre reinicios. Si necesitas empezar de cero durante el desarrollo local, simplemente detén el servidor, elimina `data/atera_dashboard.sqlite` y reinicia. La base se recreará en blanco.
