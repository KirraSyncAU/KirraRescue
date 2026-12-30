# <img src="../assets/icon.png" width="32" alt="KirraRescue icon"> KirraRescue — Help & How-To Guide

KirraRescue v0.6.0 · port 8772 · Concept, founder and project management:
**Rasel Mahmud**. Developers: Ashi and Arizrah. MIT · KirraSyncAU@gmail.com

> **Golden rule:** image a failing disk first, recover from the image,
> never write recovered files back to the source disk. Rescue is
> read-only first; anything that erases asks you to type `ERASE`
> (and the disk serial where shown) and refuses system / pool /
> mounted / same-disk destinations.

**Getting in:** open `http://<host>:8772`. First open creates the admin
account; installed from KirraNAS it auto-connects with SSO
(Continue with KirraNAS), standalone it uses its own login.
Top row = main menu, left column = that page's submenu (⭐ main first),
floating dock = Menu / Action / Top, bottom bar = live job progress.
Beginner guides explain every tab; **Advanced mode** (top right) shows
expert tools. Theme picker keeps status colours green/yellow/red/blue.
Deep links work: `#disks`, `#preinstall/sec-pre-debloat`, etc.
In the app: **Help ?** tab → this guide + tab shortcuts; version in the
header → Help → About.

Install patterns (same everywhere): KirraNAS App Store (Default
section, SSO) · native `sudo ./install.sh` · Docker
`docker compose up -d` (privileged; native/LXC preferred for disk
work) · LXC · boot ISO/USB (amd64) · Windows Setup EXE / MSI /
Portable ZIP (unzip, `Start-KirraRescue.cmd`, no install/registry,
data beside folder) · Linux `.deb`. Update/uninstall from KirraNAS
App Store with keep/remove-data choice.

## 1. Dashboard
![Dashboard](screenshots/01-dashboard.png)
Start here. Gauges show disks, storage and jobs; disk cards show
model/serial/size/interface with USB/Removable/System/Pool badges and
partition bars. Pick a safe action first — browse, image, recover.
Disks shown are attached to the machine running the Rescue service
(NAS-attached when connected to a server; this PC's internal + USB
disks in local tray mode). Plug in a USB disk and it appears within
seconds with a toast — no restart.

## 2. Disks & Health — drag-drop
![Disks and health](screenshots/02-disks-health-dragdrop.png)
Left rail lists every detected HDD/SSD/NVMe/USB/SD disk. **Click** a
disk or coloured partition segment for actions, or **drag the disk
card onto a target box** (Browse / Recover / Image / Clone / Pool).
Health verdict is Good / Caution / Bad with plain-English reasons,
SMART/NVMe detail, temperature, power-on hours, self-tests and a
read-only surface scan with visual sector map. USB SMART tries SAT
pass-through; if the bridge blocks it, Rescue says so plainly.
Software cannot repair bad sectors — it maps them, rescues readable
data first, and recommends replacement when errors grow.

## 3. Browse & Extract — sources
![Browse sources](screenshots/03-browse-sources.png)
Four sources, same browser: **Device drives** (mounted partitions,
read-only), **This computer** (picker / drag-drop upload from the PC
accessing the browser, with progress), **Network share** and
**Kirra cloud share** (rclone remotes). Browse folders, preview
files, extract/download what you need — from a live disk or from an
image, so a failing disk is touched once.

![Browse network and cloud](screenshots/04-browse-network-cloud.png)
Add a network/cloud remote once, then reuse it for browse, ISO
selection, driver fetch and export destinations across Rescue.

## 4. Data Recovery
![Data recovery](screenshots/05-data-recovery.png)
Deleted / formatted / RAW / lost-partition / carving scan, read-only.
Pick source (drag a disk card in), mode, depth and file types; watch
live results with preview, pause/resume, save/export/import the scan
session, and recover **to a different disk** with a report. Failing
or clicking disk: image it first (next section) and recover from the
image. Deleted data on a TRIM SSD may already be gone. Encrypted
volumes need your own password/recovery key — no bypass.

## 5. Image, Clone & Restore
![Image clone restore](screenshots/06-image-clone-restore.png)
Whole-disk/partition capture with compression, checksums and verify;
failing-disk rescue mode reads readable areas first, resumes, and
reports bad areas. **Restore from image** writes an image back (typed
ERASE, identity shown), Convert changes image format, Jobs shows
progress %/speed/ETA/log.

![Clone disk](screenshots/07-clone-disk.png)
Disk-to-disk clone (e.g. 250 GB → 1 TB upgrade): pick source and
destination, type `ERASE`, start. System/pool/mounted/same/smaller
destinations are refused; unmounted USB is allowed. After clone:
expand to fill the larger disk and boot-check; keep the source as
fallback until the new disk boots.

## 6. Storage Pools
![Storage pools](screenshots/08-storage-pools.png)
Kirra storage module inside Rescue: import existing ZFS/Btrfs pools
**read-only first**, view pool health/datasets/shares/snapshots, or
create a pool from blank spare disks (tick them or drag cards in;
system/pool/mounted refused; ERASE + serial to confirm). Every
change is previewed and queued — remove from Queue = undo before it
runs. Partition studio (create/delete/format/label, resize/move,
MBR ↔ GPT with preflight, table backup/restore, filesystem check)
lives with Disks/Windows Tools, preview-first.

## 7. Boot USB (KirraBoot)
![Boot USB](screenshots/09-boot-usb.png)
Five steps: 1 Detect USB → 2 Select USB → 3 Create KirraBoot →
4 Add ISO → 5 Boot menu. Creating erases the **whole selected USB**
(USB/removable only; internal/system/pool refused; type ERASE + the
serial exactly; Preview first if unsure) and makes a boot partition
plus the visible **KIRRA_ISOS** drive with an `/ISO` folder + README.
Verified after create: partitions + ISO folder + README + boot files.

![Boot USB add ISO](screenshots/10-boot-usb-add-iso.png)
After creation, no app needed: **drag & drop .iso files into the ISO
folder** in Explorer/Finder — one USB holds many ISOs (subfolders and
spaces OK), the boot menu scans `/ISO` at boot. The tab also offers
drag-drop upload with progress/checksum, free-space view, delete and
persistence sidecar. Secure Boot is not signed yet (disable it or
enrol MOK if boot is refused).

## 8. Windows Tools
![Windows tools](screenshots/11-windows-tools.png)
Native Windows preview-first tools: partition studio, boot repair
(BIOS/UEFI, EFI System Partition, GRUB/EFI/MBR, fstab UUIDs — boot
sectors backed up first), benchmark/TRIM/wipe, VSS live image/clone.
ZFS/Btrfs/ext/GRUB/md-RAID work goes via NAS/boot ISO, stated plainly
in the UI. The customisation submenus here mirror Pre-Install —
save choices there, or download debloat/customise scripts.

## 9. Pre-Install Checklist (before Windows installs)
![Pre-install checklist](screenshots/12-preinstall-checklist.png)
Open **before** installing Windows (boot ISO/USB/PXE opens it first).
Device is detected (brand/model/serial/TPM/MACs); computer name
defaults to **BRAND-SERIAL** (NetBIOS-safe, live preview); brand
support agent installs at first boot; Intune/Autopilot hash: capture
and **Add or Skip** — enrolment itself happens at OOBE. Work down the
left submenu, then Summary → generate bundle / custom ISO.

### Debloat
![Debloat](screenshots/13-preinstall-debloat.png)
Recommended removals are pre-ticked (★); untick anything you use.
Risk/reversible chips on every card; removed apps can be reinstalled
from Microsoft Store. Applied at first boot (`debloat.ps1` in the
bundle/custom ISO). Live summary counts your ticks.

### Privacy / AI
![Privacy and AI](screenshots/14-preinstall-privacy-ai.png)
Telemetry, advertising ID, Copilot/AI features and similar toggles,
each explained in plain English with risk/reversible chips.

### Optimize
![Optimize](screenshots/15-preinstall-optimize.png)
Performance, power and Windows Update behaviour ticks, recommended
set pre-ticked; pilot on one PC first for aggressive options.

### Customise — Theme / Taskbar / Start / Explorer
![Customise](screenshots/16-preinstall-customise.png)
Theme, taskbar, Start menu and Explorer settings as visual toggle
cards, applied via autounattend + first-boot script.

### Wallpaper / Lock / Logon images
![Wallpaper lock logon](screenshots/17-preinstall-wallpaper-lock-logon.png)
Separate desktop-wallpaper and lock/logon slots (or same image for
both). Browse server/NAS, pick or **drag-drop from this computer**,
or fetch a network/rclone path. Images are validated and
centre-cropped/resized to 1920×1080 JPG (also PNG), stored in
`KirraPreInstall/assets`, applied as OEM backgrounds + lock-screen
policy at first boot. User icon and screensaver options live here too
(a `.scr` is a program — trusted sources only).

### Region / Locale
![Region and locale](screenshots/18-preinstall-region.png)
Language, locale, timezone and keyboard go into `autounattend.xml`;
format ticks apply at first boot.

### Accounts / OOBE
![Accounts and OOBE](screenshots/19-preinstall-accounts-oobe.png)
Set the local admin username + temporary password **here, before
Windows installs**; sign in with it at first login — *must change at
first login* is ON by default. The password is **never stored** in
profile/log/share; it only enters `autounattend.xml` at
Generate/Build time, so keep that USB/ISO private and clear the field
after. Leave blank = OOBE asks. OOBE hide-EULA / hide-online-account
and hardware-bypass ticks are here.

### Apps / WinGet + Kirra apps (KirraWatch, KirraSecure, Backup…)
![Apps WinGet and Kirra apps](screenshots/20-preinstall-apps-winget-kirraapps.png)
First-boot apps via winget (defaults: PowerToys, Notepad++, PC
Manager, legacy Photo Viewer) plus packs; offline at first boot =
logged and skipped, never blocks setup. **Kirra apps** are optional
first-boot installs: **KirraWatch agent** and **KirraSecure firewall
agent are ticked by default — untick either to skip; nothing is
forced.** Upload an MSI/EXE, pull from the KirraSyncAU GitHub
release, or let first boot download it. KirraWatch server URL + token
are masked and never stored — they only enter the generated
first-boot script, so keep the USB/ISO private. Installs run silently
with progress/log (`C:\KirraDeploy\logs\kirra-apps.log`) and continue
on failure.

### Drivers
![Drivers](screenshots/21-preinstall-drivers.png)
Collect drivers for the exact model/serial from the brand site
(HP/Dell/Lenovo/Acer/ASUS/MSI/Surface/Samsung links in the tab),
prefer the full pack CAB/ZIP/MSI. Drag-drop a folder/zip, browse
server/NAS or this computer, or fetch network/rclone. First boot runs
`pnputil` + installers, Windows Update drivers and the brand agent,
then reports missing drivers. DISM injection commands ship in the
bundle; without DISM/wimlib drivers are folder + pnputil, stated
plainly. Vendor drivers are never bundled.

### Branding
![Branding](screenshots/22-preinstall-branding.png)
OEM manufacturer/model/support URL/phone and logo for System info,
applied at first boot.

### Essential Eight
![Essential Eight](screenshots/23-preinstall-essential8.png)
ACSC Essential Eight controls as tick cards (patching, MFA prompts,
application control, macro settings, hardening, backups…) applied via
autounattend/first-boot registry (GPO-equivalent local policy) with
progress/log; `essential-eight-report.txt` ships in the bundle.
MFA enrolment, WDAC/AppLocker signing, central GPO/Intune and backup
restore tests remain organisation tasks — warnings on each card.

### KirraSecure Firewall
![KirraSecure firewall](screenshots/24-preinstall-kirrasecure.png)
Category filtering (ads/trackers/malware/phishing on by default;
adult/gambling/social/gaming/streaming optional), per-app allow/block,
local allowlist always wins, optional KirraWatch server policy merged
under local policy. Pilot on one PC first — categories/IP feeds can
break legit sites/apps; the allowlist fixes it. Plan ships as
`kirrasecure-plan.txt`; remove rules with
`Get-NetFirewallRule -DisplayName 'KirraSecure-*'`. Standalone agent:
see KirraSecure `docs/HELP.md` (v0.1.0, in progress).

### Windows ISO browse & select
![Windows ISO browse](screenshots/25-preinstall-windows-iso-browse.png)
Select **your own official** Windows ISO four ways: server/NAS folder
browser, this-computer picker/drag-drop (uploaded with progress +
checksum), network share, or Kirra cloud share (rclone). Inspect
shows editions, UEFI/BIOS bootability and SHA-256. Kirra never
bundles or redistributes Windows.

### Export destination & Create custom ISO
![Export destination](screenshots/26-preinstall-export-iso.png)
Choose where the result goes: server/NAS folder, this-computer save
picker/download, network share, or rclone/cloud. **Create custom
ISO** builds a bootable ISO from your ISO + profile with job
progress and SHA-256; tool cards state honestly what is present
(7-Zip, xorriso/oscdimg-ADK, wimlib, DISM, rclone) and how to install
what is missing — ADK/ISO are never bundled. Or export the bundle
(`autounattend.xml` + `KirraPreInstall/first-boot.ps1` + profile) to a
USB root for manual Setup: `setup.exe /unattend:X:\autounattend.xml`.

### Summary
![Pre-install summary](screenshots/27-preinstall-summary.png)
Read the live summary (device, name, agent, Intune add/skip, every
tick count), save the profile, then generate the bundle/custom ISO,
deploy via KirraDeploy/PXE, or add the ISO to a KirraBoot USB.

## 9b. Post-Install — portable, any PC (already-installed Windows)
![Agent actions / KirraWatch](screenshots/30-agent-actions-kirrawatch.png)
No install needed: unzip **KirraRescue-Portable** on any PC (USB/
Downloads), double-click `Start-KirraRescue.cmd`, open the
**⭐ Post-Install** tab. It applies the same selections as Pre-Install
to the Windows already running: debloat, customise, Essential Eight,
KirraSecure + KirraWatch (optional, ticked by default), plus:
- **Install allowed apps** — tick from the allowed list (winget,
  silent); only ticked apps install.
- **🩹 Patch applications** — updates list from `winget upgrade` (version → available), tick apps to patch or Patch ALL, optional daily/weekly schedule (Task Scheduler `KirraRescue-PatchApps`), report counts + `logs\patch-report.json/.txt`; Windows/driver patches stay in Windows Update.
- **Uninstall apps** — tick from detected apps (registry + Store/Appx
  + winget, search/categories); system/protected apps are marked 🛡
  and refused.
- **Intune** — capture Autopilot hardware hash CSV, enrol now via
  Company Portal + Settings > Access work or school, or Skip.
A **restore point is created first** (ticked by default). Preview the
plan or download `post-install.ps1`, then **Apply** — admin (UAC) is
asked once, progress bar + log show every step, transcript saved in
`logs\post-install.log` beside the folder.
**KirraWatch:** the same policy (`kind=kirra-postinstall` JSON) can be
pushed from the KirraWatch server as an agent action for patching and
allowed install/uninstall — the agent runs the generated script and
reports `KIRRA-PROGRESS` + log back. Real agent test still pending.

## 10. Log Viewer
![Log viewer](screenshots/28-log-viewer.png)
Gauges, recent-event chart, action chips, healthy bar and a
plain-English journal of what happened, what was actioned, and by
whom. Filter by text; errors are counted on the floating Action dock.

## 11. Integrations, agent token & downloads
![Integrations](screenshots/29-integrations-token-downloads.png)
Agent URL is filled in for you. **Use the existing token** if agents
already connect — it is stored hashed and cannot be shown again.
Generating a NEW token stops old-token agents/SSO immediately; the
new token is shown once, copy it, it auto-hides in 60s. Each Kirra
app mints its own token. Desktop downloads (Windows EXE/MSI/Portable
ZIP, Linux .deb) and tray behaviour are listed here.

## 12. Agent Actions (KirraWatch)
![Agent actions](screenshots/30-agent-actions-kirrawatch.png)
The OS agent is optional: the host does snapshot/backup without it.
The KirraWatch agent adds in-OS status, app-consistent freeze and
patching (one agent, roles for KirraWatch/KirraRMM; patching real
test pending).

## 13. Help → About
![Help and about](screenshots/31-help-about.png)
Version/build, repo + KirraSyncAU org, releases/updates, changelog,
issue link, credit (Rasel Mahmud founder; Ashi + Arizrah developers),
MIT, KirraSyncAU@gmail.com, copy-system-info (no secrets), this
guide, and one-tap shortcuts to every tab.

## 14. Settings & ACL
![Settings and ACL](screenshots/32-settings-acl.png)
ACL allow/deny controls which KirraNAS users may open Rescue via SSO
(empty allow = all signed-in users). Data lives in
`/srv/kirra-apps/kirrarescue` (standalone) — update/uninstall via
KirraNAS App Store with keep/remove-data choice.

## 15. Mobile
![Mobile dashboard](screenshots/33-mobile-dashboard.png)
Top menu and submenu become swipeable chips; cards stack; drag
layout is disabled on touch — tap a disk for the same actions.

## Troubleshooting
- **Page stuck loading:** loading skeleton + 12s API timeout, then a
  Retry card — press Retry; check the host/service is up.
- **Disk not shown:** Rescan on Disks & Health; check cable/enclosure;
  remember you see disks of the machine running the service.
- **Clone/restore refused:** read the refusal — system/pool/mounted/
  same/smaller destinations are refused by design; unmount first.
- **Boot USB won't boot:** disable Secure Boot or enrol MOK (not
  Microsoft-signed yet); check BIOS/UEFI boot order.
- **Custom ISO can't build:** tool cards name the missing tool and
  install steps; export the bundle instead and use manual Setup.
- **Token stopped working:** a NEW token was generated — re-enter it
  in the agent, or generate again and update every agent.

## Forgot admin password / account recovery

Recovery codes (setup, shown once), 2FA, KirraNAS admin SSO reset, console/SSH reset, one-use reset file on USB/share, first-setup only from console. No backdoor/default password. Full guide: [ACCOUNT-RECOVERY.md](ACCOUNT-RECOVERY.md)

## Account recovery — forgot admin password
![Login and forgot password](screenshots/34-login-forgot-password.png)
![Settings account security](screenshots/35-settings-account-security.png)
First setup gives **10 recovery codes shown once** — save them in a
password manager. Forgot password: recovery/backup code, or 2FA
authenticator code, or one-use reset file on USB/share created from
the host console (15 min expiry). KirraNAS admin can reset this app
user via SSO. Physical access: console/SSH
`python3 app.py --reset-admin <user>`, reset file
`--create-reset-file <user> --reset-dir /media/usb`, first-setup
wizard `--enable-first-setup` (console only). Settings → Account
security: change password, regenerate codes, set up/disable 2FA.
Lockout after failures, every reset audit-logged.
**Nothing set up + no physical access = no reset, by design — no
backdoor, no default password.** Full guide:
[ACCOUNT-RECOVERY.md](ACCOUNT-RECOVERY.md)

## Card / list view

Header **▦ View** switches every section between card view
(default — the Deploy Customize style) and compact list view.
Your choice is remembered on this browser.

- **Portable = no login:** portable ZIP opens straight in (no username/password/setup), local-only 127.0.0.1, data beside folder. Optional **Settings → Portable lock** requires login. Installed/NAS keeps own login + KirraNAS SSO.

## OEM Builder tab (0.6.11)

**🏭 OEM Builder** builds your custom OEM Windows ISO inside KirraRescue — portable EXE (Administrator, no login) or installed/NAS. Save/load profiles (passwords/hashes/tokens/product keys are never stored), browse/drag-drop your own official Windows ISO, inspect and pick the edition, tick Debloat/Privacy/Optimize/Customize/Wallpaper-Lock-Logon/Region/Accounts/Apps/Drivers/Branding (KirraSyncAU defaults)/Essential Eight/KirraSecure, choose export destination, **Preview OEM build plan**, then **Build OEM ISO** with progress/log/SHA256. Built images are listed for download. Windows is never bundled or redistributed. Only KirraRescue is portable; KirraDeploy stays installed on a PC/server/NAS to store images in its Image Library and deploy them (PXE) — add the built ISO there to deploy many machines.
