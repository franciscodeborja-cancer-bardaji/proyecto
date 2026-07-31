# Atera Dashboard

Aplicación interna para consultar y conservar datos operativos de Atera, priorizar empresas, revisar alertas y equipos, exportar CSV y preparar informes mensuales en Word. Está construida con FastAPI, Jinja2, SQLAlchemy y SQLite; no incluye autenticación propia ni modifica datos en Atera.

## Puesta en marcha rápida en Windows

Requisitos: Windows 10/11 y acceso a Internet durante la primera instalación. No es necesario instalar Python ni `uv` manualmente: el instalador puede preparar versiones locales dentro del proyecto. El intérprete recomendado está fijado en `.python-version`.

1. Haz doble clic en `instalar.bat`. El wrapper ejecuta `scripts/install.ps1`, obtiene `uv` y Python si faltan, prepara un entorno operativo aislado, instala exactamente las dependencias de `uv.lock`, crea `.env` solo si no existe y comprueba el arranque del código. El diagnóstico completo queda en `instalacion.log`.
2. Revisa `.env`. Para una demostración sin credenciales mantén `USE_MOCK_DATA=true`. Para operar con Atera configura la clave y cambia el valor a `false`.
3. Haz doble clic en `iniciar.bat` y abre <http://127.0.0.1:8000>.
4. Detén el servidor con `Ctrl+C` en su ventana.

Los scripts se pueden ejecutar desde cualquier directorio: siempre trabajan sobre la carpeta del proyecto. `instalar.bat` no sobrescribe un `.env` existente ni borra la base de datos.

## Estado funcional

- Sincronización manual o programada de empresas, equipos, alertas abiertas y resueltas, parches y fotografías diarias.
- Histórico local en SQLite y copias con retención configurable.
- Dashboard, detalle por empresa, agrupación de alertas y prioridad calculada.
- Exportaciones CSV de alertas, agrupaciones, empresas y sincronizaciones.
- Informes mensuales con selección revisable, cierre inmutable y generación de Word desde `empresa.mes.202X.docx`, incluida en la carpeta principal.
- Registro de reinicios pendientes recibido desde PowerShell.
- Conclusiones asistidas por AIKIT usando métricas agregadas y anonimizadas, siempre como borrador sujeto a revisión humana.
- Fallback a datos mock cuando está habilitado y no hay datos reales disponibles.

No hay tickets, React, migraciones de esquema, autenticación ni autorización por usuario. La aplicación escucha solo en `127.0.0.1` con el script diario; no debe publicarse en una red sin añadir controles de acceso, HTTPS y una estrategia de despliegue.

## Documentación para mantenimiento

Empieza por [Traspaso y mantenimiento](docs/TRASPASO_Y_MANTENIMIENTO.md). El resto está dividido por responsabilidad:

- [Instalación robusta en Windows y diagnóstico](docs/INSTALACION_WINDOWS.md)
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
# Desarrollo con recarga automática sobre el entorno instalado
.\iniciar.bat --reload

# Suite completa
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-tests.ps1

# Sincronización y copia manual
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-sync.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-backup.ps1
```

La base se crea en `data/atera_dashboard.sqlite` y persiste entre arranques. Los datos operativos, informes generados, copias, `.env` y entornos virtuales están ignorados por Git.

## Antes de entregar o desplegar

Ejecuta la suite completa, comprueba una sincronización y una copia, valida que la plantilla Word esté presente y entrega las credenciales por un canal seguro distinto del repositorio. La lista completa está en [Traspaso y mantenimiento](docs/TRASPASO_Y_MANTENIMIENTO.md).
