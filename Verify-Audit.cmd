@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0Laptop.ps1" -VerifyArchive
if errorlevel 1 (
 echo Could not verify the local audit archive. Keep the original files for diagnosis.
 pause
 exit /b 1
)
pause
