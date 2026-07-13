# Atera Dashboard MVP

## Fase 3: persistencia, historico y revision

La aplicacion ahora guarda sincronizaciones locales en SQLite. La base se crea automaticamente en `data/atera_dashboard.sqlite` al arrancar y no se borra al reiniciar.

1. Arranca la aplicacion con `uv run uvicorn app.main:app --reload`.
2. Abre `http://127.0.0.1:8000` y pulsa **Sincronizar ahora**.
3. En una empresa, abre **Por tipo de alerta** y usa **Revisar** para registrar el estado, tecnico y notas de una agrupacion.
4. La pantalla **Revision** muestra todas las agrupaciones abiertas y permite filtrarlas por estado, empresa y criticidad.
5. La pantalla **Exportaciones** descarga CSV de alertas, alertas agrupadas, resumen de empresas y estados manuales.

La configuracion por defecto es:

```env
DATABASE_URL=sqlite:///./data/atera_dashboard.sqlite
```

Para ejecutar las comprobaciones basicas:

```powershell
uv run python -m unittest discover -s tests
```

Limitaciones de esta fase: no hay sincronizacion programada, informes Word, XLSX, autenticacion ni integracion de tickets. Las alertas se conservan como historico; una alerta se marca como resuelta cuando Atera la devuelve con ese estado.

Fases futuras: XLSX real, preparador e informe mensual Word, IA opcional, autenticacion, PostgreSQL y sincronizacion programada.

MVP de una aplicación interna para un pequeño equipo de ciberseguridad/soporte que trabaja con Atera. La primera fase permite visualizar un dashboard operativo con datos simulados y, si hay credenciales, intentar cargar datos reales desde la API de Atera.

## Qué hace

- Muestra un dashboard general con 9 empresas.
- Ordena empresas por prioridad operativa.
- Permite entrar al detalle de cada empresa.
- Agrupa alertas por `empresa + dispositivo + tipo`.
- Muestra alertas por dispositivo, cronología y pendientes de acción.
- Usa datos mock por defecto para que la demo no dependa de Atera.
- Intenta cargar Atera real si `USE_MOCK_DATA=false` y existe `ATERA_API_KEY`.
- Si Atera falla, muestra un aviso visual y usa mock como fallback.

## Qué no hace todavía

- No hay autenticación.
- No hay base de datos.
- No hay SQLAlchemy.
- No se generan informes Word.
- No hay IA.
- No hay React.
- No hay tareas en background.

## Instalación

Desde esta carpeta:

```powershell
uv sync
```

Si necesitas inicializar dependencias manualmente:

```powershell
uv add fastapi uvicorn jinja2 httpx pydantic-settings python-multipart
```

## Configuración

Copia `.env.example` a `.env`:

```powershell
Copy-Item .env.example .env
```

Para demo con mock data:

```env
ATERA_API_KEY=
ATERA_BASE_URL=https://app.atera.com/api/v3
ATERA_AUTH_SCHEME=bearer
ATERA_CUSTOMER_IDS=122,182,103,99,177,233,240,41,245
USE_MOCK_DATA=true
REQUEST_TIMEOUT_SECONDS=20
```

Para intentar API real:

```env
ATERA_API_KEY=pega_aqui_tu_api_key
ATERA_BASE_URL=https://app.atera.com/api/v3
ATERA_AUTH_SCHEME=bearer
ATERA_CUSTOMER_IDS=122,182,103,99,177,233,240,41,245
USE_MOCK_DATA=false
REQUEST_TIMEOUT_SECONDS=20
```

`.env` está ignorado por Git para evitar subir secretos.

`ATERA_CUSTOMER_IDS` limita el dashboard a los clientes que interesan al equipo, aunque la API devuelva más clientes.

Para evitar descargas masivas, la app consulta agentes por cliente con `/agents/customer/{id}` y carga alertas abiertas con `alertStatus=Open&itemsInPage=200`.

## Arranque

```powershell
uv run uvicorn app.main:app --reload
```

Abre:

```text
http://127.0.0.1:8000
```

## Validar API de Atera

Con `.env` configurado:

```powershell
uv run python scripts/test_atera_api.py
```

El script consulta `account`, `customers`, `agents` y `alerts`, imprime conteos, campos detectados y una muestra pequeña. No imprime claves ni secretos.

### Autenticación Atera

El cliente usa por defecto los tokens nuevos del devportal:

```http
Authorization: Bearer tu_token
Accept: application/json
```

Para probar un token antiguo, cambia temporalmente:

```env
ATERA_AUTH_SCHEME=x-api-key
```

### Si Atera devuelve HTTP 401

El cliente usa `Authorization: Bearer` contra `https://app.atera.com/api/v3`. Si todos los endpoints (`account`, `customers`, `agents`, `alerts`) devuelven 401, normalmente no es un problema de mapeo del dashboard, sino de autenticación:

- Token inválido o revocado.
- Token creado sin permisos de lectura para esos endpoints.
- Token de otro tenant/cuenta.
- Copia incompleta o antigua de la clave.
- API no habilitada en el plan o configuración de Atera.

El script de validación muestra diagnóstico no sensible del JWT, incluyendo caducidad y si `apiPermissions` o `accessList` aparecen vacíos.

## Lógica de prioridad

El score se calcula en `app/services/scoring.py`:

- `critical_alerts * 10`
- `high_alerts * 5`
- `medium_alerts * 2`
- `low_alerts * 1`
- `pending_reboots * 4`
- `pending_patches * 3`
- si hay servidores afectados, suma `10`

Estados:

- `score >= 40`: crítico
- `score >= 12`: atención
- `score < 12`: correcto

## Cliente Atera

El cliente está en `app/services/atera_client.py`.

Usa `httpx` y la cabecera `Authorization: Bearer` por defecto. También conserva compatibilidad con `X-API-KEY` mediante `ATERA_AUTH_SCHEME=x-api-key`.

El mapeo de datos reales es defensivo porque la respuesta exacta puede variar entre endpoints o versiones. Está en `app/services/data_provider.py`.

## Fases futuras

- Guardar estados manuales de revisión.
- Exportar CSV/Excel.
- Añadir base de datos histórica.
- Generar automáticamente el informe mensual Word.
- IA opcional para redacción.
