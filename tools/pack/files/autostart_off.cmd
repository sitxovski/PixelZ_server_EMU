@echo off
rem Stop the background server and remove the "PixelzServer" scheduled task.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_server_task.ps1 -Remove
pause
