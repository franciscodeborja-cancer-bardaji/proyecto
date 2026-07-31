# Servicios y reglas de negocio

La carpeta `app/services/` concentra integraciones, transformaciones y reglas. Las rutas deben limitarse a validar entrada HTTP, abrir la sesión, llamar a estos servicios y construir la respuesta.

## Sincronización y datos

| Módulo | Responsabilidad | Invariantes de mantenimiento |
|---|---|---|
| `atera_client.py` | HTTP, autorización, paginación y endpoints de Atera | Límite de 100 páginas; errores se convierten en `AteraAPIError`; no registrar el token. |
| `data_provider.py` | Elegir mock/real, consultar Atera y normalizar a schemas | Un fallo produce fallback visible; no persiste. Parches se consultan con concurrencia limitada y caché de 10 minutos. |
| `sync_service.py` | Transacción, upserts, reconciliación e histórico | Mock o fallos no resuelven datos reales. Una fotografía por equipo/día. No cerrar el ciclo de parches de equipos cuya consulta falló. |
| `dashboard_data.py` | Leer SQLite y crear `DashboardData` | `Machine Status Unknown` se conserva en base pero no se muestra. Los agregados se recalculan desde filas actuales. |
| `runtime_data.py` | Preferir una fotografía almacenada y usar proveedor solo si la base está vacía | Los datos persistidos prevalecen sobre mock/fallback. |
| `sync_status.py` | Resumir último éxito, último intento y obsolescencia | El umbral procede de `SYNC_STALE_AFTER_MINUTES`. |
| `mock_data.py` | Dataset de interfaz sin credenciales | Nunca usar como evidencia, auditoría o sustituto persistente. |

`datetime_utils.py` convierte fechas externas de forma tolerante y normaliza a ISO. Los datetimes persistidos son UTC; la interfaz y los informes los presentan en horario de Madrid.

## Priorización y alertas

`scoring.py` calcula `priority_score` a partir de alertas, equipos afectados, servidores, parches y reinicios. `status_from_score()` traduce el resultado al estado de empresa. Cualquier cambio debe acompañarse de ejemplos que cubran cero, límites y combinación de señales.

`alert_grouping.py` agrupa por empresa, equipo y tipo, calcula severidad máxima, recuento y primera/última observación. Cambiar la clave modifica dashboard, detalle, CSV e informes, por lo que requiere una prueba de compatibilidad.

## Informes mensuales

| Módulo | Responsabilidad |
|---|---|
| `monthly_reports.py` | Periodos, borradores, selección, candidatos, cierre/reapertura, congelación, agrupación diaria y entrada manual de reinicios. |
| `report_business_rules.py` | Clasificación sugerida de incidencias, filtro/prioridad de parches y estado inicial. |
| `report_dates.py` | Parseo, redondeo y presentación de fechas sin segundos en horario de Madrid. |
| `monthly_report_docx.py` | Rellenar portada, textos, tablas, cabeceras y campos del Word desde una instantánea cerrada. |
| `aikit_conclusions.py` | Minimización, prompt, llamada con reintentos, validación de respuesta y metadatos seguros. |

Reglas que no deben perderse:

- las alertas se agrupan por problema, equipo y día para el informe;
- los equipos desconectados solo entran como candidatos tras más de 15 días sin actividad;
- los drivers menores de Intel/Realtek se omiten salvo criticidad; KB y seguridad tienen prioridad;
- que un parche deje de aparecer no demuestra su instalación: el técnico confirma estado y fecha;
- la fecha automática de un parche confirmado es determinista y cae entre los días 1 y 30 del periodo;
- cerrar bloquea cambios y congela el contenido; reabrir elimina la instantánea cerrada para producir otra versión;
- una conclusión de AIKIT nunca sobrescribe texto existente y siempre necesita revisión humana.

La documentación extensa del contrato de IA está en [INTEGRACION_IA.md](INTEGRACION_IA.md).

## Reinicios, copias y operaciones

`reboot_ingest.py` valida empresa, normaliza UTC y hace upsert diario por empresa/equipo. `backup_service.py` utiliza la API de backup de SQLite, por lo que puede crear una copia consistente con la aplicación abierta. Solo elimina archivos propios `atera_dashboard_*.sqlite` que superen la retención configurada.

`app/cli.py` es el adaptador de consola: `sync` devuelve código 0 solo en éxito y `backup` devuelve código 0 solo si crea una copia. Los scripts PowerShell dependen de estos códigos para las tareas programadas.

## Cómo añadir o cambiar una regla

Mantén la función pura cuando sea posible, introduce el caso real anonimizado en tests y revisa todos sus consumidores con `rg`. Las rutas y plantillas no son un lugar adecuado para duplicar clasificación, fechas o filtros. Si una regla cambia una selección ya guardada, implementa compatibilidad o migración explícita: `test_report_compatibility.py` protege formatos históricos conocidos.
