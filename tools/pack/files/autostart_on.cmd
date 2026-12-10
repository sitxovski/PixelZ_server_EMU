@echo off
rem Run the server in the background at every Windows logon (scheduled task "PixelzServer") and start it now.
rem Run as administrator and add  -AtBoot  to start at boot instead (before anyone logs on).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_server_task.ps1 %*
pause
