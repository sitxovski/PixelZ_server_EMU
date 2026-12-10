@echo off
rem Pixelz game server runner for the Windows scheduled task "PixelzServer".
rem Runs server\run.py with the project venv and restarts it if it exits.
rem Output: server\data\logs\service.log (moved to service.log.1 at ~20 MB on restart).
setlocal
cd /d "%~dp0.."
set PYTHONUNBUFFERED=1
set PYTHONIOENCODING=utf-8
if not exist server\data\logs mkdir server\data\logs
set LOG=server\data\logs\service.log
:loop
for %%F in (%LOG%) do if %%~zF GTR 20000000 move /y %LOG% %LOG%.1 >nul
echo === %date% %time% starting server === >> %LOG%
".venv\Scripts\python.exe" -I server\run.py >> %LOG% 2>&1
echo === %date% %time% server exited (code %errorlevel%), restarting in 5 s === >> %LOG%
timeout /t 5 /nobreak >nul
goto loop
