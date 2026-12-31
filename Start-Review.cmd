@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH="
set "PY=.local\release-env\Scripts\python.exe"
if not exist "%PY%" set "PY=.venv\Scripts\python.exe"
"%PY%" review_session.py
if errorlevel 1 pause
