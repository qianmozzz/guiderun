@echo off
setlocal
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (set "PY=py -3") else (set "PY=python")
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Python 3 was not found. Install Python 3.10 or newer and add it to PATH.
    pause
    exit /b 1
  )
)
if not exist ".venv\.ready" (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo Failed to install Python packages. Check the network and retry.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-optional.txt >nul 2>nul
  echo ok> ".venv\.ready"
)
".venv\Scripts\python.exe" server_pc.py %*
if errorlevel 1 pause
