# Desarrollo y pruebas

## Preparación

El proyecto admite Python 3.11 o posterior, fija la versión recomendada en `.python-version` y usa `uv.lock` para fijar dependencias. En Windows, ejecuta `instalar.bat`; es el mismo camino que debe seguir un equipo limpio y no requiere una instalación manual de Python. Si `uv` ya está disponible, el equivalente desde consola es:

```powershell
uv sync --frozen
Copy-Item .env.example .env   # solo si .env no existe
```

`uv sync --frozen` falla si `pyproject.toml` y el lock no coinciden, algo deseable en instalación y CI. Después de cambiar dependencias ejecuta `uv lock`, revisa el diff de `uv.lock` y vuelve a sincronizar.

Para desarrollo con recarga:

```powershell
uv run uvicorn app.main:app --reload
```

`iniciar.bat` es el arranque operativo sin `--reload`. También acepta argumentos adicionales de Uvicorn, por ejemplo `iniciar.bat --reload`, pero no uses recarga automática en operación diaria.

## Pruebas

La suite usa `unittest` y bases SQLite temporales o en memoria. No necesita Atera ni AIKIT reales.

```powershell
# Todo
uv run python -m unittest discover -s tests

# Un módulo
uv run python -m unittest tests.test_report_business_rules

# Una clase o un caso
uv run python -m unittest tests.test_aikit_conclusions.AIKitConclusionTests
uv run python -m unittest tests.test_phase3.Phase3Tests.test_dashboard_renders_successfully
```

| Archivo | Cobertura principal |
|---|---|
| `test_phase3.py` | sincronización, persistencia, rutas, formularios, cierre y Word |
| `test_report_business_rules.py` | falsos positivos, parches y fechas |
| `test_aikit_conclusions.py` | anonimización, validación, reintentos y ruta AIKIT |
| `test_report_compatibility.py` | lectura de selecciones históricas |

Antes de entregar un cambio, ejecuta toda la suite. Para cambios de interfaz comprueba además dashboard, detalle, exportaciones e informes en el navegador. Para Word, abre el documento generado: una prueba de contenido no sustituye la revisión visual de tablas, saltos y cabeceras.

## Convenciones de capas

- `routes`: HTTP, parámetros, códigos y redirecciones.
- `services`: reglas, integraciones y transformaciones reutilizables.
- `models`: persistencia; `schemas`: contratos internos validados.
- `templates/static`: presentación, sin decisiones de negocio autoritativas.
- `config.py`: toda variable de entorno, con `.env.example` y documentación sincronizadas.

Usa fechas con zona horaria y conserva UTC en persistencia. La presentación de Madrid debe pasar por las utilidades existentes. No compares títulos externos sin normalización cuando una regla de negocio dependa de mayúsculas o acentos.

## Cambios frecuentes

### Campo nuevo de Atera

1. Confirma nombre y semántica en el portal oficial exigido por `AGENTS.md`.
2. Actualiza el mapeo tolerante en `data_provider.py` y el schema interno.
3. Si se persiste, diseña una migración de SQLite; `create_all()` no altera tablas existentes.
4. Actualiza snapshot/modelo, lectura desde DB y mock cuando proceda.
5. Añade una prueba con payload anonimizado y prueba ausencia/nulos.
6. Revisa exportaciones, informes y documentación de datos.

### Regla de informe

Modifica `monthly_reports.py` o `report_business_rules.py`, no la plantilla. Protege selecciones antiguas si cambia el JSON y añade un caso a `test_report_compatibility.py`. Comprueba borrador, cierre, reapertura y Word.

### Ruta o pantalla

Crea o amplía el router, delega la lógica, registra rutas nuevas en `main.py`, añade la plantilla y una prueba con `TestClient`. Documenta método, path, errores y autorización.

### Dependencia

```powershell
uv add nombre-paquete
uv sync --frozen
uv run python -m unittest discover -s tests
```

Justifica la dependencia y evita dos librerías para la misma función. `pyproject.toml` declara dependencias directas; `uv.lock` fija todo el grafo.

## Base de desarrollo

Para reiniciar únicamente una base descartable, detén el servidor y conserva antes cualquier dato necesario. Después elimina `data/atera_dashboard.sqlite` y sus archivos `-wal`/`-shm`, y arranca de nuevo. Nunca uses este procedimiento sobre la base operativa: restaura/migra con una copia verificada según [BASE_DE_DATOS.md](BASE_DE_DATOS.md).

## Diagnóstico

```powershell
uv --version
uv run python --version
uv run python -c "from app.main import app; print(app.title)"
uv run python -m app.cli sync
uv run python -m app.cli backup
```

Si un test depende de `.env`, limpia la caché de `get_settings()` y aísla variables. No realices llamadas externas desde la suite. No incluyas payloads reales sin anonimizar en fixtures, logs o mensajes de error.
