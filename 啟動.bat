@echo off
cd /d "%~dp0"
title AirRestore
if not exist ".venv\Scripts\python.exe" (
  echo [AirRestore] .venv not found. Please set up the environment first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m airrestore.server
echo.
echo [AirRestore] Server stopped. Press any key to close.
pause >nul
