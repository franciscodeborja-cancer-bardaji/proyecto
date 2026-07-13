# Guía de Desarrollo y Testing

Esta guía está dirigida a desarrolladores que necesiten realizar mantenimiento, corregir errores o agregar nuevas funcionalidades al **Atera Dashboard MVP**.

## Requisitos Previos

*   **Python 3.11+**.
*   **uv**: Es el gestor de paquetes y entornos que se utiliza en este proyecto (reemplazando pip/virtualenv/poetry por razones de velocidad). Puedes instalarlo siguiendo la [documentación oficial de uv](https://github.com/astral-sh/uv).

## Configuración del Entorno Local

1.  **Clonar el repositorio** y acceder a la carpeta del proyecto (`atera-dashboard`).
2.  **Sincronizar dependencias e instalar el entorno virtual**:
    Ejecuta el siguiente comando. `uv` leerá el archivo `pyproject.toml` y creará un entorno virtual (`.venv`) con las dependencias necesarias.
    ```bash
    uv sync
    ```
3.  **Configurar Variables de Entorno**:
    Copia el archivo de ejemplo para crear tu configuración local.
    ```bash
    cp .env.example .env
    ```
    Edita `.env` según tus necesidades.
    *   Si no tienes acceso a la API de Atera, deja `USE_MOCK_DATA=true`. El sistema levantará con datos generados aleatoriamente.
    *   Si necesitas probar con datos reales, cambia a `USE_MOCK_DATA=false` y asegúrate de conseguir una `ATERA_API_KEY` válida y definir los `ATERA_CUSTOMER_IDS` (separados por coma) que deseas consultar.

## Levantar el Servidor en Modo Desarrollo

Para iniciar la aplicación con recarga automática en caliente (hot-reload) ante cambios en el código:

```bash
uv run uvicorn app.main:app --reload
```

Abre tu navegador en `http://127.0.0.1:8000`.

## Ejecución de Pruebas (Testing)

El proyecto utiliza el módulo nativo `unittest` de Python. Los tests se encuentran en el directorio `tests/`. Es crucial ejecutarlos antes de enviar (commit) cualquier código para asegurar que no se haya roto lógica existente (especialmente la de cálculo de scores y agrupación de alertas).

Para ejecutar toda la suite de pruebas:

```bash
uv run python -m unittest discover -s tests
```

Si deseas ejecutar un archivo de test específico:
```bash
uv run python -m unittest tests.test_scoring
```

## Guía Básica: ¿Cómo añadir una nueva funcionalidad?

### 1. Añadir un nuevo dato que viene de Atera
Si descubres que necesitas extraer un nuevo campo de un dispositivo que Atera devuelve en su API pero el dashboard actualmente ignora:
1.  **Modifica el Modelo**: Ve a `app/models/__init__.py` y añade la columna correspondiente en `DeviceModel` (ej. `bios_version = mapped_column(String, nullable=True)`).
2.  **Borra la base de datos local**: Como es un MVP con SQLite y sin sistema de migraciones complejo (como Alembic), simplemente elimina el archivo `data/atera_dashboard.sqlite`.
3.  **Ajusta el Mapeo**: Ve a `app/services/sync_service.py` y asegúrate de extraer esa nueva clave del diccionario crudo que viene de la API de Atera y asignarla a la instancia del modelo antes de guardarlo en base de datos.
4.  **Actualiza el Mock (Opcional pero recomendado)**: En `app/services/mock_data.py`, añade la generación aleatoria de ese nuevo dato para que el modo offline siga funcionando igual al modo real.
5.  **Añadir a la Vista**: Edita `app/templates/company_detail.html` para mostrar el nuevo dato en la tabla correspondiente.

### 2. Añadir una nueva ruta o sección
1.  Crea el nuevo archivo HTML en `app/templates/nueva_seccion.html` (o usa uno existente).
2.  Si aplica, añade un nuevo enrutador (Router) en la carpeta `app/routes/`.
3.  Registra (include_router) el nuevo router en `app/main.py`.

## Limpieza de Base de Datos
Al desarrollar y probar sincronizaciones repetidamente, es posible que quieras limpiar los datos.
Con el servidor detenido, simplemente borra el archivo:
```bash
rm -f data/atera_dashboard.sqlite
```
Al reiniciar la app, se creará un archivo nuevo vacío.
