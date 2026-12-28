@echo off
title EvalAI
cd /d "%~dp0"

set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 goto have_python
set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 goto have_python

echo Python is not installed.
echo Install it from the page that opens now. Tick "Add python.exe to PATH".
echo Then double-click START_EVALAI.bat again.
start "" https://www.python.org/downloads/
goto end

:have_python
if exist ".venv\Scripts\python.exe" goto install
echo Setting up for the first time...
%PY% -m venv .venv
if errorlevel 1 goto failed

:install
".venv\Scripts\python.exe" -c "import starlette, uvicorn, httpx, psutil" >nul 2>&1
if not errorlevel 1 goto launch
echo Installing what EvalAI needs (needs internet, first time only)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:launch
".venv\Scripts\python.exe" quickstart.py
goto end

:failed
echo.
echo Setup failed. Check your internet, delete the .venv folder and try again.

:end
echo.
pause
