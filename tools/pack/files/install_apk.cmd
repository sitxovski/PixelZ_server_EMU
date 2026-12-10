@echo off
rem Install the 4 APKs on a phone connected by USB (USB debugging on). Keeps game data when updating.
setlocal
cd /d "%~dp0"
set ADB=tools\adb\adb.exe
if not exist "%ADB%" set ADB=adb
echo Server address in these APKs:
type apk\SERVER_ADDRESS.txt
"%ADB%" start-server >nul 2>&1
"%ADB%" devices
echo Installing (about 1.8 GB, this takes a few minutes)...
"%ADB%" install-multiple -r apk\base.apk apk\split_config.arm64_v8a.apk apk\split_UnityDataAssetPack.apk apk\split_UnityStreamingAssetsPack.apk
if errorlevel 1 (
  echo.
  echo Install FAILED. If the error says INSTALL_FAILED_UPDATE_INCOMPATIBLE, a copy of the game signed with another
  echo key is installed: uninstall it first ^(this deletes its local data^).
) else (
  echo Installed.
)
pause
