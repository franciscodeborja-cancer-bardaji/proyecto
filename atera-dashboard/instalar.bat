@echo off
setlocal EnableExtensions

cd /d "%~dp0"
title Instalacion - Atera Dashboard

set "POWERSHELL_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%POWERSHELL_EXE%" goto run_installer

set "POWERSHELL_EXE=powershell.exe"
where powershell.exe >nul 2>&1
if not errorlevel 1 goto run_installer

echo ERROR: Windows PowerShell no esta disponible.
echo El equipo no cumple los requisitos basicos de Windows para ejecutar el instalador.
set "INSTALL_EXIT_CODE=1"
goto finish

:run_installer
"%POWERSHELL_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
set "INSTALL_EXIT_CODE=%ERRORLEVEL%"

:finish
if not defined ATERA_INSTALL_NO_PAUSE pause
exit /b %INSTALL_EXIT_CODE%
