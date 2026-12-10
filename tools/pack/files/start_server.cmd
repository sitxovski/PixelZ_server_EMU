@echo off
rem Start the Pixelz game server in this window (close the window or press Ctrl+C to stop it).
setlocal
cd /d "%~dp0"
call "%~dp0settings.cmd"
set PYTHONIOENCODING=utf-8
title Pixelz server - port %PIXELZ_PORT%
echo Pixelz server: http://localhost:%PIXELZ_PORT%/   admin: http://localhost:%PIXELZ_PORT%/admin/
echo The APKs point at:
type apk\SERVER_ADDRESS.txt
echo.
"python\python.exe" -I server\run.py
echo.
echo Server stopped (exit code %errorlevel%).
pause
