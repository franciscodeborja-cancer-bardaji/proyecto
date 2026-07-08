# Atera Dashboard MVP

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
USE_MOCK_DATA=true
REQUEST_TIMEOUT_SECONDS=20
```

Para intentar API real:

```env
ATERA_API_KEY=pega_aqui_tu_api_key
ATERA_BASE_URL=https://app.atera.com/api/v3
USE_MOCK_DATA=false
REQUEST_TIMEOUT_SECONDS=20
```

`.env` está ignorado por Git para evitar subir secretos.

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

El script consulta `customers`, `agents` y `alerts`, imprime conteos, campos detectados y una muestra pequeña. No imprime claves ni secretos.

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

Usa `httpx` y la cabecera `X-API-KEY`. Si la cuenta o documentación exige otro nombre de cabecera, se cambia en un único método: `AteraClient._headers()`.

El mapeo de datos reales es defensivo porque la respuesta exacta puede variar entre endpoints o versiones. Está en `app/services/data_provider.py`.

## Fases futuras

- Guardar estados manuales de revisión.
- Exportar CSV/Excel.
- Añadir base de datos histórica.
- Generar automáticamente el informe mensual Word.
- IA opcional para redacción.

