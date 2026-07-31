# Instalación en Windows

## Objetivo

`instalar.bat` es un wrapper mínimo que localiza Windows PowerShell por su ruta del sistema y ejecuta `scripts/install.ps1`. La lógica no depende de que `py`, `python`, `pip`, `uv` o PowerShell estén publicados en `PATH`.

La instalación no necesita permisos de administrador y no modifica el `PATH` ni el perfil del usuario. Las herramientas quedan aisladas dentro de la carpeta del proyecto.

## Paquete que debe recibir el usuario

La estructura mínima es:

```text
atera-dashboard/
├── empresa.mes.202X.docx        # plantilla Word predeterminada
├── instalar.bat
├── iniciar.bat
├── scripts/install.ps1
├── app/
├── pyproject.toml
├── uv.lock
├── .python-version
└── .env.example
```

El instalador rechaza una copia incompleta si faltan archivos esenciales. La plantilla viaja dentro de la carpeta principal, por lo que basta con entregar `atera-dashboard` completa. Puede configurarse otra ruta mediante `MONTHLY_REPORT_TEMPLATE`; si no existe, la aplicación se instala pero muestra un aviso porque no podrá generar Word.

## Ejecución normal

1. Descomprime o copia toda la carpeta. Evita ejecutar directamente dentro de un ZIP.
2. Haz doble clic en `instalar.bat`.
3. Espera a `INSTALACION COMPLETADA` y revisa `instalacion.log` si aparece un aviso.
4. Edita `.env` y ejecuta `iniciar.bat`.

La primera ejecución necesita acceso HTTPS. Puede descargar `uv`, Python 3.12 y los paquetes bloqueados. Las repeticiones reutilizan lo instalado y no sobrescriben `.env`.

## Qué crea

| Ruta | Contenido | Se puede regenerar |
|---|---|---|
| `.uv-bin/` | `uv.exe` local si no había una versión compatible | Sí |
| `.uv-python/` | Python administrado localmente | Sí |
| `.uv-cache/` | descargas y ruedas de paquetes | Sí |
| `.venv/` o `.venv-runtime*/` | entorno operativo; nunca se reemplaza uno incompatible en uso | Sí |
| `.atera-runtime` | nombre del entorno que deben usar arranque y mantenimiento | Sí, lo escribe el instalador |
| `.env` | configuración local creada desde el ejemplo | No se sobrescribe |
| `data/` | base, copias e informes durante el uso | No eliminar sin revisar |
| `instalacion.log` | diagnóstico acumulado del instalador | Sí, si ya no se necesita |

Estas rutas, salvo `.env` y `data` que deben tratarse como datos, están ignoradas por Git.

## Casos adversos contemplados

| Situación | Comportamiento esperado |
|---|---|
| `py`, Python o `uv` no existen | descarga una versión fijada de `uv`; este instala el Python de `.python-version`. |
| `PATH` está vacío o mal configurado | usa la ruta estándar de Windows PowerShell y herramientas locales. |
| Ruta con espacios o caracteres acentuados | usa rutas literales y argumentos separados; no concatena comandos. |
| `.env` ya existe | lo conserva sin leer ni imprimir secretos. |
| `.venv` está incompleto o usa otra versión | lo conserva intacto y crea `.venv-runtime`; solo cambia el marcador tras validar el entorno nuevo. |
| La aplicación está usando el entorno anterior | continúa sin tocarlo y prepara otro entorno; el proceso abierto no se interrumpe. |
| Falta un archivo del proyecto | falla antes de descargar o modificar el entorno. |
| Falta la plantilla Word | termina con aviso y muestra la ruta que debe corregirse. |
| No hay permisos de escritura | falla en la comprobación inicial con la carpeta afectada. |
| Ruta muy larga o poco espacio | muestra un aviso preventivo; el error real queda en el log si la operación falla. |
| No hay Internet, proxy o antivirus bloquea | conserva lo existente y explica dominios/comprobaciones; no deja un falso éxito. |

## Red corporativa y proxy

El bootstrap oficial fijado se obtiene de `https://astral.sh/uv/0.11.28/install.ps1`; sus binarios y Python pueden descargarse desde Astral/GitHub, y los paquetes desde el índice configurado para `uv`. La instalación respeta las variables habituales `HTTPS_PROXY` y certificados del sistema.

Si la organización bloquea esos destinos, solicita su autorización o prepara el equipo en una red permitida. No desactives la validación TLS ni añadas hosts inseguros para hacer pasar la instalación.

Para una entrega sin red hay que preparar y probar previamente, en la misma arquitectura de Windows, un paquete que incluya `.uv-bin`, `.uv-python` y una `.uv-cache` completa. No se debe prometer funcionamiento offline sin probar esa copia exacta.

## Diagnóstico

`instalacion.log` registra cada intento. Antes de pedir ayuda, adjunta ese archivo después de comprobar que no se añadieron secretos manualmente a la consola. Los mensajes finales distinguen:

- paquete incompleto;
- permisos o entorno bloqueado;
- fallo al obtener `uv`;
- fallo al descargar Python/dependencias;
- configuración inválida o error al importar la aplicación;
- plantilla Word ausente.

El archivo `.atera-runtime` evita depender de un nombre fijo: `iniciar.bat`, sincronización y copias usan siempre el último entorno validado. Los entornos antiguos son regenerables, pero no los elimines hasta comprobar que la nueva instalación arranca y supera las pruebas.

## Pruebas de aceptación del instalador

Antes de entregar una versión nueva hay que validar como mínimo:

1. carpeta limpia sin `.venv`, Python ni `uv` visibles en `PATH`;
2. ruta que contenga espacios y caracteres no ASCII;
3. segunda ejecución sobre el entorno correcto;
4. `.env` existente que no cambia;
5. `.venv` incompleto que se conserva mientras se crea un entorno paralelo;
6. `.venv` usado por una aplicación abierta, que no debe moverse ni borrarse;
7. falta de red, archivo obligatorio y plantilla;
8. suite completa y arranque HTTP desde el entorno recién creado.
