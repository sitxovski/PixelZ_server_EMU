@echo off
rem Background runner for the "PixelzServer" scheduled task (autostart_on.cmd): starts the server with the
rem portable Python and restarts it 5 s after any exit. Log: server\data\logs\service.log (rotated at ~20 MB).
setlocal
cd /d "%~dp0.."
call "%~dp0..\settings.cmd"
set PYTHONUNBUFFERED=1
set PYTHONIOENCODING=utf-8
if not exist server\data\logs mkdir server\data\logs
set LOG=server\data\logs\service.log
:loop
for %%F in (%LOG%) do if %%~zF GTR 20000000 move /y %LOG% %LOG%.1 >nul
echo === %date% %time% starting server === >> %LOG%
"python\python.exe" -I server\run.py >> %LOG% 2>&1
echo === %date% %time% server exited (code %errorlevel%), restarting in 5 s === >> %LOG%
timeout /t 5 /nobreak >nul
goto loop
