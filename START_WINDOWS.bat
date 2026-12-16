@echo off
setlocal
cd /d "%~dp0"
title BugSeverity AI

echo ============================================
echo   BugSeverity AI - starting up
echo ============================================

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo [ERROR] Python 3 was not found. Install it from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH" during installation.
  pause
  exit /b 1
)

if not exist "venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PY% -m venv venv
  if errorlevel 1 ( echo [ERROR] Could not create the virtual environment. & pause & exit /b 1 )
)

echo Checking dependencies...
"venv\Scripts\python.exe" -c "import flask, flask_login, flask_wtf, openpyxl, pandas, xlrd, reportlab, docx" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies ^(first run needs internet^)...
  "venv\Scripts\python.exe" -m pip install --upgrade pip
  "venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 ( echo [ERROR] Dependency installation failed. Check your internet connection. & pause & exit /b 1 )
)

echo.
echo Opening http://127.0.0.1:5000 in your browser. Press Ctrl+C in this window to stop the server.
start "" "http://127.0.0.1:5000"
"venv\Scripts\python.exe" app.py
pause
