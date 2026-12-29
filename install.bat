@echo off
rem Installs Image Editor on Windows. Double-click this file.
rem No Python needed: it gets a private copy, kept inside this folder.
rem     install.bat            install or update
rem     install.bat --remove   take the app icon away again

setlocal
cd /d "%~dp0"
set "UV_UNMANAGED_INSTALL=%~dp0.tools"
set "UV_PYTHON_INSTALL_DIR=%~dp0.tools\python"
set "UV_NO_CACHE=1"
set "UV=%~dp0.tools\uv.exe"

if exist "%UV%" goto run
echo Getting the installer tools...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; irm https://astral.sh/uv/install.ps1 | iex" >nul
if exist "%UV%" goto run
echo.
echo Could not download the installer tools. Check your internet connection and try again.
if not defined CI pause
exit /b 1

:run
"%UV%" run --no-project --managed-python --python cpython-3.12-windows-x86_64 desktop_app.py %*
set "RESULT=%errorlevel%"
echo.
if not defined CI pause
exit /b %RESULT%
