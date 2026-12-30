@echo off
rem KirraRescue PORTABLE - no installation, no registry, nothing copied
rem to Program Files / ProgramData. Config and data live beside this
rem folder in data\. Delete the folder to remove KirraRescue completely.
rem
rem   Start-KirraRescue.cmd          normal start (no admin prompt)
rem   Start-KirraRescue.cmd admin    elevate ONLY for raw-disk work
rem                                  (image / clone / recovery / wipe)
setlocal EnableExtensions
cd /d "%~dp0"
set "KIRRARESCUE_DATA=%~dp0data"
set "KIRRARESCUE_PORTABLE=1"
rem Portable = no login, local-only 127.0.0.1. Optional lock: Settings > Portable lock.
if not exist "%KIRRARESCUE_DATA%" mkdir "%KIRRARESCUE_DATA%"
if /i "%~1"=="admin" goto :admin
echo Starting KirraRescue portable tray (no admin needed for browse,
echo Pre-Install, ISO browse/export and custom ISO)...
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0KirraRescueTray.ps1" -Portable -InstallDir "%~dp0" -DataDir "%KIRRARESCUE_DATA%" -Open
echo Tray icon is near the clock (click the ^ arrow if hidden).
echo Portal opens in your browser once the local service answers.
exit /b 0
:admin
net session >nul 2>nul
if %errorlevel% neq 0 (
  echo Requesting Administrator rights for raw-disk work only...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList 'admin' -Verb RunAs"
  exit /b
)
echo Starting KirraRescue portable as Administrator (raw-disk mode).
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0KirraRescueTray.ps1" -Portable -InstallDir "%~dp0" -DataDir "%KIRRARESCUE_DATA%" -Open
exit /b 0
