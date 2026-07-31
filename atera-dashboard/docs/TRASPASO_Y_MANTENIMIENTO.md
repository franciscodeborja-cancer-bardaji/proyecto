# Traspaso y mantenimiento

Esta es la guía de entrada para la persona que asuma el proyecto. El objetivo es que pueda instalarlo, operar con seguridad, localizar cada cambio y recuperar el servicio sin depender del autor anterior.

## Qué hay que entregar

El repositorio no contiene secretos ni datos operativos. El traspaso debe incluir, por un canal seguro e independiente:

- una API key de Atera con los permisos mínimos necesarios y la lista de clientes autorizados;
- una API key de AIKIT con scope `inference`, si se conservará la generación asistida;
- el valor compartido de `PENDING_REBOOT_INGEST_TOKEN`, si llegan registros desde otros equipos;
- una copia reciente y verificada de `data/atera_dashboard.sqlite`, si se necesita conservar el histórico;
- la plantilla `empresa.mes.202X.docx`, ya incluida en la raíz del proyecto, o la ruta de una plantilla operativa personalizada;
- la ubicación y política de retención de las copias, y el usuario de Windows que ejecuta las tareas programadas;
- el propietario funcional que valida reglas de prioridad, falsos positivos e informes.

Nunca envíes `.env`, claves o una base con datos reales mediante un repositorio público, una incidencia o un chat sin cifrar.

## Primer día del nuevo mantenedor

1. Copia la carpeta `atera-dashboard` completa. La plantilla `empresa.mes.202X.docx` ya está incluida en su raíz; no hay que entregarla por separado.
2. Ejecuta `instalar.bat`, confirma `INSTALACION COMPLETADA` y revisa el `.env` creado. Los escenarios y diagnósticos están en [INSTALACION_WINDOWS.md](INSTALACION_WINDOWS.md).
3. Arranca con `iniciar.bat`. En modo mock debe abrir <http://127.0.0.1:8000> sin credenciales.
4. Ejecuta `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-tests.ps1`.
5. Configura los secretos reales fuera de Git, cambia `USE_MOCK_DATA=false` y ejecuta `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-sync.ps1`.
6. Contrasta una empresa y un equipo con Atera. Después ejecuta `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-backup.ps1` y comprueba que el archivo abre.
7. Revisa las tareas de Windows descritas en [OPERACION_DIARIA.md](OPERACION_DIARIA.md).

## Mapa de cambios

| Necesidad | Punto de entrada | Pruebas relacionadas |
|---|---|---|
| Contrato o paginación de Atera | `app/services/atera_client.py` | `tests/test_phase3.py` |
| Mapeo y persistencia de sincronización | `data_provider.py`, `sync_service.py` | `tests/test_phase3.py` |
| Prioridad de empresas | `scoring.py` | `tests/test_phase3.py` |
| Visibilidad y agrupación de alertas | `dashboard_data.py`, `alert_grouping.py` | `tests/test_phase3.py` |
| Reglas del informe | `monthly_reports.py`, `report_business_rules.py` | `test_phase3.py`, `test_report_business_rules.py` |
| Compatibilidad con informes antiguos | `monthly_reports.py` | `test_report_compatibility.py` |
| Documento Word | `monthly_report_docx.py` y la plantilla | `tests/test_phase3.py` |
| Conclusiones de AIKIT | `aikit_conclusions.py` | `test_aikit_conclusions.py` |
| Presentación | `app/templates`, `app/static` | pruebas de render en `test_phase3.py` |
| Variables de entorno | `app/config.py`, `.env.example` | importación y suite completa |

Mantén sincronizados código, `.env.example` y [CONFIGURACION.md](CONFIGURACION.md) cuando cambie una variable. Si cambia una ruta, actualiza [RUTAS_Y_UI.md](RUTAS_Y_UI.md); si cambia una tabla o regla, actualiza el documento técnico correspondiente y añade una prueba de regresión.

## Límites que condicionan el mantenimiento

- No hay Alembic. `create_all()` crea tablas ausentes, pero no añade ni transforma columnas en bases existentes. Un cambio de esquema requiere una migración explícita y una copia previa; borrar SQLite solo es aceptable en desarrollo sin histórico valioso.
- SQLite es adecuado para este uso local y baja concurrencia. No se debe ejecutar más de una instancia escritora sin evaluar bloqueo y consistencia.
- No hay autenticación web. `iniciar.bat` limita la escucha a localhost; publicar el puerto exige implementar seguridad antes.
- El modo mock es una ayuda de desarrollo, no evidencia operativa. Una sincronización mock no reemplaza ni resuelve el último estado real guardado.
- Los informes cerrados usan datos congelados. Reabrirlos elimina esa instantánea para crear una nueva versión; los Word ya descargados no cambian.
- Atera no confirma por sí sola que un parche ausente se haya instalado. Esa clasificación requiere confirmación del técnico.
- La suite pasa actualmente, pero muestra una advertencia de deprecación de `TestClient` sobre la transición de `httpx` a `httpx2` y un `ResourceWarning` de SQLite al terminar el intérprete. No bloquean la entrega, aunque conviene resolverlos antes de convertir advertencias en errores o actualizar FastAPI/Starlette.

## Rutina recomendada de cambios

1. Crea o anonimiza un caso reproducible.
2. Añade una prueba que falle por el problema observado.
3. Cambia la capa responsable, evitando lógica de negocio nueva dentro de rutas o plantillas.
4. Ejecuta el archivo de prueba afectado y después toda la suite.
5. Prueba el flujo en modo mock y, si afecta a Atera, con un piloto limitado autorizado.
6. Actualiza documentación y `.env.example` si cambia operación, contrato o configuración.
7. Haz una copia antes de desplegar un cambio de persistencia o informes.

## Recuperación rápida

Si la aplicación no arranca, ejecuta otra vez `instalar.bat`, confirma que `.env` no contiene tipos inválidos y consulta `instalacion.log`. Si la sincronización falla, el dashboard puede seguir mostrando el último estado real: revisa el CSV de sincronizaciones y prueba la conectividad sin registrar el token. Si la base está dañada, detén el servidor, conserva el archivo afectado y restaura la última copia verificada; no sobrescribas el único ejemplar disponible.

## Criterio de traspaso completado

El nuevo mantenedor debe poder instalar en un equipo limpio, arrancar en modo mock, ejecutar las pruebas, realizar una sincronización real controlada, generar y abrir una copia, cerrar y descargar un informe de prueba, y explicar dónde rotar cada secreto. Hasta entonces el traspaso no está terminado.
