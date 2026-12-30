# KirraRescue-Portable.exe builder (PyInstaller onefile, requireAdministrator).
# Called by Build-All.cmd; also runnable alone on Windows.
# Output: downloads\KirraRescue-Portable.exe (+ .sha256). Auto-installs
# PyInstaller into the user Python if missing - no manual step.
# Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
# Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
param([string]$Version = "", [string]$Python = "")
$ErrorActionPreference = "Stop"
$Here = Split-Path $PSCommandPath -Parent
$Root = (Resolve-Path (Join-Path $Here "..\..")).Path
if (-not $Version) { $Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim() }
$Downloads = Join-Path $Root "downloads"
New-Item -ItemType Directory -Force $Downloads | Out-Null
if (-not $Python) {
  foreach ($cand in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
                      "$env:ProgramFiles\Python312\python.exe")) {
    if (Test-Path $cand) { $Python = $cand; break } }
  if (-not $Python) { $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { $Python = $c.Source } }
}
if (-not $Python) { throw "Python 3.12 not found - run Build-All.cmd (auto-installs) or install from python.org" }
Write-Host "Building KirraRescue-Portable.exe v$Version with $Python ..."
& $Python -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) {
  Write-Host "PyInstaller missing - installing (pip, user scope)..."
  & $Python -m pip install --user --upgrade pyinstaller
  if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }
}
$Work = Join-Path $env:TEMP "KirraRescue-portable-exe-build"
& $Python -m PyInstaller --noconfirm --clean `
  --distpath $Downloads --workpath $Work `
  (Join-Path $Here "KirraRescue-Portable.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }
$Exe = Join-Path $Downloads "KirraRescue-Portable.exe"
if (-not (Test-Path $Exe)) { throw "Portable EXE not created: $Exe" }
$Hash = (Get-FileHash $Exe -Algorithm SHA256).Hash.ToLower()
Set-Content "$Exe.sha256" "$Hash  KirraRescue-Portable.exe"
Write-Host "PORTABLE EXE OK: $Exe"
Write-Host "sha256: $Hash"
Write-Host "Double-click: UAC once (requireAdministrator), tray + browser, NO login."
