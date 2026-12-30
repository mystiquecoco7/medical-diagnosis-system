@echo off
setlocal
set "MMADS_START_ARGS="
if /i "%~1"=="--no-browser" set "MMADS_START_ARGS=-NoBrowser"
if /i "%~1"=="--check" set "MMADS_START_ARGS=-CheckOnly"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_windows.ps1" %MMADS_START_ARGS%
set "MMADS_EXIT_CODE=%ERRORLEVEL%"
if "%MMADS_EXIT_CODE%"=="0" exit /b 0
if "%MMADS_START_ARGS%"=="" pause
exit /b %MMADS_EXIT_CODE%
