# KirraRescue Windows PORTABLE zip builder (Rasel: portable as well).
# Stages KirraRescue-Portable-<version>\ with tray ps1, app modules,
# assets, LICENSE, VERSION, Start-KirraRescue.cmd (auto-elevate only
# when needed: "admin" argument / tray admin item), README, and data\
# beside the folder. No installation, no registry. Zips to
# downloads\KirraRescue-Portable-<version>.zip + .sha256.
# Called by Build-All.cmd; also runnable alone on Windows.
# Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
# Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
param([string]$Version = "")
$ErrorActionPreference = "Stop"
$Here = Split-Path $PSCommandPath -Parent
$Root = (Resolve-Path (Join-Path $Here "..\..")).Path
if (-not $Version) { $Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim() }
$Downloads = Join-Path $Root "downloads"
New-Item -ItemType Directory -Force $Downloads | Out-Null
$FolderName = "KirraRescue-Portable-$Version"
$StageRoot = Join-Path $env:TEMP "kirrarescue-portable-stage"
$Stage = Join-Path $StageRoot $FolderName
if (Test-Path $StageRoot) { Remove-Item $StageRoot -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $Stage "assets") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $Stage "data") | Out-Null

$Modules = @("app.py", "account_recovery.py", "recovery.py", "windows_engine.py", "boot_usb.py",
             "storage_module.py", "preinstall.py", "preinstall_images.py", "preinstall_drivers.py", "preinstall_kirraapps.py", "preinstall_essential8.py", "preinstall_kirrasecure.py", "postinstall.py", "oem_builder.py", "image_restore.py",
             "browse_sources.py", "windows_iso.py", "portable_package.py")
foreach ($m in $Modules) {
  $src = Join-Path $Root $m
  if (-not (Test-Path $src)) { throw "Missing app module: $src" }
  Copy-Item $src (Join-Path $Stage $m)
}
Copy-Item (Join-Path $Root "desktop\windows\KirraRescueTray.ps1") $Stage
Copy-Item (Join-Path $Here "kirrarescue.ico") $Stage
Copy-Item (Join-Path $Root "assets\icon.png") (Join-Path $Stage "assets")
Copy-Item (Join-Path $Root "assets\boot-icon.png") (Join-Path $Stage "assets")
Copy-Item (Join-Path $Root "LICENSE") $Stage
Copy-Item (Join-Path $Root "VERSION") $Stage
Copy-Item (Join-Path $Here "portable\Start-KirraRescue.cmd") $Stage
Copy-Item (Join-Path $Here "portable\README.txt") $Stage
Set-Content (Join-Path $Stage "portable.flag") "portable: no login, local-only 127.0.0.1, data beside folder (optional lock in Settings)"
Set-Content -Path (Join-Path $Stage "data\README.txt") -Value @"
KirraRescue portable data lives here, beside the app folder:
config.json (hashed login), journal, exports, rclone.conf (0600-style
secrets, never shown in browser). Carry the whole folder on USB and
your settings travel with it. Delete the folder to remove everything.
"@

# Portable audit: required files present, Start script wires data\
# beside the folder, and no install/registry commands anywhere.
$Required = @("Start-KirraRescue.cmd", "README.txt", "KirraRescueTray.ps1",
              "kirrarescue.ico", "LICENSE", "VERSION", "assets\icon.png",
              "assets\boot-icon.png", "data\README.txt") + $Modules
foreach ($rel in $Required) {
  if (-not (Test-Path (Join-Path $Stage $rel))) { throw "Portable audit missing: $rel" }
}
$StartText = Get-Content (Join-Path $Stage "Start-KirraRescue.cmd") -Raw
foreach ($needle in @("data", "KirraRescueTray.ps1", "KIRRARESCUE_DATA", "-Portable", "KIRRARESCUE_PORTABLE")) {
  if ($StartText -notmatch [regex]::Escape($needle)) {
    throw "Portable audit: Start-KirraRescue.cmd missing $needle wiring" }
}
foreach ($bad in @("reg add", "msiexec", "New-Service", "sc.exe create", "schtasks /create")) {
  if ($StartText -match [regex]::Escape($bad)) {
    throw "Portable audit: forbidden install/registry command in Start script: $bad" }
}
$StagedVersion = (Get-Content (Join-Path $Stage "VERSION") -Raw).Trim()
if ($StagedVersion -ne $Version) { throw "Portable audit: VERSION $StagedVersion != $Version" }

# SHA256SUMS inside the zip so users can verify every file.
$sums = Get-ChildItem $Stage -Recurse -File | ForEach-Object {
  $rel = $_.FullName.Substring($Stage.Length + 1).Replace("\", "/")
  "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $rel"
}
Set-Content -Path (Join-Path $Stage "SHA256SUMS.txt") -Value $sums

$Zip = Join-Path $Downloads "$FolderName.zip"
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Compress-Archive -Path $Stage -DestinationPath $Zip -CompressionLevel Optimal
$Hash = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
Set-Content -Path "$Zip.sha256" -Value "$Hash  $FolderName.zip"
Remove-Item $StageRoot -Recurse -Force
Write-Host "PORTABLE OK: $Zip"
Write-Host "sha256: $Hash"
Write-Host "Unzip anywhere, double-click Start-KirraRescue.cmd - no install, no registry."
