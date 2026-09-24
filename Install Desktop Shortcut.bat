@echo off
rem One-time setup: puts a Toolshed shortcut on your Desktop.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher\install_shortcut.ps1"
echo.
pause
