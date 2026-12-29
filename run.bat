@echo off
rem Start ODROID ROS Studio without installing it (the first run sets up .venv).
rem   run.bat            desktop window
rem   run.bat --browser  open in your web browser instead
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" studio.py %*
) else (
  where py >nul 2>nul && (py -3 studio.py %*) || (python studio.py %*)
)
if errorlevel 1 pause
