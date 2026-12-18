@echo off
setlocal
cd /d "%~dp0"
title PipeWatch Local Control Room
echo.
echo ===================================
echo   PipeWatch - local control room
echo ===================================
echo.
if not exist ".venv\Scripts\python.exe" (
  echo Creating the Python environment...
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if errorlevel 1 goto :failure
)
".venv\Scripts\python.exe" -c "import fastapi,uvicorn" >nul 2>&1
if errorlevel 1 (
  echo Installing backend dependencies - internet is required on the first run.
  ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
  if errorlevel 1 goto :failure
)
echo Starting PipeWatch at http://127.0.0.1:8000
echo Leave this window open while using the website. Press Ctrl+C to stop.
".venv\Scripts\python.exe" launch.py
if errorlevel 1 goto :failure
pause
exit /b 0
:failure
echo.
echo Setup could not complete. Confirm Python 3.10+ is installed and internet is available for dependency installation.
pause
exit /b 1
