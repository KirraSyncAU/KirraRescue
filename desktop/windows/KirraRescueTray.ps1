# KirraRescue tray app - native Windows, opens KirraRescue in browser.
# Menu: Open / Status / Connect to server / Use local / Start-Stop local
# service / Help-About / Copy system info / Exit.
# Same proven pattern as KirraWatch/KirraBackup tray: ASCII-only script
# (PowerShell 5.1 misreads UTF-8 without BOM), icon beside script,
# config in ProgramData\KirraRescue, auto-start at logon (HKLM Run).
# PORTABLE mode (-Portable, from Start-KirraRescue.cmd in the portable
# zip): no installation, no registry, config/data beside the folder in
# data\, elevation only when the user picks the admin menu item.
param(
  [string]$InstallDir = "",
  [string]$DataDir = "",
  [switch]$Portable,
  [switch]$Open
)
if (-not $InstallDir) { $InstallDir = Split-Path $PSCommandPath -Parent }
if (-not $DataDir) {
  if ($Portable) { $DataDir = Join-Path $InstallDir "data" }
  else { $DataDir = Join-Path $env:ProgramData "KirraRescue" }
}
$script:Version = "0.6.11"
try { $vf = Join-Path $InstallDir "VERSION"
      if (Test-Path $vf) { $script:Version = (Get-Content $vf -Raw).Trim() } } catch {}
New-Item -ItemType Directory -Force $DataDir | Out-Null
$logFile = Join-Path $DataDir "kirrarescue-tray.log"
$cfgFile = Join-Path $DataDir "tray-config.json"
trap { "$(Get-Date -Format o) $_" | Add-Content $logFile; continue }
$script:mutex = New-Object System.Threading.Mutex($false, "KirraRescueTray")
$script:AlreadyRunning = -not $script:mutex.WaitOne(0)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, Microsoft.VisualBasic
$iconPath = Join-Path $InstallDir "kirrarescue.ico"
$LocalUrl = "http://127.0.0.1:8772/"
function Load-Cfg {
  $c = @{ server_url = ""; mode = "local" }
  try { $j = Get-Content $cfgFile -Raw | ConvertFrom-Json
        $c.server_url = [string]$j.server_url; $c.mode = [string]$j.mode } catch {}
  return $c
}
function Save-Cfg($c) { $c | ConvertTo-Json | Set-Content $cfgFile }
function Normalize-Url($t) {
  $t = ([string]$t).Trim().TrimEnd("/")
  if (-not $t) { return "" }
  if ($t -notmatch "://") {
    if ($t.EndsWith(":8481")) { $t = "https://$t" } else { $t = "http://$t" }
  }
  $u = [Uri]$t
  if (-not $u.Host) { return "" }
  $port = $u.Port
  if ($u.Scheme -eq "http" -and $u.IsDefaultPort) { $port = 8772 }
  if ($u.Scheme -eq "https" -and $u.IsDefaultPort) { return "https://$($u.Host)/" }
  return "$($u.Scheme)://$($u.Host):$port/"
}
function Target-Url { $c = Load-Cfg
  if ($c.mode -eq "remote" -and $c.server_url) { $n = Normalize-Url $c.server_url; if ($n) { return $n } }
  return $LocalUrl }
function Get-KirraIcon {
  try { if (Test-Path $iconPath) { return New-Object System.Drawing.Icon($iconPath) } } catch {}
  return [System.Drawing.SystemIcons]::Shield }
$notify = New-Object System.Windows.Forms.NotifyIcon
$notify.Icon = Get-KirraIcon; $notify.Text = "KirraRescue"; $notify.Visible = $true
function Show-Msg($title, $text) {
  $notify.BalloonTipTitle = $title; $notify.BalloonTipText = $text; $notify.ShowBalloonTip(6000) }
function Health {
  $url = Target-Url
  try { $r = Invoke-RestMethod -Uri ($url + "health") -TimeoutSec 5
        if ($r.app -eq "KirraRescue") { return "KirraRescue $($r.version) answering ($url)." }
        return "Something answered at $url but it is not KirraRescue." }
  catch { return "KirraRescue not answering ($url): $($_.Exception.Message). Start local service or check server address." } }
function Local-Running {
  try { $r = Invoke-RestMethod -Uri ($LocalUrl + "health") -TimeoutSec 3; return ($r.app -eq "KirraRescue") }
  catch { return $false } }
function Find-Python {
  foreach ($cand in @((Join-Path $InstallDir "python\pythonw.exe"), (Join-Path $InstallDir "python\python.exe"))) {
    if (Test-Path $cand) { return $cand } }
  foreach ($name in @("pythonw.exe", "python.exe")) {
    $c = Get-Command $name -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { return $c.Source } }
  foreach ($v in @("314","313","312","311")) {
   foreach ($d in @("$env:LOCALAPPDATA\Programs\Python\Python$v",
                   "$env:ProgramFiles\Python$v")) {
    $cand = Join-Path $d "pythonw.exe"
    if (Test-Path $cand) { return $cand } } }
  return "" }
function Start-Local([switch]$Elevate) {
  if (-not $Portable) {
    $svc = Get-Service KirraRescue -ErrorAction SilentlyContinue
    if ($svc) { Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -Command Start-Service KirraRescue"
                Show-Msg "KirraRescue" "Start requested (admin prompt)."; return } }
  $app = Join-Path $InstallDir "app.py"
  $portableExe = Join-Path $InstallDir "KirraRescue-Portable.exe"
  if ($Portable -and -not (Test-Path $app) -and (Test-Path $portableExe)) {
    Start-Process $portableExe -WorkingDirectory $InstallDir
    Show-Msg "KirraRescue" "Portable EXE starting (UAC once, no login) on $LocalUrl."; return }
  $py = Find-Python
  if (-not (Test-Path $app)) {
    Show-Msg "KirraRescue" "app.py not found beside tray. Use Connect to KirraNAS / Rescue server."; return }
  if (-not $py) {
    Show-Msg "KirraRescue" "Python 3.12 not found - local service needs it. Install: winget install -e --id Python.Python.3.12  (or use Connect to server, no Python needed)."
    return }
  $env:KIRRARESCUE_DATA = $DataDir
  if ($Portable) { $env:KIRRARESCUE_PORTABLE = "1" }
  "$(Get-Date -Format o) start-local py=$py app=$app data=$DataDir elevate=$Elevate" | Add-Content $logFile
  if ($Elevate) {
    # Elevate ONLY for raw disk access (PhysicalDrive image/clone/recovery).
    Start-Process $py -Verb RunAs -ArgumentList "`"$app`" --port 8772" -WorkingDirectory $InstallDir -WindowStyle Hidden
    Show-Msg "KirraRescue" "Local Rescue service starting as admin on $LocalUrl (accept the admin prompt)." }
  else {
    $errLog = Join-Path $DataDir "kirrarescue-service.err.log"
    Start-Process $py -ArgumentList "`"$app`" --port 8772" -WorkingDirectory $InstallDir -WindowStyle Hidden -RedirectStandardError $errLog
    Show-Msg "KirraRescue" "Local Rescue service starting on $LocalUrl (no admin - browse/Pre-Install/ISO work; use admin item for raw disks)." } }
function Wait-LocalHealth([int]$Seconds = 30) {
  for ($i = 0; $i -lt ($Seconds * 2); $i++) {
    if (Local-Running) { return $true }
    Start-Sleep -Milliseconds 500 }
  return (Local-Running) }
function Open-KirraRescue {
  # Local mode: start service first and WAIT for /health before opening
  # browser, so user never lands on 404/connection-refused (31 Dec 2026).
  $c = Load-Cfg
  if ($c.mode -ne "remote") {
    if (-not (Local-Running)) {
      Show-Msg "KirraRescue" "Starting local Rescue service, waiting for it to answer..."
      Start-Local
      if (-not (Wait-LocalHealth 30)) {
        "$(Get-Date -Format o) open: local health timeout" | Add-Content $logFile
        [System.Windows.Forms.MessageBox]::Show(
          "KirraRescue local service did not answer at $LocalUrl.`n`nCheck the logs in:`n$DataDir`n(kirrarescue-tray.log and kirrarescue-service.err.log)`n`nOr right-click the tray icon and choose 'Start local Rescue service (admin - raw disks)'.",
          "KirraRescue did not open") | Out-Null
        return } } }
  "$(Get-Date -Format o) open: $(Target-Url)" | Add-Content $logFile
  Start-Process (Target-Url) }
function Stop-Local {
  $svc = $null
  if (-not $Portable) { $svc = Get-Service KirraRescue -ErrorAction SilentlyContinue }
  if ($svc) { Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -Command Stop-Service KirraRescue -Force"
              Show-Msg "KirraRescue" "Stop requested (admin prompt)."; return }
  Get-Process KirraRescue-Portable -ErrorAction SilentlyContinue | Stop-Process -Force
  Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*app.py*8772*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  Show-Msg "KirraRescue" "Local Rescue service stopped." }
function Show-About {
  $mode = if ($Portable) { "Portable (no install, data beside folder)" } else { "Installed" }
  $text = "KirraRescue $($script:Version)`nBuild: $($script:Version) - $mode`n`nConcept, idea and project management - Rasel Mahmud (founder).`nDevelopers: Ashi and Arizrah.`nMIT. Copyright contact: KirraSyncAU@gmail.com`n`nGitHub: https://github.com/KirraSyncAU/KirraRescue`nKirraSyncAU: https://github.com/KirraSyncAU`nReleases / updates: https://github.com/KirraSyncAU/KirraRescue/releases`nChangelog: https://github.com/KirraSyncAU/KirraRescue/blob/main/CHANGELOG.md`nReport an issue: https://github.com/KirraSyncAU/KirraRescue/issues"
  [System.Windows.Forms.MessageBox]::Show($text, "About KirraRescue") | Out-Null }
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$add = { param($label, $action) $i = $menu.Items.Add($label); $i.Add_Click($action) }
& $add "Open KirraRescue" { Open-KirraRescue }
& $add "Status" { Show-Msg "KirraRescue status" (Health) }
& $add "Connect to KirraNAS / Rescue server..." {
  $c = Load-Cfg
  $val = [Microsoft.VisualBasic.Interaction]::InputBox(
    "Server address (e.g. 192.168.1.5, nas.local:8772, https://nas:8481). Blank = local service. Sign-in happens in the browser (Rescue login, or KirraNAS SSO).",
    "Connect to KirraNAS / Rescue server", $c.server_url)
  if ($null -ne $val) {
    if ($val.Trim()) { $c.server_url = Normalize-Url $val; $c.mode = "remote" }
    else { $c.server_url = ""; $c.mode = "local" }
    Save-Cfg $c; Show-Msg "KirraRescue" ("Target: " + (Target-Url)) } }
& $add "Use local service" { $c = Load-Cfg; $c.mode = "local"; Save-Cfg $c
  Show-Msg "KirraRescue" "Using local service $LocalUrl" }
& $add "Start local Rescue service" { Start-Local }
& $add "Start local Rescue service (admin - raw disks)" { Start-Local -Elevate }
& $add "Stop local Rescue service" { Stop-Local }
& $add "Help - About KirraRescue" { Show-About }
& $add "Copy system info" {
  $info = "KirraRescue tray $($script:Version)`nComputer: $env:COMPUTERNAME`nWindows: $([System.Environment]::OSVersion.VersionString)`nTarget: $(Target-Url)`n(no passwords, tokens or secrets included)"
  [System.Windows.Forms.Clipboard]::SetText($info)
  Show-Msg "KirraRescue" "System info copied (no secrets)." }
& $add "Exit tray (service keeps running)" {
  $notify.Visible = $false; $notify.Dispose()
  try { $script:mutex.ReleaseMutex() } catch {}
  [System.Windows.Forms.Application]::Exit() }
$notify.ContextMenuStrip = $menu
$notify.Add_DoubleClick({ Open-KirraRescue })
"$(Get-Date -Format o) tray started pid=$PID user=$env:USERNAME alreadyRunning=$script:AlreadyRunning open=$Open" | Add-Content $logFile
if ($script:AlreadyRunning) {
  # Shortcut clicked while tray already running (often hidden near clock):
  # open the portal instead of exiting silently (portal-not-open bug).
  if ($Open) { Open-KirraRescue }
  $notify.Visible = $false; $notify.Dispose(); exit 0 }
Show-Msg "KirraRescue" "Tray icon running. If hidden, click the ^ arrow near the clock and drag KirraRescue out."
$timer = New-Object System.Windows.Forms.Timer; $timer.Interval = 15000
$timer.Add_Tick({ try { $notify.Icon = Get-KirraIcon; $notify.Visible = $true } catch {} })
$timer.Start()
if ($Open) { Open-KirraRescue }
[System.Windows.Forms.Application]::Run()
