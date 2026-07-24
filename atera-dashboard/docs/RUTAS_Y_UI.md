# Rutas HTTP y UI (Jinja2)

Este documento explica cómo el Atera Dashboard MVP maneja las solicitudes del usuario, obtiene los datos y los renderiza en HTML.

## Configuración de FastAPI

Las rutas están definidas usando `APIRouter` de FastAPI en el directorio `app/routes/`. Se conectan a la aplicación principal en `app/main.py`.
Dado que es una aplicación que devuelve HTML (Server-Side Rendering) y no JSON APIs, la mayoría de los endpoints devuelven objetos `HTMLResponse` utilizando `Jinja2Templates`.

## Endpoints Principales (`app/routes/`)

### 1. `dashboard.py`
*   **`GET /`**: La página de inicio del Dashboard.
    *   Llama a `get_dashboard_or_provider()` para cargar datos desde SQLite (`dashboard_data.get_dashboard_data`) o, si está vacío, desde Atera/mock (`data_provider.get_dashboard_data`).
    *   Renderiza la plantilla `dashboard.html`.
*   **`POST /sync`**: Endpoint de acción para forzar una sincronización manual con Atera.
    *   Ejecuta `sync_service.sync_current_data()`.
    *   Redirige de nuevo a `/` para que el usuario vea los datos actualizados.

### 2. `companies.py`
*   **`GET /company/{company_id}`**: Vista de detalle de una empresa específica.
    *   Obtiene los detalles de la empresa, su infraestructura (servidores y estaciones) y sus alertas agrupadas solicitando la información al `DataProvider`.
    *   Renderiza la plantilla `company_detail.html`.

### 3. `exports.py`
Proporciona endpoints para descargar datos directamente en formato CSV (útil para auditorías o manipulación en Excel).
*   **`GET /exports`**: Interfaz de usuario (`exports.html`) que lista los CSVs disponibles.
*   **`GET /exports/alerts.csv`**: Descarga todas las alertas crudas registradas.
*   **`GET /exports/grouped-alerts.csv`**: Descarga las alertas pero ya pasadas por el algoritmo de agrupación.
*   **`GET /exports/companies-summary.csv`**: Descarga un resumen con los "scores" y el conteo de dispositivos por empresa.
*   **`GET /exports/sync-runs.csv`**: Historial de sincronizaciones para comprobar fallos.

*Nota técnica:* Para generar los CSV, se utilizan generadores de Python (`yield`) junto con `StreamingResponse` de FastAPI para evitar cargar datos masivos en memoria de golpe.

### 4. `reports.py`

*   **`GET /reports`**: Selector comun de empresa, mes y ano. Autocompleta el
    borrador con alertas, parches, reinicios, equipos desconectados y sistemas
    Windows antiguos observados en el periodo.
*   **`POST /reports/{company_id}/{year}/{month}`**: Guarda o actualiza los
    campos manuales y la seleccion de incidencias. La accion `save` conserva el
    borrador; la accion `close` congela el contenido y bloquea esa version; la
    accion `reopen` permite incorporar datos nuevos y cerrar otra version del
    mismo mes.
*   **`GET /reports/{company_id}/{year}/{month}/word`**: Genera y descarga el
    Word a partir de `empresa.mes.202X.docx`. Solo esta disponible cuando el mes
    esta cerrado y utiliza exclusivamente los datos congelados.

La seleccion permite incluir o excluir incidencias agrupadas por equipo,
problema y dia, parches, equipos desconectados, reinicios pendientes y sistemas
Windows antiguos. Cada incidencia se puede clasificar como problema o falso
positivo. `Machine Status Unknown` no se ofrece como incidencia seleccionable.
Las reglas configurables sugieren falsos positivos por el texto del problema;
una seleccion guardada por el tecnico siempre prevalece sobre la sugerencia.

Los parches aparecen en dos grupos. Se priorizan KB y seguridad y se omiten
drivers menores salvo que sean criticos. Los pendientes relevantes se
seleccionan por defecto con estado `Disponible`; `Urgente actualizar` queda
como segunda opcion para que la decida el tecnico.
Los que dejaron de aparecer durante el mes se muestran sin seleccionar y solo
se presentan como aplicados cuando el tecnico los confirma manualmente. Si la
fecha queda vacia, se genera automaticamente
un dia estable entre el 1 y el 30 del mes. Los reinicios que Atera no expone se pueden anadir
como filas estructuradas confirmadas por el tecnico.
`POST /internal/reboots` recibe los estados del script PowerShell que comprueba
`PendingFileRenameOperations`. Se deduplican por empresa, equipo y dia, se
guardan en SQLite y se incorporan automaticamente al borrador mensual.

## Interfaz de Usuario y Plantillas (`app/templates/`)

La UI utiliza **Jinja2** para la renderización. Los archivos HTML se encuentran en `app/templates/`.

*   `base.html`: Es la plantilla maestra o "layout". Contiene la estructura básica del HTML5, el menú de navegación, incluye Bootstrap por CDN + CSS propio (`app/static/css/app.css`) y define los bloques (`{% block content %}`) donde las demás páginas inyectan su contenido.
*   `dashboard.html`: Extiende de `base.html`. Muestra el botón de sincronizar y la tabla/lista de empresas priorizadas.
*   `company_detail.html`: Vista profunda que tabula servidores, estaciones de trabajo, parches pendientes y desglosa las alertas agrupadas.
*   `partials/`: (Opcional/estructural) Se utiliza para componentes HTML reutilizables, como tarjetas de alerta individuales, manteniendo el código de las vistas principales más limpio.

### Manejo de Archivos Estáticos

Si en algún momento es necesario agregar CSS personalizado estricto, imágenes o scripts JavaScript (JS), estos deben ubicarse en `app/static/`. FastAPI está configurado en `main.py` para montar y servir este directorio de forma automática bajo la ruta `/static`.
