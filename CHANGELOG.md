## 0.6.11 — OEM Builder tab + portable EXE

- OEM Builder tab in KirraRescue: profiles (secrets stripped), Windows ISO browse/drag-drop/inspect/edition, full customisation parity, export destination, Preview plan, Build OEM ISO job progress/log/SHA256, built images list.
- Only KirraRescue is portable: KirraRescue-Portable.exe (UAC Administrator, tray+browser, no login, 127.0.0.1). KirraDeploy is installed on a PC/server/NAS to store and deploy images — no portable Deploy.

## 0.6.10 — portable EXE
- KirraRescue-Portable.exe: PyInstaller onefile spec, manifest requireAdministrator (UAC once), tray + browser opens straight in, portable NO login local-only, data beside EXE. Build-All outputs downloads\KirraRescue-Portable.exe. Direct portable ZIP with Start-KirraRescue.cmd + README, no BuildKit needed.

## 0.6.10 — 31 Dec 2026
- Portable = NO login (Rasel): portable zip/flag/env/--portable opens straight in, binds 127.0.0.1 only, data beside folder; optional Portable lock in Settings restores login. Installed/NAS unchanged: own login + KirraNAS SSO + ACL.

## 0.6.9 — 31 Dec 2026
- Branding pre-populated KirraSyncAU (manufacturer, GitHub support URL, KirraSyncAU@gmail.com), model/phone optional; OEM logo browse/drag-drop any image auto square 256x256 BMP in bundle/ISO/autounattend.

## 0.6.9 — 31 Dec 2026
- SOP card/list view toggle in header (▦ Cards default like Deploy Customize / ☰ List compact), persisted per browser (kirra-view); all card sections follow it.

## 0.6.7 — 31 Dec 2026
- Post-Install 🩹 Patch applications: winget upgrade list pick (search, select all/none, version → available), patch picked or all, schedule daily/weekly automatic patching (KirraRescue-PatchApps task), patch report counts + logs/patch-report.json/.txt, KirraWatch policy same.

## 0.6.6 — 31 Dec 2026
- ⭐ Post-Install portable mode (any PC, no install): debloat/customise/
  Essential Eight/KirraSecure/KirraWatch on already-installed Windows,
  install allowed apps pick list + patch apps (winget), uninstall
  detected apps (registry/Appx/winget, protected refused), Intune
  hash/enrol/skip, restore point first, preview/download script/apply
  with progress + transcript log.
- KirraWatch agent action/policy push: same `kirra-postinstall` policy
  JSON for patching + allowed install/uninstall, agent reports progress.
- postinstall.py packaged in EXE/MSI/portable/.deb; Help section 9b.

## 0.6.5
- Password strength meter always visible on sign-in as well as setup/reset/change: empty-state hint with 12+ characters Essential Eight recommendation, live Weak-Excellent bar as you type; token/secret fields excluded. Login SOP test assertions added for the sign-in strength hint.

## 0.6.4
- Build SOP login audit: password show/hide eye on every password field, confirm + strength meter on setup/reset, Essential Eight recommendation card on login, recovery/2FA guide. All Kirra apps.

# Changelog

## 0.6.3 — 31 Dec 2026
- Portal-not-open fix: Start-menu/portable shortcuts now pass -Open (start local service, wait /health, open browser); second tray launch opens portal instead of exiting silently on mutex; 'Open in browser' shortcut no longer opens URL without service; service stderr logged to kirrarescue-service.err.log; failure shows MessageBox with log path; Python 3.11-3.14 detection.

## 0.6.2 — 31 Dec 2026
- Windows local 404 fix: root aliases /index.html, /api/health; tray auto-starts local service and waits for health before opening browser. WiX one file per component explicit GUIDs.

## 0.6.1 — 31 Dec 2026
- account_recovery.py now packaged in EXE/MSI/portable installers (was missing, recovery silently disabled in installed app). BuildKit source audit test added.

## 0.5.9 — KirraSecure agent MSI/update architecture + optional defaults
- KirraSecure + KirraWatch agent: **optional, ticked by default** in
  Pre-Install, untick either to skip (untick in Apps list or KirraSecure
  section both honoured; untick-all no longer re-ticks).
- KirraSecure install modes MSI (recommended) / portable ZIP / script-only,
  service KirraSecureAgent + tray, GitHub KirraSyncAU/KirraSecure releases.
- Filtering lists auto-update daily from GitHub manifest + Spamhaus DROP /
  FireHOL L1 / IPsum / HaGeZi, signed manifest + SHA256 verify, staging,
  rollback to last-good, offline cache, local allowlist always wins,
  KirraWatch server policy pull. UI guide/status + policy controls.

## 0.5.8 — Pre-Install Customize Wallpaper / Lock / Logon images (Rasel)
- **Visual image slots** in Customize — Theme/Taskbar/Start/Explorer/
  Wallpaper-Lock-Logon (Pre-Install + Windows tab, left submenu
  🖼 Wallpaper/Lock/Logon): separate **desktop wallpaper** and
  **lock screen / logon** slots with 16:9 preview, plus **Use same
  image for wallpaper + lock/logon** toggle.
- **Browse three ways**: server/NAS safe-root path browser, this
  computer picker + drag-drop upload with progress bar, network/rclone
  remote browse + fetch path. Clear button per slot.
- **Validate + auto resize**: format checked by content (JPG/PNG/WebP/
  BMP/GIF), 25 MB cap, minimum 320x180, 40 MP safety cap; centre-crop +
  resize to **1920x1080 JPG (also PNG)**. Python **Pillow** when
  available (install.sh now installs python3-pil); without it a
  pure-Python PNG path still resizes and a plain install message
  explains JPG/other formats need Pillow — never a fake resize.
- **Stored in required folders**: `KirraPreInstall/assets/wallpaper.jpg`
  + `lockscreen.jpg` (+ PNG) in boot bundle; custom ISO `$OEM$` lands
  `C:\Windows\Web\Wallpaper\Kirra\` and
  `C:\Windows\System32\oobe\info\backgrounds\backgroundDefault.jpg`,
  plus `C:\KirraDeploy\assets` for first-boot. First-boot/customize
  scripts set desktop wallpaper (fill) and the lock-screen registry
  policy (`HKLM\SOFTWARE\Policies\Microsoft\Windows\Personalization`
  LockScreenImage + PersonalizationCSP). New custom-ISO option
  🖼 images (default on); checklist summary shows image state.
- **Drivers drag-drop/browse**: folder/zip drag-drop, server/NAS
  browse, this-computer files/folder picker, network/rclone fetch;
  expected .inf/.sys/.cat + .exe/.msi/.cab/.zip (zip safely unpacked,
  counts/warnings/gauges); brand-website collect instructions + links
  (HP/Dell/Lenovo/Acer/ASUS/MSI/Surface/Samsung/Intel). Automate after
  installation: first-boot pnputil INF install + CAB expand + EXE/MSI
  installers, Windows Update driver search/install, brand support
  agent + winget, missing-driver report
  (C:\KirraDeploy\logs\missing-drivers.txt); DISM ISO injection
  commands in bundle (KirraDrivers/inject-drivers-dism.cmd), honest
  folder+pnputil when DISM/wimlib unavailable.
- **Screensaver + login user icon**: custom .scr browse/drag-drop
  (MZ-validated, 50 MB, trusted-source warning) or lock-image
  slideshow screensaver, timeout minutes, registry SCRNSAVE.EXE/
  ScreenSaveTimeOut/secure-on-resume; user icon browse/drag-drop,
  auto square centre-crop PNG 32–448, account pictures folder +
  registry Image32–Image448 + default user/guest picture. Guide limits
  on both cards.
- **Kirra apps optional**: KirraWatch agent (default) + Backup/Rescue/
  Deploy/NVR toggles; upload latest MSI browse/drag-drop/server, or
  default pull latest from GitHub KirraSyncAU releases (job progress);
  server URL + token masked (build-time only, never stored); first-boot
  silent install progress/log, agent config ProgramData + registry +
  MSI properties, GitHub download fallback at first boot.
- **Essential Eight submenu**: suggest + apply ML1/ML2/ML3 (ML2
  suggested), 8 control cards (patch apps/OS, MFA, restrict admin,
  application control, macros, user hardening, backups) with plain
  guide, per-level settings, warnings/tradeoffs; autounattend/
  first-boot GPO-registry settings; summary report
  KirraPreInstall/essential-eight-report.txt. Honest limits: MFA
  enrolment, WDAC signing, central GPO/Intune, backup tests remain
  organisation tasks.
- **KirraSecure Firewall** (Rasel change: AV endpoint option removed;
  Defender stays Windows default, note only): Windows Firewall + DNS
  filtering/ad blocker, categories ads/trackers/malware/phishing/
  adult/gambling/social/gaming/streaming, app allow/block, allowlist,
  IP feeds Spamhaus DROP/FireHOL L1/IPsum (KirraSecure-Blocklist-*
  rules, capped), update schedule + category hours, KirraWatch
  report, guide. Plan: KirraPreInstall/kirrasecure-plan.txt.
- Tests: 131 (21 new: image fixture/resize/validation/bundle paths,
  drivers zip/counts/automation, Kirra apps GitHub/token rules,
  screensaver/icon, Essential Eight, KirraSecure, UI markers + JS syntax — generated PNG fixture resize to
  1920x1080 JPG/PNG, centre-crop, pure fallback, validation, bundle/OEM
  paths, same-image mirror, registry script, UI markers + JS syntax).

## 0.5.7 — Windows portable + ISO browse/export/custom ISO + Debloat/customisation submenus (Rasel)
- **Theme selector** (header, persisted): Kirra Purple/Dark/Light/Midnight/Teal. Status colours fixed green/yellow/red/blue badges in every theme.
- **Windows portable ZIP**: Build-All now produces Setup EXE + MSI +
  `KirraRescue-Portable-0.5.7.zip` (auto-installs all build tools as
  before). Portable folder: tray ps1, app modules, assets, LICENSE,
  VERSION, `Start-KirraRescue.cmd` (auto-elevate only when needed:
  `admin` argument / tray admin item for raw disks), config/data
  beside the folder in `data\`, no installation, no registry, README
  + SHA256SUMS. Needs Python 3.12 for the local service (tray says so
  plainly; connect-to-server mode needs none).
- **Pre-Install Windows ISO Browse & select** (was missing): visual
  source cards — server/NAS safe-root path browser API
  (`KIRRARESCUE_BROWSE_ROOTS`, traversal/symlink escapes refused),
  this-computer picker + drag-drop upload with progress/checksum
  (PC accessing the browser), network share + Kirra cloud share via
  browse_sources rclone remotes. ISO inspect: size, ISO9660/El Torito,
  Windows markers (setup.exe, install.wim/esd, etfsboot, efisys),
  warnings, optional sha256.
- **Export destination Browse & select**: server/NAS folder browser,
  this-computer save picker (`showSaveFilePicker`, download fallback),
  rclone network/cloud remote upload — export-plan API validates all.
- **Create bootable custom Windows ISO**: given your official Windows
  ISO + checklist (autounattend / ⭐ Debloat / drivers / apps /
  branding), tracked job with stage progress, output verify + sha256
  checksum file. Honest tool requirements: xorriso/genisoimage
  (NAS/Linux) or oscdimg/Windows ADK (Windows) to rebuild, DISM/wimlib
  only to service install.wim. Windows ISO is never bundled; source
  and existing outputs are never overwritten.
- **⭐ Debloat prominent Pre-Install step** (Rasel: didn't see it):
  tick lists with recommended defaults + live summary count —
  built-in apps, Windows capabilities, privacy/AI (Copilot/Recall/
  telemetry/widgets…), services. Applied via autounattend first-logon
  → first-boot.ps1, standalone debloat.ps1 in bundle/custom ISO.
- **Windows customisation submenus** (Pre-Install + OEM/Windows tab,
  left submenu SOP, each visual cards/toggles/recommended/summary):
  Debloat, Privacy/AI, Optimize/Performance/Power/Update, Customize
  Theme/Taskbar/Start/Explorer/Wallpaper-Lock-Logon, Region/Locale,
  Accounts/OOBE, Apps/WinGet, Drivers, Branding. Region/accounts/
  branding land in autounattend.xml; rest apply at first boot
  (customize.ps1 in bundle/custom ISO). Windows tab can save choices
  for Pre-Install or download debloat.ps1/customize.ps1.
- Tests: ISO inspect/export plan/custom ISO real xorriso build,
  portable audit, debloat/customise, UI markers, JS syntax.

## 0.5.5 — Full Build SOP audit (Rasel: follow SOP by default, every build)
- Audited every tab against the Kirra Build SOP and fixed all gaps in
  one pass: top main menu, left content submenu sticky independent
  scroll, floating dock (Menu/Action/Top), task/progress bar, visual
  cards/gauges/partition bars, favicon/title/header version →
  Help→About (repo/releases/changelog/issues/copy system info),
  Log Viewer graphics + filter, beginner guide on every tab
  (Advanced mode hides), drag-drop, mobile chips, loading
  skeleton + 12s timeout + Retry, standard agent token panel
  (Agent URL, use-existing warning, Generate NEW warning,
  copy/hide auto-hide 60s). Checklist: docs/SOP-CHECKLIST.md
  with screenshots in docs/screenshots/.


## 0.5.3 — Top main menu, left submenu (Rasel 23:18, loves the visual)
- Top first row = main menu. Left column = submenu of the selected
  page only (starred main first, relevant sections, click scrolls).
- Left submenu and Detected HDD rail (separate column, shown where
  relevant) sticky with independent scroll — page scroll never moves them.
- Mobile: top menu + submenu swipeable chips.

## 0.5.1 — Loading fix (Rasel: waiting to load)
- Page shell + skeleton/progress render instantly; data loads async.
- API calls time out at 12s with Retry card (never infinite Loading).
- Disk list cached 8s, lsblk capped 6s, stale list served on timeout;
  SMART capped 15s, storage discovery cached 15s / tools capped 6s,
  Pre-Install device detect capped 5s and no longer blocks dashboard.
- Hotplug poll guarded against overlap/hidden tab.

## 0.5.0 — Visual HDD column, drag-drop, full storage (Rasel feedback)
- Left column of detected HDD visual cards (model/serial/size/interface/
  badges/partition bar): drag onto Source/Destination/Browse/Recover/
  Image/Clone/Restore/Boot USB/Pool target boxes, click for action menu,
  card/list view toggle, rescan.
- Click disk or coloured partition segment: Browse, Image, Clone,
  Restore to, Recover, Partition expand/resize/move/create/delete/format,
  SMART, surface scan, storage pool, Boot USB.
- Full KirraNAS storage module in Rescue: ZFS/Btrfs pools, datasets/
  subvolumes, SMB/NFS shares, snapshots/rollback, scrub, add/replace
  disk, filesystem read-only check — guided plain-English wizards.
- Every change previewed as a plan (teaching steps, warnings, exact
  commands) and queued with undo-before-apply; destructive needs typed
  ERASE + disk serial; system/pool/mounted refused.
- Beginner mode default with teaching guides; Advanced mode toggle
  shows expert tools. Drag-drop files/ISOs/images in Browse/Boot USB.
## 0.4.9 — Boot USB wizard + visual standard
- Boot USB clear step wizard: 1 Detect USB (auto-refresh visual cards
  model/serial/size) 2 Select USB (card radio) 3 Create KirraBoot
  (typed ERASE+serial, progress, verify /ISO folder) 4 Add ISO
  (drag-drop / this computer / device path / Browse sources network+
  cloud, list/free space/delete/persistence) 5 Boot menu preview.
- All sections visual like KirraNAS Storage: disk cards donut/partition
  bar/badges/details, gauges, chips, progress bars, no plain lists.

## 0.4.8 — Browse sources (Rasel feedback)
- Browse button sources with SOP submenu: logged-in device drives (visual
  disk cards, serial, partitions, mounted browse/extract), this computer
  via browser file/folder picker (File System Access API + drag-drop +
  fallback, preview, copy to destination with progress; browser cannot
  read raw disks, stated plainly), network share via rclone
  (SMB/NFS/SFTP/FTP/WebDAV add/test/browse/download/upload progress),
  Kirra cloud share reusing KirraBackup Connected Remotes pattern
  (S3/Google Drive/OneDrive/Dropbox/Box, token panel, secrets stored only
  in rclone.conf 0600 and never shown back). Log Viewer journals remotes,
  transfers and this-computer copies. Includes 0.4.7 SOP visual UI.

## 0.4.7 — SOP visual UI (Rasel feedback)
- KirraWatch/Backup SOP layout: left main menu, starred relevant submenu, floating dock, bottom task/job bar with live progress bar %/speed/ETA.
- Visual HDD cards: icon, model, serial, size donut, interface/media badges, SMART verdict colour + temp/hours, partition visual bar + legend.
- Favicon shield, header version → Help/About, dashboard gauges, Log Viewer graphics, visual file/ISO/image cards, mobile wrap no horizontal drag.

## 0.4.6 — 30 Dec 2026
- Build auto-install standard (Rasel): Build-All.cmd auto-elevates admin, bootstraps winget/App Installer if missing, auto-installs Python, Inno Setup, .NET SDK, WiX, Git, VC++ runtime, refreshes PATH from registry, step progress [1/8]-[6/8], log, pause only at end/error. No manual install step.

## 0.4.3 — 30 Dec 2026
- Fix page stuck on "Loading…" with no admin setup form: JavaScript syntax errors in rendered page (apostrophe, browseMount quotes, newline joins). Added rendered-JS syntax test (node --check) + setup-form test.
- Windows Build-All fix: robust ISCC/Python/.NET/WiX detection (Program Files, Program Files (x86), %LOCALAPPDATA%\Programs, registry InstallLocation, PATH refresh from registry, where /r), winget machine-scope with user-scope fallback, winget exit codes shown, found tool paths echoed.

## 0.4.1 - 30 Dec 2026
- Windows BuildKit fix: LICENSE now included in kit (ISCC failed, empty
  downloads), Build-All.cmd pauses, echoes errors, logs to
  downloads\build.log, winget failures visible, source preflight.
## 0.4.0 - 30 Dec 2026
- Pre-Install Checklist in boot flow: device detect, BRAND-SERIAL computer
  name, brand support agent, Intune hash add-or-skip, first-boot winget
  apps/packs, summary; checklist + hash CSV saved for Deploy host.
  Guide: docs/PREINSTALL.md.
## 0.3.0 - 30 Dec 2026
- KirraBoot drag-and-drop multiboot USB (Rasel: one USB, many ISOs, no
  space wasted on a single-ISO disk): visible exFAT KIRRA_ISOS partition
  with /ISO folder + README.txt created by default. User drags .iso
  files into the ISO folder in Windows Explorer / Linux / macOS Finder,
  no app needed after creation; subfolders and spaces in names fine.
- Boot menu auto-discovery: GRUB script scans /ISO/*.iso (and
  subfolders) at boot and builds entries dynamically; saved static
  list is the fallback. App fallback layer: plugged-in KirraBoot USB is
  detected on hotplug, ISO folder scanned, saved menu regenerated with
  toast + Log Viewer entry, ISOs preserved.
- Boot USB tab: drag-drop zone + file picker upload into the ISO folder
  with progress bar + SHA-256, actual ISO list from the USB folder
  (rel path/size/kind/persistence sidecar), free space, delete,
  persistence sidecar (.dat next to ISO + /persistence copy).
- Create-write apply job (was preview only): Linux/NAS partition +
  format + grub-install UEFI/BIOS + /ISO folder + README + menu, then
  VERIFY partitions/folder/README/boot files before success is claimed;
  progress/log in task bar. Windows admin path Clear-Disk/diskpart +
  ISO folder + menu, honest "partial" if GRUB BOOTX64.EFI not installed
  yet (BIOS route is Linux/NAS). USB/removable only, typed ERASE +
  serial, internal/system/pool refused.
- Secure Boot still not Microsoft-signed (disable or future shim/MOK);
  Windows installer ISO boot still needs wimboot (deferred, plain in
  menu/README/UI). Installer ISOs user-supplied only, never bundled.
- Packaging fix: recovery/windows/boot modules now included in
  install.sh and Linux .deb. Tests 53/53 (9 new drag-drop/auto-discovery/
  apply mocked-command tests, no real USB wipe). Hardware boot test
  pending Rasel spare USB; nothing published.
## 0.2.0 - 30 Dec 2026
- Windows native engine (Rasel: do all suggested possible for Windows):
  tray + browser UI + local Windows service with admin elevation for raw
  disk access. Disk detection internal/USB/SD via PowerShell Storage
  cmdlets (Get-Disk/Get-PhysicalDisk/Get-Partition/Get-Volume) + WMI
  fallback, model/serial/size/interface/USB badge/HDD-SSD, partitions/
  drive letters, system protection, hotplug rescan. SMART/NVMe health
  via reliability counters + failure prediction, honest unavailable.
- Browse/extract NTFS/FAT/exFAT/ReFS, data-recovery carver on raw
  PhysicalDrive (admin), live image/clone VSS plan (EFI/MSR/Windows/
  Recovery, BitLocker suspend guidance), 250GB->1TB expand + BCD/EFI
  boot-fix plan, typed ERASE, system/mounted/smaller/same refused.
- Windows Tools tab: partition studio plans (create/delete/format/label/
  letter/resize/convert, preview first, move honestly unsupported),
  benchmark, TRIM (Optimize-Volume), secure wipe + certificate.
  ZFS/Btrfs/ext/GRUB/md-RAID plainly NAS/boot-ISO only in UI.
- KirraBoot multiboot USB creator: USB/removable only (internal/system/
  pool refused), typed ERASE + serial confirm, ESP/FAT32 boot + exFAT
  ISO data layout, GRUB2 UEFI+BIOS loopback menu (own branding), ISO
  library add/list/delete with SHA-256 verify, persistence file option,
  update/repair boot menu preserving ISOs, Secure Boot honest status
  (not Microsoft-signed; disable or future signed shim/MOK). Windows
  ISO boot needs wimboot (deferred, stated in menu/UI). Installer ISOs
  user-supplied only, never bundled.
- Tests 44/44 (9 Windows fixture + 6 Boot USB fixture, no real USB wipe).
  Windows hardware test pending Rasel desktop; no fake binaries.
## 0.1.3 - 30 Dec 2026
- Data Recovery scan v1 (Rasel): deleted / formatted-RAW / lost-partition /
  file-carving modes, Quick + Deep, on detected internal/USB/SD disk,
  partition or image file. Built-in clean-room signature carver
  (JPG/PNG/GIF/BMP/WebP/PDF/ZIP/GZ/7Z/RAR/MP4/MP3/WAV/SQLite) so it works
  without external tools; testdisk/photorec/debugfs etc used/noted when present.
- Live results: progress/speed/ETA, found by type, pause/resume/stop,
  preview mid-scan, filter, confidence + SHA-256. Save/export/import scan
  session, resume without rescanning. Recover selected/all to a different
  disk (enforced) with category folders + recovery report.
- Lost partition candidates with preview/reserve/ignore; NO partition
  table write in v1. Source read-only, state/recovered never on source.
- Tests 29/29 (7 new recovery fixture tests).
## 0.1.2 - 30 Dec 2026
- Disk detection strengthened (Rasel): internal SATA/SAS/NVMe, USB HDD/SSD/flash/
  enclosures, SD/MMC, virtual disks; loop/ram expert toggle. USB/Removable/
  System/Pool badges, protection reasons, human sizes, nested partitions.
- Rescan + 5s auto-refresh hotplug: new USB disk appears without restart,
  toast + Log Viewer journal entry. USB SMART SAT fallback with plain
  bridge-unavailable message. Read-only surface scan entry per disk.
- Clone safety: pool/unknown destinations refused; unmounted USB destination
  allowed with typed ERASE. UI states where detection runs (NAS vs local tray).
- Tests 22/22 (11 new lsblk-fixture disk tests).

## 0.1.1 - 30 Dec 2026
- Desktop tray app Windows + Linux: shield tray icon opens KirraRescue in browser,
  Connect to KirraNAS/Rescue server (remembered), local service start/stop,
  Help-About, autostart. Windows Setup EXE/MSI installer scripts (build on Windows,
  pending Rasel desktop test); Linux .deb built + install-desktop.sh.
- Integrations download panel lists only real built files, else "build pending".
- Rescue ISO slim base: basic NAS + storage features, heavy defaults (Office/Photos/Backup/Watch) App Store choice only.

## 0.1.0 — 30 Dec 2026
- KirraRescue app: SOP dashboard, Log Viewer, disks/SMART, browse/extract, image/clone jobs with safety, own login/SSO token/ACL, Help→About.
- KirraNAS base ISO variant `--app=rescue`: Rescue default-installed, branding applied. Release hold, nothing published.


## Unreleased

- Repository created 25 December 2026. Planning stage: README, licence,
  copyright notice and the phased KirraDisk + KirraRescue plan.
- No ISO published yet. KirraDisk Phase 1 (health, surface scan,
  imaging/clone) shipped separately as KirraDisk v0.2.0.

## 0.4.6 / Deploy 0.4.4 — Pre-Install in boot ISO
Wizard default tab on Rescue/Deploy ISO + PXE preinstall-first menu + wimboot Windows route; autounattend/boot-bundle generation + USB export; offline sync payload.

## 0.4.6
- Image & Clone: Restore from image (all common disk-image formats, compressed/split/manifest), library browse, inspect/preview, expand + boot-fix plan, checksum verify, convert formats.

## 0.5.5
- Boot USB Step 3 always visible (was hidden when no USB detected): all 5 steps shown, selected USB model/serial summary, typed ERASE+serial, progress bar, verify /ISO guide; Create disabled with plain waiting message until USB selected.
