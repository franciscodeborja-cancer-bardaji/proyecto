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
- Fotografía diaria por equipo con estado, última conexión, último reinicio,
  sistema operativo, CPU, memoria y número de parches.
- Histórico detallado de parches por equipo con primera y última detección.
- Dashboard y detalle de empresa desde SQLite cuando hay una sincronizacion previa.
- Fallback temporal a datos mock si Atera no esta disponible, sin sobrescribir el ultimo estado real sincronizado.
- Agrupacion visual por empresa, equipo y tipo de alerta.
- Las alertas `Machine Status Unknown` se conservan en SQLite para auditoria,
  pero se excluyen del dashboard y del detalle de empresa.
- Pendientes de accion calculados por criticidad, recurrencia, disponibilidad, parches y reinicios.
- Exportaciones CSV de alertas, alertas agrupadas, resumen de empresas y sincronizaciones.

No hay tickets, IA, React ni autenticacion. La revision mensual y la generacion
de Word se realizan desde el formulario comun de informes.
Hay sincronizacion y copia de SQLite ejecutables por consola y registrables como tarea diaria de Windows.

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
ATERA_RESOLVED_ALERT_LOOKBACK_DAYS=45
DATABASE_URL=sqlite:///./data/atera_dashboard.sqlite
BACKUP_DIR=data/backups
BACKUP_RETENTION_DAYS=30
SYNC_STALE_AFTER_MINUTES=180
PENDING_REBOOT_INGEST_TOKEN=
```

La base se crea automaticamente en `data/atera_dashboard.sqlite`. No se borra al reiniciar. Si se quiere reiniciar una base de desarrollo, se puede eliminar ese archivo con la aplicacion detenida y volver a sincronizar.

Cada sincronizacion consulta las alertas abiertas y tambien las resueltas de los
ultimos 45 dias. Atera devuelve la hora real de creacion y archivo, que se
conserva en SQLite para reconstruir el informe aunque la alerta ya no aparezca
en el dashboard actual. El periodo se puede ajustar con
`ATERA_RESOLVED_ALERT_LOOKBACK_DAYS`.

## Uso

1. Pulsa **Sincronizar ahora** en el dashboard.
2. Consulta una empresa para ver agrupaciones, equipos, cronologia y pendientes calculados.
3. Abre **Exportaciones** para descargar CSV.
4. Consulta `docs/OPERACION_DIARIA.md` para la tarea programada, las copias y la validacion semanal.

CSV disponibles:

- `/exports/alerts.csv`
- `/exports/grouped-alerts.csv`
- `/exports/companies-summary.csv`
- `/exports/sync-runs.csv`

## Pruebas

```powershell
uv run python -m unittest discover -s tests
```

## Informes mensuales

Desde `/reports` se puede preparar el informe de cada empresa y mes, elegir las
incidencias que se incluiran y guardar el trabajo como borrador. Al cerrar el
mes se congela una copia de los datos seleccionados para que futuras
sincronizaciones no modifiquen esa version. Una vez cerrado se puede descargar
el Word generado a partir de `../empresa.mes.202X.docx`. Si llegan datos nuevos,
el informe se puede reabrir, actualizar y cerrar de nuevo para generar otra
version del mismo mes.

Las alertas repetidas del mismo equipo y problema se agrupan por dia. Los
equipos sin conexion se muestran en una tabla independiente y nunca se mezclan
con las incidencias, y solo se incluyen cuando llevan mas de 15 dias sin
actividad. Las sugerencias automaticas de falso positivo se definen
en `app/services/report_business_rules.py`; el tecnico puede corregirlas antes
de cerrar el informe.

Los parches se separan entre disponibles y posibles aplicaciones. Como Atera
solo informa de que un parche ha dejado de aparecer entre los disponibles, el
tecnico debe marcarlo expresamente antes de que el informe lo presente como
aplicado durante el mes. Si deja la fecha vacia, el
sistema asigna una fecha estable entre el dia 1 y el 30 del periodo. Atera tampoco facilita el
indicador de reinicio pendiente para estas empresas; el formulario permite
registrar las filas confirmadas por el tecnico sin inventar ese dato. El script
`scripts/send-pending-reboot.ps1` consulta `PendingFileRenameOperations` y envia
el estado a `POST /internal/reboots`; la aplicacion lo valida y lo guarda en
SQLite. En local solo acepta conexiones desde el propio equipo. Para recibir
datos remotos configura `PENDING_REBOOT_INGEST_TOKEN` y envia el mismo valor en
la cabecera `X-Reboot-Ingest-Token`.

Los bloques de alertas, parches disponibles, aplicaciones candidatas, equipos
desconectados y sistemas antiguos incluyen un control para seleccionar o
deseleccionar todas sus filas de una vez.

La tabla de parches prioriza KB y seguridad y descarta drivers menores de Intel
y Realtek salvo que sean criticos. El estado inicial es `DISPONIBLE`; el tecnico
puede cambiarlo a `URGENTE ACTUALIZAR`, `ERROR DE ACTUALIZACION` o `ACTUALIZADO`. Todas las horas
del Word se presentan en horario de Madrid, sin segundos ni milisegundos.

## Fases futuras

- Exportacion XLSX real.
- IA opcional para redaccion.
- Autenticacion.
- PostgreSQL.
