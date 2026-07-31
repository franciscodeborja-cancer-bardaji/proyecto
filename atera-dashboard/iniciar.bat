@echo off
setlocal EnableExtensions

cd /d "%~dp0"
title Atera Dashboard

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: no existe el entorno .venv.
    echo Ejecuta primero instalar.bat desde esta misma carpeta.
    pause
    exit /b 1
)

if not exist ".env" (
    echo AVISO: no existe .env; se usaran los valores por defecto.
    echo Ejecuta instalar.bat o copia .env.example a .env antes de usar datos reales.
    echo.
)

echo Atera Dashboard disponible en http://127.0.0.1:8000
echo Para detenerlo, pulsa Ctrl+C en esta ventana.
echo.

".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 %*
set "APP_EXIT_CODE=%ERRORLEVEL%"

if not "%APP_EXIT_CODE%"=="0" (
    echo.
    echo La aplicacion ha terminado con el codigo %APP_EXIT_CODE%.
    pause
)

exit /b %APP_EXIT_CODE%
