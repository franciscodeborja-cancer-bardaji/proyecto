# Atera Dashboard MVP

Aplicacion interna de consulta para un equipo de ciberseguridad y soporte. Muestra datos de Atera, conserva un historico local basico y permite exportarlos sin introducir un flujo de tickets ni de actuaciones manuales.

## Documentación Técnica Completa (Para Desarrolladores)

Si eres un desarrollador que necesita mantener este código, entender cómo funciona o agregar nuevas características, por favor revisa la documentación detallada ubicada en la carpeta `docs/`:

- 🏗️ **[Arquitectura General](docs/ARQUITECTURA.md)**: Cómo funciona FastAPI, el flujo de datos y el modo "Mock".
- 🗄️ **[Base de Datos](docs/BASE_DE_DATOS.md)**: Esquema de SQLite y modelos de SQLAlchemy.
- ⚙️ **[Servicios](docs/SERVICIOS.md)**: Lógica de negocio (Cálculo de prioridades, agrupador de alertas, sincronización).
- 🌐 **[Rutas y UI](docs/RUTAS_Y_UI.md)**: Endpoints y manejo de plantillas Jinja2.
- 🛠️ **[Desarrollo y Testing](docs/DESARROLLO_Y_TESTING.md)**: Cómo configurar el entorno, lanzar pruebas y guía para modificar código.

---

## Fase actual

- Persistencia SQLite de empresas, equipos, alertas y sincronizaciones.
- Dashboard y detalle de empresa desde SQLite cuando hay una sincronizacion previa.
- Fallback a datos mock si Atera no esta disponible.
- Agrupacion visual por empresa, equipo y tipo de alerta.
- Pendientes de accion calculados por criticidad, recurrencia, disponibilidad, parches y reinicios.
- Exportaciones CSV de alertas, alertas agrupadas, resumen de empresas y sincronizaciones.

No hay revision manual, formularios por alerta, tickets, Word, IA, React, autenticacion ni tareas programadas.

## Instalacion y arranque

```powershell
uv sync
uv run uvicorn app.main:app --reload
```

Abre `http://127.0.0.1:8000`.

## Configuracion

```env
ATERA_API_KEY=
ATERA_BASE_URL=https://app.atera.com/api/v3
ATERA_AUTH_SCHEME=bearer
ATERA_CUSTOMER_IDS=122,182,103,99,177,233,240,41,245
USE_MOCK_DATA=true
REQUEST_TIMEOUT_SECONDS=20
DATABASE_URL=sqlite:///./data/atera_dashboard.sqlite
```

La base se crea automaticamente en `data/atera_dashboard.sqlite`. No se borra al reiniciar. Si se quiere reiniciar una base de desarrollo, se puede eliminar ese archivo con la aplicacion detenida y volver a sincronizar.

## Uso

1. Pulsa **Sincronizar ahora** en el dashboard.
2. Consulta una empresa para ver agrupaciones, equipos, cronologia y pendientes calculados.
3. Abre **Exportaciones** para descargar CSV.

CSV disponibles:

- `/exports/alerts.csv`
- `/exports/grouped-alerts.csv`
- `/exports/companies-summary.csv`
- `/exports/sync-runs.csv`

## Pruebas

```powershell
uv run python -m unittest discover -s tests
```

## Fases futuras

- Exportacion XLSX real.
- Preparador e informe mensual Word.
- IA opcional para redaccion.
- Autenticacion.
- PostgreSQL.
- Sincronizacion programada.
