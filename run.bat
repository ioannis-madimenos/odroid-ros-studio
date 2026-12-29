@echo off
rem Start ODROID ROS Studio without installing it (the first run sets up .venv).
rem   run.bat            desktop window
rem   run.bat --browser  open in your web browser instead
setlocal
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
%PY% studio.py %*
if not "%errorlevel%"=="0" pause
