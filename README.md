# <img src="assets/icon.png" width="32" alt="KirraRescue icon"> KirraRescue — bootable live rescue ISO

**Help & how-to (every feature, with screenshots): [docs/HELP.md](docs/HELP.md)**

**Boot from USB, rescue the disk. No subscription, no limitations.**

KirraRescue is the bootable live ISO companion to
[KirraDisk](https://github.com/KirraSyncAU/KirraDisk), part of
[KirraSyncAU](https://github.com/KirraSyncAU). One engine, two delivery
forms: KirraDisk is the installed app (also bundled in KirraNAS OS),
KirraRescue is the standalone rescue USB/ISO you boot when a machine will
not start or a disk is failing.

> **Status: v0.3.0 built 30 Dec 2026, release held for Rasel's hardware test.**
> Same KirraNAS base ISO + KirraRescue app default-installed, Rescue branding
> applied. No ISO published yet.


<!-- kirra-e8-security -->
## 🛡 Security first — Essential Eight aligned

![Security first](https://img.shields.io/badge/Security-first-6d28d9) ![Essential Eight aligned](https://img.shields.io/badge/Essential%20Eight-aligned-0f766e) ![Password recovery](https://img.shields.io/badge/Password-recovery%20added-16a34a) ![No backdoor](https://img.shields.io/badge/No-backdoor%20%2F%20no%20default%20password-b91c1c)

**KirraRescue is built security-first, following the Australian Cyber Security Centre (ACSC) Essential Eight.** Security is not an add-on: it is part of the KirraSyncAU Build SOP applied to every project — secure sign-in, least-privilege access, patching, backups, audit logging, and plain-English guidance for normal users. *(Essential Eight aligned/followed — this is a design and build standard, not a formal ACSC certification.)*

- **Secure sign-in by default** — password show/hide (👁) on every password field, live password-strength meter, confirm-password on setup/reset, and an Essential Eight recommendation card on the login and setup screens.
- **Password recovery added** — one-use recovery codes shown once at setup in an in-app modal (copy / download / print, with a “saved securely” tick before you continue), TOTP two-factor authentication with backup codes, KirraNAS SSO admin reset where connected, and local console/SSH or timed one-use USB/share reset-file recovery for the owner. **No backdoor and no default/master password.**
- **Account protection** — failed-login lockout, sessions cleared on reset, and every recovery attempt audit-logged in the Log Viewer / Agent Actions journal.
- **Essential Eight in practice** — application control and patching guidance, restricted admin privileges, multi-factor authentication, regular backups with restore testing, and hardening defaults are built into setup, Pre-Install/Post-Install and Help guidance across KirraSyncAU apps.

![KirraRescue secure sign-in — password eye, strength meter, Essential Eight card and password recovery](docs/screenshots/login-essential-eight.svg)

📖 Full guide: [docs/ACCOUNT-RECOVERY.md](docs/ACCOUNT-RECOVERY.md) — recovery codes, 2FA, SSO/console reset, and what to do if you are locked out.
<!-- /kirra-e8-security -->

## Install
- **ISO (recommended for rescue):** KirraNAS base + Rescue default — build with
  `../KirraNAS/build-iso.sh --app=rescue` (amd64), boot USB, open `http://<address>:8772`.
- **Native:** `sudo ./install.sh` · **Docker:** `docker compose up -d` (privileged;
  native/LXC preferred for disk work) · **LXC:** Debian container + native install.
- **From KirraNAS:** App Store → KirraRescue (Default section, user choice) →
  Installed Apps → Continue with KirraNAS (SSO) or Rescue own login.
- Screenshot pattern: small shield icon header (assets/icon.png), SOP dashboard.
- **Windows desktop (native engine):** Setup EXE / MSI / **Portable ZIP**
  (build on Windows: `desktop/windows-installer/Build-All.cmd` auto-installs
  all build tools and produces all three; user download is Setup EXE / MSI /
  Portable ZIP only). Portable: unzip anywhere, `Start-KirraRescue.cmd`,
  tray opens browser, config/data beside folder in `data\`, no installation,
  no registry, elevation only for raw-disk work (`Start-KirraRescue.cmd admin`).
  Needs Python 3.12 for the local service; connect-to-server tray mode needs none.
  Shield tray icon opens KirraRescue in the browser; Start local service
  elevates to admin for raw disk access. Native: internal/USB/SD detection,
  SMART/NVMe health, browse NTFS/FAT/exFAT/ReFS, recovery carving, VSS live
  image/clone + expand + boot fix, partition studio, benchmark/TRIM/wipe,
  KirraBoot USB creator. ZFS/Btrfs/ext/GRUB/md-RAID: NAS/boot-ISO only,
  stated plainly in UI. Config/data: `ProgramData\KirraRescue`.
- **KirraBoot USB (drag-and-drop multiboot):** Boot USB tab — create
  once (USB/removable only, ERASE + serial confirm, verified), then
  just drag & drop .iso files into the **ISO folder** on the visible
  KIRRA_ISOS drive in Explorer/Finder, no app needed. One USB holds
  many ISOs (subfolders + spaces OK), boot menu scans /ISO at boot,
  app syncs the saved menu on plug-in as fallback. Drag-drop upload
  in the tab too, with progress/checksum, free space, delete,
  persistence sidecar. Secure Boot not signed yet (disable or future
  shim/MOK); Windows ISO boot needs wimboot (deferred).
- **Linux desktop:** `sudo apt install ./downloads/kirrarescue_0.5.9_all.deb` or
  `./desktop/linux/install-desktop.sh`. Tray autostart (.desktop), systemd user service
  `systemctl --user enable --now kirrarescue`, same tray menu, opens browser to
  `http://127.0.0.1:8772` or the connected server (remembered).

## What it does (v1; deferred list in docs/PARITY-CHECKLIST.md)

- Boot **BIOS + UEFI**, **64-bit (amd64) only** (KirraNAS i386 is the sole 32-bit exception).
- Run from RAM/USB, **never auto-mount disks**, and open the KirraDisk
  graphical UI locally or over the LAN.
- **Disk detection** — every disk attached to the machine running the
  Rescue service: internal SATA/SAS/NVMe HDD/SSD, USB HDD/SSD/flash/
  enclosures, SD/MMC and virtual disks (loop/ram under Expert toggle).
  Model/serial/size/interface, USB/Removable/System/Pool badges,
  partitions/filesystems/mountpoints and protection reason. Rescan
  button + 5-second auto-refresh: plug in a USB disk and it appears
  with a toast and a Log Viewer entry, no restart. Browse sources (device drives / this computer / network share rclone / Kirra cloud share), browse/extract,
  image, clone, SMART and read-only surface scan work on USB and
  internal disks equally (clone destination: typed ERASE, system/
  pool/mounted/same/smaller refused, unmounted USB allowed). USB
  SMART tries SAT pass-through, else plainly says the bridge does not
  pass SMART. Note: connected to a NAS server you see NAS-attached
  disks; local tray mode sees this PC's internal + USB disks.
- **Disk health** — Good / Caution / Bad verdict with plain-English
  reasons, SMART/NVMe detail, temperature, power-on hours, self-tests,
  read-only surface scan with a visual sector map.
- **Imaging, cloning and restore** — whole-disk/partition capture,
  failing-disk rescue mode (readable areas first, resume, bad-area
  report), compression, checksums, verify, browse/extract, restore and
  disk-to-disk clone.
- **Partition studio** — create/delete/format/label, resize/move,
  split/merge, MBR ↔ GPT conversion with preflight, partition-table
  backup/restore, filesystem check/repair.
- **Boot repair** — detect BIOS/UEFI and EFI System Partition, repair
  GRUB/EFI/MBR boot, fix fstab UUIDs, back up boot sectors first.
- **Data recovery (built v0.1.3)** — deleted/formatted/RAW/lost-partition/carving scan, live results, preview, pause/resume, session save/export/import, recover to different disk with report; file
  carving with preview. Golden rule: **image first, recover from the
  image, never write recovered files back to the source disk.**
- **Forensics mode** (later, explicit) — write-block acquisition,
  hashes, chain-of-custody log, signed reports. Use only on devices you
  own or are authorised to examine.

## Safety first

- Read-only by default; every destructive job shows source and
  destination identity (model + serial + size) and needs typed
  confirmation.
- Refuses source = destination, the live rescue USB itself, and mounted
  pool members.
- Software cannot physically repair bad sectors. KirraRescue maps them,
  rescues readable data first, and recommends replacement when errors
  grow — it never promises repair.
- Encrypted volumes open only with the owner's key/password/recovery
  key. No password bypass.

## Roadmap

See [docs/PLAN.md](docs/PLAN.md) for the phased plan shared with
KirraDisk.

## About KirraSyncAU

KirraSyncAU builds open, secure, subscription-free software. KirraRescue
is led by founder **Rasel Mahmud** — concept, product vision and project
management — with development executed by **Ashi and Arizrah** as part of
the KirraSyncAU team.

Licence: MIT (see [LICENSE](LICENSE)). Upstream open-source tools are
credited and used unmodified where possible; they remain under their own
licences. Copyright contact: **KirraSyncAU@gmail.com**
(see [COPYRIGHT.md](COPYRIGHT.md)).

Pre-Install Checklist: see [docs/PREINSTALL.md](docs/PREINSTALL.md) —
⭐ Debloat + Windows customisation submenus (Privacy/AI, Optimize,
Theme/Taskbar/Start/Explorer incl. 🖼 **Wallpaper / Lock / Logon
images** (separate slots + same-image toggle; browse server/NAS, this
computer picker/drag-drop, network/rclone; preview; validated +
centre-cropped/resized 1920x1080 JPG+PNG into KirraPreInstall/assets,
OEM `C:\Windows\Web\Wallpaper\Kirra` + `backgroundDefault.jpg`,
lock-screen registry policy; Pillow or pure-Python PNG fallback),
Region, Accounts/OOBE, Apps/WinGet,
Drivers (drag-drop folder/zip, brand-site collect guide, pnputil +
Windows Update + brand agent automation, missing-driver report, DISM
inject commands), Kirra apps (KirraWatch agent MSI upload/GitHub
latest, masked token; Backup/Rescue/Deploy/NVR optional), Essential
Eight ML1/ML2/ML3 suggest+apply with report, KirraSecure Firewall
(Windows Firewall + DNS filtering/ad-blocker categories, app
allow/block, allowlist, IP feeds, schedules, KirraWatch report;
Defender stays default note only), screensaver .scr/
slideshow + login user icon, Branding), Windows ISO **Browse & select** (server/NAS,
this computer picker/drag-drop, network/cloud rclone), export
destination browse (server folder / this-computer save picker /
rclone-cloud), and **Create bootable custom Windows ISO** from your
own official ISO + checklist with progress + sha256 (xorriso/
genisoimage or oscdimg/ADK to rebuild; DISM/wimlib only to service
install.wim; Windows never bundled).

Architecture focus (Rasel, 30 Dec 2026): **64-bit only** for KirraRescue/KirraDeploy/KirraCloud/OEM/Windows apps; KirraNAS 32-bit i386 is the sole exception for now. No i386 Rescue/Deploy ISO work; Rescue ISO future amd64 build on hub5 when Rasel says.

## Screenshots

![KirraRescue dashboard](docs/screenshots/01-dashboard.png)

![Data recovery](docs/screenshots/05-data-recovery.png)

![Pre-Install checklist](docs/screenshots/12-preinstall-checklist.png)

Full illustrated guide: [docs/HELP.md](docs/HELP.md) · Agent/ISO download status: [docs/AGENT-DOWNLOAD.md](docs/AGENT-DOWNLOAD.md)

## Account recovery (forgot admin password)
![Forgot password](docs/screenshots/34-login-forgot-password.png)
Recovery codes at setup (shown once), TOTP 2FA + backup codes,
KirraNAS admin SSO reset, console/SSH reset, one-use reset file on
USB/share, first-setup only from console. No backdoor/default
password. Guide: [docs/ACCOUNT-RECOVERY.md](docs/ACCOUNT-RECOVERY.md)
· Help: [docs/HELP.md](docs/HELP.md)

- **Portable = no login:** portable ZIP opens straight in (no username/password/setup), local-only 127.0.0.1, data beside folder. Optional **Settings → Portable lock** requires login. Installed/NAS keeps own login + KirraNAS SSO.
