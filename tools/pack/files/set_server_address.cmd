@echo off
rem Point the APKs in apk\ at your server address (re-signs one split). Usage:
rem   set_server_address.cmd                 (asks)
rem   set_server_address.cmd 192.168.1.20    (port 8080)
rem   set_server_address.cmd 192.168.1.20:9000
setlocal
cd /d "%~dp0"
"python\python.exe" -I tools\set_server_address.py %*
if "%~1"=="" pause
