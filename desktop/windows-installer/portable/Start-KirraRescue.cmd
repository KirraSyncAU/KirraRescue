@echo off
rem KirraRescue PORTABLE - no installation, no registry, nothing copied
rem to Program Files / ProgramData. Config and data live beside this
rem folder in data\. Delete the folder to remove KirraRescue completely.
rem
rem   Start-KirraRescue.cmd          normal start (no admin prompt)
rem   Start-KirraRescue.cmd admin    elevate ONLY for raw-disk work
rem                                  (image / clone / recovery / wipe)
setlocal EnableExtensions
echo ==================================================
echo  KirraRescue portable - no EXE, no install, NO login
echo  Portal: http://127.0.0.1:8772/  (local only)
echo ==================================================
cd /d "%~dp0"
set "KIRRARESCUE_DATA=%~dp0data"
set "KIRRARESCUE_PORTABLE=1"
rem Portable = no login, local-only 127.0.0.1. Optional lock: Settings > Portable lock.
if not exist "%KIRRARESCUE_DATA%" mkdir "%KIRRARESCUE_DATA%"
rem --- Python check (honest: Python is NOT embedded in this zip) ---
rem Order: python\python.exe beside this file (drop-in embeddable
rem Python works), py launcher, python on PATH, per-user install.
rem If none: try winget user-scope install (no admin), else explain.
set "PY="
if exist "%~dp0python\python.exe" set "PY=%~dp0python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY (
  echo Python 3.11+ 64-bit was not found - KirraRescue portable needs it.
  echo Python is not embedded in this zip. Trying winget user install ^(no admin^)...
  where winget >nul 2>nul
  if %errorlevel%==0 (
    winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  )
)
if not defined PY (
  echo.
  echo Could not find or install Python automatically.
  echo Install Python 3.12 64-bit from https://www.python.org/downloads/
  echo tick "Add python.exe to PATH", then double-click this file again.
  echo Or unzip the Windows embeddable Python into a python\ folder here.
  pause
  exit /b 1
)
echo Python found: %PY%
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
