@echo off
powershell.exe -NoProfile -File "%~dp0install.ps1"
if errorlevel 1 (pause & exit /b 1)
echo Installed. Reload both plugins and review hooks in Codex.
pause
