@echo off
setlocal EnableExtensions

cd /d "%~dp0"
title Instalacion - Atera Dashboard
set "UV_CACHE_DIR=%CD%\.uv-cache"

echo.
echo === Atera Dashboard: instalacion del entorno ===
echo Directorio: %CD%
echo.

set "UV_COMMAND="
where uv >nul 2>&1
if not errorlevel 1 set "UV_COMMAND=uv"

if not defined UV_COMMAND (
    set "PYTHON_COMMAND="
    where py >nul 2>&1
    if not errorlevel 1 set "PYTHON_COMMAND=py -3"
    if not defined PYTHON_COMMAND (
        where python >nul 2>&1
        if not errorlevel 1 set "PYTHON_COMMAND=python"
    )

    if not defined PYTHON_COMMAND (
        echo ERROR: no se ha encontrado Python.
        echo Instala Python 3.11 o posterior desde https://www.python.org/downloads/windows/
        echo y vuelve a ejecutar este archivo.
        pause
        exit /b 1
    )

    %PYTHON_COMMAND% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
    if errorlevel 1 (
        echo ERROR: el proyecto necesita Python 3.11 o posterior.
        %PYTHON_COMMAND% --version
        pause
        exit /b 1
    )

    echo uv no esta instalado. Preparando un gestor local en .uv-bootstrap...
    if not exist ".uv-bootstrap\Scripts\python.exe" (
        %PYTHON_COMMAND% -m venv ".uv-bootstrap"
        if errorlevel 1 goto :error
    )
    ".uv-bootstrap\Scripts\python.exe" -m pip install --disable-pip-version-check --no-cache-dir "uv==0.11.28"
    if errorlevel 1 goto :error
    set "UV_COMMAND=.uv-bootstrap\Scripts\python.exe -m uv"
)

echo Sincronizando .venv con las versiones de uv.lock...
%UV_COMMAND% sync --frozen
if errorlevel 1 goto :error

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo Se ha creado .env desde .env.example.
    echo Revisa sus valores antes de usar datos reales o AIKIT.
) else (
    echo Se conserva el archivo .env existente.
)

if not exist "data" mkdir "data"

echo Comprobando que la aplicacion se puede importar...
".venv\Scripts\python.exe" -c "from app.main import app; print('OK:', app.title)"
if errorlevel 1 goto :error

echo.
echo Instalacion completada.
echo Siguiente paso: revisa .env y ejecuta iniciar.bat
echo.
pause
exit /b 0

:error
echo.
echo ERROR: la instalacion no se ha completado. Revisa el mensaje anterior.
echo.
pause
exit /b 1
