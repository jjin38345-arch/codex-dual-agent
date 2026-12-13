@echo off
python -B -X utf8 "%~dp0scripts\deploy.py" install
if errorlevel 1 (pause & exit /b 1)
echo Installed. Reload both plugins and review hooks in Codex.
pause
