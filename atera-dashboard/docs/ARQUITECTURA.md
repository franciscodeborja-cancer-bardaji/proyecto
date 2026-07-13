# Arquitectura del Sistema

Este documento describe la arquitectura de alto nivel de **Atera Dashboard MVP**, diseñado para ser mantenible, ligero y sin dependencias externas pesadas más allá de SQLite.

## Visión General

El proyecto es una aplicación web renderizada en el lado del servidor (SSR) construida con **FastAPI**.
Su objetivo es extraer datos de la API de Atera, almacenarlos localmente en SQLite para formar un histórico básico, calcular métricas (scores) de prioridad y mostrar un panel de control a los técnicos de ciberseguridad y soporte.

No utiliza un framework frontend (React/Vue/Angular), sino que confía en **Jinja2** para la renderización de HTML y en estilos básicos o librerías ligeras en el lado del cliente.

## Componentes Principales

La aplicación se divide en las siguientes capas lógicas:

1.  **Capa de Presentación (Rutas y UI)**:
    *   Ubicada en `app/routes/` y `app/templates/`.
    *   Maneja las peticiones HTTP, delega la obtención de datos a la capa de servicios y renderiza las plantillas Jinja2.
2.  **Capa de Lógica de Negocio (Servicios)**:
    *   Ubicada en `app/services/`.
    *   Contiene la lógica core: sincronización con Atera (`sync_service.py`), comunicación HTTP con la API externa (`atera_client.py`), cálculo de urgencias (`scoring.py`), y agrupación de alertas (`alert_grouping.py`).
3.  **Capa de Acceso a Datos (Modelos y Base de Datos)**:
    *   Ubicada en `app/models/` y `app/db.py`.
    *   Utiliza **SQLAlchemy** (ORM) para interactuar con una base de datos **SQLite** local.
4.  **Capa de Provisión de Datos (Data Provider)**:
    *   Implementa un patrón de abstracción (`data_provider.py`) que permite a la aplicación funcionar en dos modos:
        *   **Datos Reales**: Desde SQLite (previamente sincronizados desde la API de Atera).
        *   **Mock Data**: Datos falsos generados en memoria (`mock_data.py`) usados como *fallback* o para desarrollo local cuando no hay conexión a Atera o la base de datos está vacía y no se puede sincronizar.

## Flujo de Datos Principal (Sincronización)

El flujo más crítico es la sincronización de datos, que se lanza bajo demanda (botón "Sincronizar ahora"):

1.  El usuario solicita una sincronización en la UI.
2.  La ruta de FastAPI llama a `SyncService.run_full_sync()`.
3.  `SyncService` utiliza `AteraClient` para hacer peticiones paginadas a la API de Atera (obteniendo clientes, agentes/equipos y alertas).
4.  Los datos crudos de Atera son procesados y transformados en instancias de modelos de SQLAlchemy.
5.  Se realiza un guardado (commit) masivo en la base de datos SQLite. Se crea un registro de "Sync Run" para llevar un histórico de las sincronizaciones.

## Flujo de Consulta (Dashboard)

1.  El usuario accede a `/`.
2.  El enrutador consulta al `DataProvider` (que decide si sacar de DB o Mock).
3.  Se obtienen los datos de la última sincronización válida (empresas, equipos, alertas).
4.  Los datos pasan por funciones de transformación (como `dashboard_data.py` y `scoring.py`) para calcular pendientes y agrupar visualmente las alertas.
5.  FastAPI inyecta los datos preparados en la plantilla de Jinja2 `dashboard.html`.

## Dependencias y Herramientas

*   **FastAPI / Uvicorn**: Framework web y servidor ASGI.
*   **SQLAlchemy**: Mapeo objeto-relacional (ORM) para interactuar con la base de datos.
*   **Pydantic / Pydantic Settings**: Validación de esquemas y gestión de la configuración (variables de entorno).
*   **HTTPX**: Cliente HTTP asíncrono/síncrono utilizado para consultar la API de Atera.
*   **Jinja2**: Motor de plantillas HTML.
*   **uv**: Herramienta ultrarrápida de gestión de paquetes y entornos virtuales de Python.

## Decisiones de Diseño Clave (Para futuros mantenedores)

*   **Por qué SQLite**: Al ser un MVP para una herramienta interna sin requisitos de alta concurrencia o escritura simultánea, SQLite proporciona una configuración cero y portabilidad inmediata. Está contemplado migrar a PostgreSQL en fases futuras si el uso crece.
*   **Sincronización Bajo Demanda**: No hay tareas en background (como Celery o CRON). La sincronización es intencionalmente bloqueante o disparada manualmente. En un futuro se podría añadir un programador (scheduler).
*   **Sin JavaScript Complejo**: La UI se genera en el servidor para evitar la complejidad de manejar estados en el cliente, manteniendo el MVP rápido de desarrollar y fácil de mantener para desarrolladores backend.
*   **Fallback Mock**: Garantiza que el equipo pueda probar la UI y desarrollar nuevas vistas sin depender de la cuota de la API de Atera o de tener configurada una clave válida de Atera localmente.
