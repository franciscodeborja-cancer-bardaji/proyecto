# Atera Dashboard

Aplicación interna para consultar y conservar datos operativos de Atera, priorizar empresas, revisar alertas y equipos, exportar CSV y preparar informes mensuales en Word. Está construida con FastAPI, Jinja2, SQLAlchemy y SQLite; no incluye autenticación propia ni modifica datos en Atera.

## Puesta en marcha rápida en Windows

Requisitos: Windows 10/11, Python 3.11 o posterior y acceso a Internet durante la primera instalación.

1. Haz doble clic en `instalar.bat`. El script instala `uv` si hace falta, crea `.venv`, instala exactamente las dependencias de `uv.lock`, crea `.env` solo si no existe y comprueba el arranque del código.
2. Revisa `.env`. Para una demostración sin credenciales mantén `USE_MOCK_DATA=true`. Para operar con Atera configura la clave y cambia el valor a `false`.
3. Haz doble clic en `iniciar.bat` y abre <http://127.0.0.1:8000>.
4. Detén el servidor con `Ctrl+C` en su ventana.

Los scripts se pueden ejecutar desde cualquier directorio: siempre trabajan sobre la carpeta del proyecto. `instalar.bat` no sobrescribe un `.env` existente ni borra la base de datos.

## Estado funcional

- Sincronización manual o programada de empresas, equipos, alertas abiertas y resueltas, parches y fotografías diarias.
- Histórico local en SQLite y copias con retención configurable.
- Dashboard, detalle por empresa, agrupación de alertas y prioridad calculada.
- Exportaciones CSV de alertas, agrupaciones, empresas y sincronizaciones.
- Informes mensuales con selección revisable, cierre inmutable y generación de Word desde `../empresa.mes.202X.docx`.
- Registro de reinicios pendientes recibido desde PowerShell.
- Conclusiones asistidas por AIKIT usando métricas agregadas y anonimizadas, siempre como borrador sujeto a revisión humana.
- Fallback a datos mock cuando está habilitado y no hay datos reales disponibles.

No hay tickets, React, migraciones de esquema, autenticación ni autorización por usuario. La aplicación escucha solo en `127.0.0.1` con el script diario; no debe publicarse en una red sin añadir controles de acceso, HTTPS y una estrategia de despliegue.

## Documentación para mantenimiento

Empieza por [Traspaso y mantenimiento](docs/TRASPASO_Y_MANTENIMIENTO.md). El resto está dividido por responsabilidad:

- [Configuración y secretos](docs/CONFIGURACION.md)
- [Arquitectura y flujos](docs/ARQUITECTURA.md)
- [Base de datos](docs/BASE_DE_DATOS.md)
- [Servicios y reglas de negocio](docs/SERVICIOS.md)
- [Rutas HTTP e interfaz](docs/RUTAS_Y_UI.md)
- [Desarrollo y pruebas](docs/DESARROLLO_Y_TESTING.md)
- [Operación diaria, sincronización y copias](docs/OPERACION_DIARIA.md)
- [Integración de AIKIT](docs/INTEGRACION_IA.md)

## Comandos habituales

Desde `atera-dashboard`:

```powershell
# Desarrollo con recarga automática
uv run uvicorn app.main:app --reload

# Suite completa
uv run python -m unittest discover -s tests

# Sincronización y copia manual
uv run python -m app.cli sync
uv run python -m app.cli backup
```

La base se crea en `data/atera_dashboard.sqlite` y persiste entre arranques. Los datos operativos, informes generados, copias, `.env` y `.venv` están ignorados por Git.

## Antes de entregar o desplegar

Ejecuta la suite completa, comprueba una sincronización y una copia, valida que la plantilla Word esté presente y entrega las credenciales por un canal seguro distinto del repositorio. La lista completa está en [Traspaso y mantenimiento](docs/TRASPASO_Y_MANTENIMIENTO.md).
