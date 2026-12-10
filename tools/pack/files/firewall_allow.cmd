@echo off
rem Allow incoming connections to the server port in Windows Firewall (asks for administrator rights).
setlocal
cd /d "%~dp0"
call "%~dp0settings.cmd"
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
netsh advfirewall firewall delete rule name="Pixelz server" >nul 2>&1
netsh advfirewall firewall add rule name="Pixelz server" dir=in action=allow protocol=TCP localport=%PIXELZ_PORT%
pause
