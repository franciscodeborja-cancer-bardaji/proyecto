@echo off
setlocal EnableExtensions

cd /d "%~dp0"
title Atera Dashboard

set "POWERSHELL_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%POWERSHELL_EXE%" goto run_application

set "POWERSHELL_EXE=powershell.exe"
where powershell.exe >nul 2>&1
if not errorlevel 1 goto run_application

echo ERROR: Windows PowerShell no esta disponible.
set "APP_EXIT_CODE=1"
goto finish

:run_application
"%POWERSHELL_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
set "APP_EXIT_CODE=%ERRORLEVEL%"

:finish
if not "%APP_EXIT_CODE%"=="0" pause
exit /b %APP_EXIT_CODE%
