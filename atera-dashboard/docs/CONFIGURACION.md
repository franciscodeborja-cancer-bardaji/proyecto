# Configuración y secretos

`app/config.py` define la configuración y Pydantic Settings carga `atera-dashboard/.env` con codificación UTF-8. Las variables del proceso tienen prioridad y los valores no reconocidos se ignoran. `.env.example` es la plantilla versionada; `.env` es local y está excluido de Git.

## Variables disponibles

| Variable | Valor de ejemplo | Uso |
|---|---|---|
| `ATERA_API_KEY` | vacío | Secreto utilizado por el cliente de Atera. Necesario para datos reales. |
| `ATERA_BASE_URL` | `https://app.atera.com/api/v3` | URL base del contrato de Atera. No cambiar sin validación oficial. |
| `ATERA_AUTH_SCHEME` | `bearer` | Esquema enviado en `Authorization`. |
| `ATERA_CUSTOMER_IDS` | lista separada por comas | Empresas que se consultan y conservan. Espacios y valores vacíos se omiten. |
| `USE_MOCK_DATA` | `true` | Permite datos simulados cuando no se usan datos reales. En operación debe ser `false`. |
| `REQUEST_TIMEOUT_SECONDS` | `20` | Timeout HTTP hacia Atera. |
| `ATERA_RESOLVED_ALERT_LOOKBACK_DAYS` | `45` | Ventana de alertas resueltas; admite de 1 a 180 días. |
| `DATABASE_URL` | `sqlite:///./data/atera_dashboard.sqlite` | Conexión SQLAlchemy. Las rutas SQLite relativas se resuelven desde el proyecto. |
| `BACKUP_DIR` | `data/backups` | Destino de copias. La implementación actual espera SQLite. |
| `BACKUP_RETENTION_DAYS` | `30` | Antigüedad a partir de la que se eliminan copias del patrón de la aplicación. |
| `SYNC_STALE_AFTER_MINUTES` | `180` | Umbral para marcar los datos como desactualizados. |
| `MONTHLY_REPORT_TEMPLATE` | `empresa.mes.202X.docx` | Plantilla Word incluida en la raíz del proyecto. Una ruta relativa se resuelve desde `atera-dashboard`. |
| `MONTHLY_REPORTS_DIR` | `data/reports` | Directorio de Word generados. |
| `PENDING_REBOOT_INGEST_TOKEN` | vacío | Secreto de `X-Reboot-Ingest-Token` para ingestión remota. Vacío solo permite origen local. |
| `AIKIT_API_KEY` | vacío | Bearer con scope `inference`. Sin clave, la redacción de conclusiones no está disponible. |
| `AIKIT_BASE_URL` | `https://cms.aikit.es` | URL base de AIKIT. |
| `AIKIT_MODEL` | `aikit/expert` | Modelo solicitado. El cliente detecta fallback informado por la API. |
| `AIKIT_TIMEOUT_SECONDS` | `90` | Timeout total, mayor que 0 y máximo 120. |
| `AIKIT_MAX_TOKENS` | `8000` | Límite de salida, entre 100 y 16000. |
| `AIKIT_TEMPERATURE` | `0.2` | Variabilidad, entre 0 y 2. |
| `AIKIT_MAX_RETRIES` | `2` | Reintentos transitorios, entre 0 y 5. |

## Perfiles recomendados

Desarrollo sin credenciales:

```dotenv
ATERA_API_KEY=
USE_MOCK_DATA=true
AIKIT_API_KEY=
```

Operación local:

```dotenv
ATERA_API_KEY=<secreto>
ATERA_CUSTOMER_IDS=<ids-autorizados-separados-por-comas>
USE_MOCK_DATA=false
AIKIT_API_KEY=<secreto-opcional>
PENDING_REBOOT_INGEST_TOKEN=<secreto-si-hay-emisores-remotos>
```

No copies los marcadores `<secreto>` literalmente a producción. Usa valores entregados por el propietario del servicio y guárdalos con permisos de archivo limitados al usuario que ejecuta la aplicación.

## Reglas de cambio

Cuando añadas una variable:

1. declárala con tipo, alias, valor seguro y validaciones en `app/config.py`;
2. añádela sin secreto a `.env.example` y a esta tabla;
3. prueba valor por defecto, valor válido y error de validación si tiene límites;
4. comprueba si las tareas programadas reciben el mismo entorno y documenta el reinicio necesario.

Las instancias de configuración se almacenan en caché mediante `get_settings()`. En pruebas que cambien el entorno hay que ejecutar `get_settings.cache_clear()`. En operación, reinicia el proceso después de modificar `.env`.

## Rotación y diagnóstico seguro

Rota por separado Atera, AIKIT y el token de reinicios. Actualiza `.env`, reinicia y valida la función mínima correspondiente. No imprimas claves completas ni cabeceras `Authorization`; registra únicamente servicio, estado HTTP, fecha, latencia y un identificador seguro. Si un secreto pudo quedar expuesto, revócalo en el proveedor antes de limpiar logs o historiales.
