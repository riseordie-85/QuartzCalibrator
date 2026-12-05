@echo off
rem Quartz Calibrator for Windows. Double-click to start.
rem The first time, it sets itself up inside this folder: nothing is installed anywhere else,
rem and deleting the folder removes all of it.
setlocal
cd /d "%~dp0"
set "HERE=%~dp0"
set "UV_INSTALL_DIR=%HERE%.tools"
set "UV_NO_MODIFY_PATH=1"
set "UV_PYTHON_INSTALL_DIR=%HERE%.tools\python"
set "UV_CACHE_DIR=%HERE%.tools\cache"

set "UV=%HERE%.tools\uv.exe"
if not exist "%UV%" if exist "%HERE%.tools\bin\uv.exe" set "UV=%HERE%.tools\bin\uv.exe"
if not exist "%UV%" (
  echo Setting up Quartz Calibrator. This happens once and takes a few minutes.
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
  if exist "%HERE%.tools\bin\uv.exe" set "UV=%HERE%.tools\bin\uv.exe"
)
if not exist "%UV%" (
  echo Couldn't download the setup tool. Check the internet connection and try again.
  pause
  exit /b 1
)

rem Installs the first time, and again whenever the list of parts changes.
set "FRESH="
if not exist "%HERE%.venv\Scripts\pythonw.exe" set "FRESH=1"
fc /b "%HERE%requirements.txt" "%HERE%.venv\requirements.installed" >nul 2>&1 || set "FRESH=1"
if defined FRESH (
  echo Getting Python and Calibrator's parts...
  "%UV%" venv --quiet --allow-existing --python 3.12 "%HERE%.venv" || goto failed
  "%UV%" pip install --quiet --python "%HERE%.venv\Scripts\python.exe" -r "%HERE%requirements.txt" || goto failed
  copy /y "%HERE%requirements.txt" "%HERE%.venv\requirements.installed" >nul
)

rem Opens without a console window.
start "" "%HERE%.venv\Scripts\pythonw.exe" -m calibrator.app %*
exit /b 0

:failed
echo Setting up didn't finish. Check the internet connection and try again.
pause
exit /b 1
