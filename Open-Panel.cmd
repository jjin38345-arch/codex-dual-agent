@echo off
if not exist "%USERPROFILE%\.codex-dual-agent\venv\Scripts\pythonw.exe" (echo Please install Dual Agent first. & pause & exit /b 1)
"%USERPROFILE%\.codex-dual-agent\venv\Scripts\pythonw.exe" -B -X utf8 "%USERPROFILE%\.codex-dual-agent\market\plugins\codex-dual-agent\entry.py" panel
