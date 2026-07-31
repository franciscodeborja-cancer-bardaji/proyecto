# Rutas HTTP e interfaz

FastAPI registra en `app/main.py` cinco routers. La interfaz es SSR con Jinja2; CSS y JavaScript complementan formularios, pero la lógica y validación autoritativas están en Python.

## Inventario de rutas

| Método y ruta | Módulo | Respuesta y efecto |
|---|---|---|
| `GET /` | `dashboard.py` | Dashboard con estado de sincronización, métricas y empresas. |
| `POST /sync` | `dashboard.py` | Sincroniza y redirige a `/` con código 303. |
| `GET /companies` | `companies.py` | Listado de empresas. |
| `GET /companies/{company_id}` | `companies.py` | Detalle, equipos, agrupaciones y pendientes calculados; 404 si no existe. |
| `GET /exports` | `exports.py` | Página de descargas. |
| `GET /exports/alerts.csv` | `exports.py` | Alertas visibles; admite `company_id`. |
| `GET /exports/grouped-alerts.csv` | `exports.py` | Alertas agrupadas; admite `company_id`. |
| `GET /exports/companies-summary.csv` | `exports.py` | Prioridad y contadores por empresa. |
| `GET /exports/sync-runs.csv` | `exports.py` | Historial de intentos y errores. |
| `GET /reports` | `reports.py` | Selector y formulario mensual; usa `company_id`, `year` y `month`. |
| `POST /reports/{company_id}/{year}/{month}` | `reports.py` | Acciones `save`, `generate_conclusions`, `close` y `reopen`; redirige con 303. |
| `GET /reports/{company_id}/{year}/{month}/word` | `reports.py` | Descarga Word; exige informe cerrado e instantánea. |
| `POST /internal/reboots` | `internal.py` | JSON de reinicio pendiente; devuelve recibo JSON y hace upsert diario. |

Los CSV se construyen en memoria con BOM UTF-8 para abrir correctamente en Excel. No son respuestas streaming; si el volumen crece de forma material habrá que cambiar la implementación y medir memoria.

## Códigos y validaciones relevantes

- `400`: periodo, formulario o payload inválido.
- `401`: token de reinicios incorrecto cuando es obligatorio.
- `403`: intento remoto de ingestión sin un token configurado.
- `404`: empresa o informe inexistente.
- `409`: edición de informe cerrado o descarga antes del cierre.
- `500`: instantánea/plantilla ausente o generación Word inválida.

El formulario mensual permite hasta 5.000 campos porque una empresa puede tener cientos de candidatos. Mantén un límite explícito si cambia su estructura. Los campos dinámicos se aceptan únicamente con prefijos y valores permitidos; la validación del navegador nunca sustituye la del servidor.

## Plantillas

| Archivo | Función |
|---|---|
| `base.html` | Layout, navegación, metadatos y carga de `/static`. |
| `dashboard.html` | Resumen, sincronización y empresas priorizadas. |
| `companies.html` | Índice de empresas. |
| `company_detail.html` | Equipos, alertas agrupadas y acciones calculadas. |
| `exports.html` | Enlaces a CSV. |
| `reports.html` | Formulario mensual, selectores masivos, estados y generación AIKIT. |
| `partials/*.html` | Tablas y tarjetas reutilizadas por las vistas. |

`app.state.templates` se configura una vez en `main.py`. Los filtros globales convierten severidad/estado y fechas a etiquetas españolas. Evita consultas a base de datos y reglas de negocio en Jinja2.

## Estáticos y JavaScript

`/static` sirve `app/static`. `app.js` gestiona comportamiento progresivo del formulario, incluidos selectores masivos y estado ocupado durante AIKIT. El servidor debe seguir validando todas las acciones si JavaScript está deshabilitado o manipulado. `app.css` contiene el diseño local; cualquier dependencia CDN de `base.html` implica disponibilidad externa y debe revisarse si se necesita funcionamiento completamente aislado.

## Añadir una ruta

Define un `APIRouter`, usa `Depends(get_db)` para sesiones, delega reglas en un servicio, registra el router en `app/main.py` y añade pruebas de estado, contenido y errores. Actualiza esta tabla y la navegación si la ruta es visible. Las rutas internas necesitan un modelo de amenaza y autenticación apropiada antes de aceptar tráfico de red.
