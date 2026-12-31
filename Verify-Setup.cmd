@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH="
python -I check_install.py wheels
if errorlevel 1 (
 echo Verification failed. Capture the error without sharing personal paths or credentials.
 pause
 exit /b 1
)
echo Setup verified. Record this result and your Windows and Python versions.
pause
