# Arquitectura

## Propósito y límites

Atera Dashboard es una aplicación web interna renderizada en servidor. Consulta Atera, normaliza una parte de sus datos, conserva un histórico local, calcula prioridades y genera exportaciones e informes mensuales. No escribe en Atera, no gestiona tickets y no tiene autenticación propia.

El proceso normal es una única instancia de Uvicorn en Windows, escuchando en `127.0.0.1`, con SQLite en disco. FastAPI gestiona HTTP, Jinja2 el HTML, SQLAlchemy la persistencia, HTTPX las integraciones y `python-docx` los informes.

## Estructura

```text
atera-dashboard/
├── app/
│   ├── main.py              # aplicación, lifespan, plantillas y routers
│   ├── config.py            # contrato de variables de entorno
│   ├── db.py                # engine, sesiones e inicialización de tablas
│   ├── schemas.py           # objetos Pydantic entre capas
│   ├── models/              # tablas SQLAlchemy
│   ├── routes/              # controladores HTTP delgados
│   ├── services/            # integraciones y reglas de negocio
│   ├── templates/           # vistas Jinja2
│   └── static/              # CSS y JavaScript progresivo
├── scripts/
│   ├── install.ps1          # bootstrap, entorno, diagnóstico y validación
│   └── *.ps1                # sincronización, copia y tareas de Windows
├── tests/                   # unittest de regresión e integración local
├── docs/                    # documentación de mantenimiento
├── instalar.bat             # wrapper de instalación para Windows
├── iniciar.bat              # arranque operativo local
├── empresa.mes.202X.docx   # plantilla base de los informes mensuales
├── pyproject.toml           # dependencias directas
└── uv.lock                  # resolución exacta de dependencias
```

Las rutas coordinan petición, sesión y respuesta; las reglas reutilizables deben residir en `services`. Los schemas separan la forma de datos consumida por la UI de las filas ORM y de los diccionarios externos de Atera.

## Arranque

`uvicorn app.main:app` importa la aplicación. Durante el lifespan, `init_db()` importa todos los modelos y ejecuta `Base.metadata.create_all()`. Esto crea tablas ausentes, pero no es un sistema de migraciones. Los routers, los estáticos y los filtros de fecha/estado se registran en `app/main.py`.

## Flujo de sincronización

1. `POST /sync`, `python -m app.cli sync` o la tarea de Windows llama a `sync_current_data()`.
2. `data_provider.py` elige mock o construye `AteraClient`. Con datos reales consulta clientes, agentes, parches por equipo y alertas abiertas y resueltas dentro de la ventana configurada.
3. Los diccionarios externos se normalizan a schemas Pydantic. Las consultas de parches tienen concurrencia limitada y caché corta; un fallo parcial no debe hacer desaparecer parches anteriores.
4. `sync_service.py` crea un `SyncRunModel`, hace upsert de empresas, equipos y alertas, registra una fotografía diaria y reconcilia el ciclo de vida de parches.
5. Solo una respuesta real correcta puede resolver alertas que ya no aparecen. El fallback mock nunca sobrescribe ese estado real.
6. La transacción confirma los cambios y el registro de sincronización queda disponible para UI y CSV.

El cliente Atera y su contrato solo deben modificarse tras contrastar el portal oficial indicado en `AGENTS.md`.

## Flujo de lectura

`runtime_data.get_dashboard_or_provider()` consulta primero SQLite. Si existe una fotografía almacenada, la UI usa esa versión incluso si `USE_MOCK_DATA=true`. Si la base está vacía, `data_provider` devuelve mock cuando está habilitado; con mock deshabilitado intenta Atera y, ante clave ausente o error, devuelve un fallback simulado con advertencia. Ese fallback sirve para mantener visible la UI, no se persiste como evidencia.

`dashboard_data.py` transforma filas ORM en schemas, oculta `Machine Status Unknown`, recalcula agregados y entrega la colección a rutas y exportaciones. `alert_grouping.py` y `scoring.py` son funciones deterministas reutilizadas por la presentación.

## Flujo de informes

1. `GET /reports` construye los candidatos del mes desde alertas, fotografías, parches y reinicios.
2. El técnico selecciona y clasifica filas; `POST /reports/{empresa}/{año}/{mes}` guarda campos manuales y `selection_json`.
3. La acción de AIKIT calcula un contexto agregado, llama a la API y guarda únicamente una conclusión validada como borrador. El flujo funciona sin IA.
4. Al cerrar, `_freeze_data()` persiste una instantánea en `frozen_data_json`. Las sincronizaciones posteriores no alteran esa versión.
5. La descarga genera un `.docx` desde la plantilla y los datos congelados. Reabrir vuelve a borrador y permite cerrar una versión nueva.

## Integraciones y fronteras de confianza

- Atera y AIKIT son servicios externos no confiables: hay que validar estado, estructura, límites y contenido antes de persistir o mostrar.
- `POST /internal/reboots` acepta localhost sin token. Para un origen remoto exige el token compartido y una empresa existente; el transporte seguro queda a cargo del despliegue.
- Jinja2 escapa HTML por defecto. La salida de AIKIT se trata como texto, nunca como HTML o código.
- SQLite, `.env`, copias e informes contienen información sensible y no se versionan.

## Decisiones y deuda técnica

SQLite, SSR y JavaScript pequeño reducen operación y dependencias para un equipo reducido. El coste es una concurrencia limitada, ausencia de migraciones, autenticación y despliegue multiinstancia. Antes de exponer la aplicación o aumentar usuarios hay que diseñar autenticación/autorización, HTTPS, migraciones, PostgreSQL, observabilidad persistente y una estrategia de trabajos en segundo plano.
