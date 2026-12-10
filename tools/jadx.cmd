@echo off
rem jadx CLI wrapper: system JAVA_HOME points to a missing JDK, so pin the installed JDK 21 here.
set "JAVA_HOME=C:\Program Files\Eclipse Adoptium\jdk-21.0.6.7-hotspot"
call "%~dp0..\vendor\jadx\bin\jadx.bat" %*
