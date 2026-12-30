# Pre-Install Checklist — name, brand agent, Intune hash, first-boot apps

Concept, idea and project management: **Rasel Mahmud** (KirraSyncAU).
Developers: Ashi and Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com.

Open **Pre-Install** tab (KirraDeploy, KirraOEMBuilder Windows app, or
KirraRescue boot flow) *before* installing Windows. Wizard steps:
Device → Computer name → Brand agent → Intune hash → Apps → Profile →
Summary → Start installation. Each step has guide text on screen;
screenshot each step for your own records (small icon/header standard).

## 1. Device detected
Brand/manufacturer, model, serial, SKU, UUID, TPM, MAC addresses and
target disk are read from the machine (Windows WMI/CIM; Linux/Rescue
`/sys/class/dmi` or dmidecode). Anything not detected can be typed in.

## 2. Computer name — default BRAND-SERIAL
Default script name is **brand + serial**, e.g. `HP-5DXXXXXX`,
`DELL-ABC1234`, `LENOVO-PF123…`. Formats: Brand-Serial (default),
Brand-Model-Serial, Custom prefix-Serial, Manual. Names are NetBIOS-safe
(uppercase, hyphens, max 15 chars; long serials keep the unique tail) with
live preview. The name goes into `autounattend.xml` (specialize pass) and
the first-boot script verifies/renames and logs the result.

## 3. Brand support agent (default on, toggle off)
Detected brand installs its support agent at first boot via winget:
HP Support Assistant, Dell SupportAssist, Lenovo Vantage/System Update,
Acer Care Center, MyASUS, MSI Center, Surface app, Samsung Update,
Intel Driver & Support Assistant. Unknown brand or winget id unavailable
in your region: plain message + official support page, installation
continues. Installers are never bundled/redistributed by Kirra.

## 4. Device hash + Intune — Add or Skip
- **Capture:** OOBE `Shift+F10` admin PowerShell
  `Get-WindowsAutopilotInfo.ps1 -OutputFile D:\AutopilotHWID.csv`, or
  WinPE `OA3Tool.exe` (Windows ADK Deployment Tools, your download)
  converted to CSV columns *Device Serial Number, Windows Product ID,
  Hardware Hash, Group Tag*. Save CSV to USB/NAS/Deploy host inventory.
  **The hash CSV is sensitive inventory data — never publish it.**
- **Add to Intune:** Intune admin center → Devices → Windows → Windows
  enrollment → Devices (Windows Autopilot) → Import CSV → Sync → assign
  deployment profile/Group Tag → *then* start Windows setup and connect
  at OOBE; the device enrols automatically.
- **Skip:** installation continues and finishes normally; enrol later via
  Settings → Accounts → Access work or school.
- Optional direct Microsoft Graph upload only with your own tenant admin
  sign-in at that moment; Kirra stores no credentials. Autopilot device
  preparation (v2) needs no hash but needs Entra/Intune setup first.

## 5. Additional apps at first boot (winget)
Default selected: **Microsoft PowerToys, Notepad++, Microsoft PC Manager,
Windows Photo Viewer (legacy associations)**. Pick more from the common
list or packs: Office/Productivity, Browsers, Media, IT Tools, Developer,
School, Business. First-boot script installs with progress/log/retry
(3 tries); offline at first boot = logged and skipped, never blocks setup.

## 6–8. Profile, summary, start
Attach your debloat/customise OEM profile, read the summary (device,
name, agent, Intune add/skip, apps), save — checklist + hash CSV land in
Deploy host inventory — then start installation (OEM ISO build, PXE
deploy, or KirraBoot USB). Windows ISO is always your own official ISO,
never bundled.

Architecture focus (Rasel, 30 Dec 2026): **64-bit only** for KirraRescue/KirraDeploy/KirraCloud/OEM/Windows apps; KirraNAS 32-bit i386 is the sole exception for now. No i386 Rescue/Deploy ISO work; Rescue ISO future amd64 build on hub5 when Rasel says.

## Boot ISO / USB / PXE — before Windows installation
Yes: the selection is in the boot ISO. Boot KirraRescue/KirraDeploy amd64
ISO, KirraBoot USB or PXE and the **Pre-Install wizard opens first**
(`KIRRA_BOOT_MODE=preinstall`), before Windows Setup: device detect →
name → brand agent → Intune hash add-or-skip → apps/packs → debloat
profile → summary. Summary **Generate autounattend + boot bundle** writes
`autounattend.xml` (USB root), `KirraPreInstall/first-boot.ps1`,
`preinstall-profile.json`, hash CSV if captured, and README guide.
Select the Windows ISO from KirraBoot `/ISO` or the Deploy Image Library,
or export the answer file to a USB root for manual Setup. Launch routes:
WinPE `setup.exe /unattend:X:\autounattend.xml`; PXE iPXE **wimboot**
(boot.wim/BCD/boot.sdi from your ISO); manual USB answer-file pickup.
Offline works — profile/hash stay on USB and sync to Deploy when network
returns. Secure Boot: Kirra media is not Microsoft-signed yet — disable
Secure Boot or enrol MOK if boot is refused. Windows ISO never bundled.
Screenshot each wizard step for records (small icon/header standard).

## When does Intune enrolment happen?
- **Before installation (boot wizard, option checked):** capture hash →
  Connect Intune (Graph device-code admin sign-in, no stored credentials) →
  Push hash with Group Tag → Waiting sync/profile → **Ready** → Start
  Windows installation.
- **Actual enrolment: during OOBE**, at first work-account sign-in after
  Windows installs. It cannot enrol before installation — no Windows OS
  exists yet. Pre-registering the hash makes OOBE enrolment automatic and
  the Autopilot profile applies then.
- Hash not imported before OOBE: normal install, manual enrol after
  (Settings → Accounts → Access work or school). Skip path always works.
- Computer name preview updates on every keystroke and on Tab/blur in
  manufacturer/model/serial/prefix/manual/format fields, with ✓ valid
  (n/15) validation.

## ⭐ Debloat + Windows customisation submenus

Left submenu sections, each visual cards with tick lists, recommended
defaults and a live summary count (same sections in Pre-Install and
the OEM/Windows tab; Windows tab can save choices for Pre-Install or
download `debloat.ps1` / `customize.ps1`):

- **⭐ Debloat** — built-in apps + Windows capabilities to remove
  (recommended ticked; reinstall from Microsoft Store if wanted).
- **Privacy/AI** — Copilot, Recall, advertising ID, telemetry,
  widgets/news, Start web search, consumer features, Edge sidebar…
- **Optimize** — services disable/manual, performance, power plan,
  USB selective suspend, Windows Update deferral/driver policy,
  Delivery Optimization.
- **Customize** — Theme, Taskbar, Start, Explorer, Wallpaper /
  Lock / Logon (images apply from `KirraBranding\` when present).
- **Region/Locale** — locale/timezone/keyboard into
  `autounattend.xml`, format ticks at first boot.
- **Accounts/OOBE** — OOBE privacy, optional local admin (no password
  embedded), UAC, Remote Desktop.
- **Apps/WinGet** — first-boot winget apps/packs + brand agent.
- **Drivers** — KirraDrivers folder; injecting into install.wim /
  boot.wim needs DISM (Windows) / wimlib, folder-only otherwise.
- **Branding** — OEM manufacturer/support into autounattend.xml +
  KirraBranding files.

Applied: autounattend first-logon runs `first-boot.ps1` (includes
debloat + customise), and `debloat.ps1` / `customize.ps1` ship in the
boot bundle and custom ISO. Nothing services install.wim itself
without DISM/wimlib — stated plainly in the UI.

## Windows ISO Browse, export destination, custom ISO

- **Browse & select Windows ISO**: server/NAS safe-root path browser
  (set `KIRRARESCUE_BROWSE_ROOTS` on the server to allow more roots;
  traversal/symlink escapes refused), this-computer file picker +
  drag-drop upload with progress/checksum (the PC accessing the
  browser), network share + Kirra cloud share via rclone Connected
  Remotes (copied to the server, then selected). Inspect shows size,
  Windows/boot markers (setup.exe, sources/install.wim|esd,
  boot/etfsboot.com, efi efisys/bootx64) and warnings.
- **Export destination**: browse server/NAS folder, this-computer
  save picker (`showSaveFilePicker` where available, download
  fallback — a browser cannot write silently to a PC folder), or
  rclone network/cloud remote upload with progress.
- **Create bootable custom Windows ISO**: your official ISO +
  checklist (autounattend / ⭐ Debloat / drivers / apps / branding)
  → tracked job, stage progress in task bar, output boot-marker
  verify, sha256 checksum + `.sha256` file, then export to the
  chosen destination. Tool requirements are honest: xorriso or
  genisoimage (NAS/Linux) or oscdimg from the Windows ADK (Windows)
  to rebuild bootable ISO; DISM/wimlib only to service install.wim.
  Source ISO and existing outputs are never overwritten, and
  **Windows is never bundled** — always your own official ISO.
  Screenshot each step for records (small icon/header standard).

## 🖼 Customize — Wallpaper / Lock / Logon images

In **Customize — Theme / Taskbar / Start / Explorer /
Wallpaper-Lock-Logon** (left submenu 🖼 Wallpaper/Lock/Logon) there are
two visual slots with 16:9 preview: **desktop wallpaper** and **lock
screen / logon**, plus a **Use same image for wallpaper + lock/logon**
toggle that mirrors one slot onto both.

- **Browse three ways** per slot: server/NAS safe-root path browser,
  this-computer picker + drag-drop upload (progress bar), or
  network/rclone remote browse + fetch path. Clear removes a slot.
- **Validate + auto resize**: format is checked by content
  (JPG/PNG/WebP/BMP/GIF), 25 MB cap, minimum 320x180, 40 megapixel
  safety cap. Every image is centre-cropped + resized to **1920x1080
  JPG (also PNG)**; smaller sources are upscaled with a plain warning.
  Python **Pillow** is used when available (`apt install python3-pil`
  on NAS/Linux, `py -m pip install Pillow` on Windows; install.sh
  installs it). Without Pillow a built-in pure-Python PNG path still
  resizes PNG input to 1920x1080 PNG and a plain message explains JPG
  output / other formats need Pillow — never a fake resize.
- **Stored in the required folders**: boot bundle carries
  `KirraPreInstall/assets/wallpaper.jpg` + `lockscreen.jpg` (+ PNG).
  The custom ISO `$OEM$` overlay lands them during Setup at
  `C:\Windows\Web\Wallpaper\Kirra\wallpaper.jpg` /
  `lockscreen.jpg` and
  `C:\Windows\System32\oobe\info\backgrounds\backgroundDefault.jpg`
  (OEM logon background), plus `C:\KirraDeploy\assets\` so
  first-boot finds them. First-boot/customize scripts set the desktop
  wallpaper (fill style) and the lock-screen registry policy
  (`HKLM\SOFTWARE\Policies\Microsoft\Windows\Personalization`
  `LockScreenImage` + PersonalizationCSP). Missing images leave
  Windows defaults and log plainly. Screenshot the slots for records
  (small icon/header standard).

## 🧩 Drivers, 🛡 Kirra apps, Essential Eight, KirraSecure Firewall

- **Drivers**: drag-drop folder/zip, browse server/NAS, this-computer
  files/folder, network/rclone fetch. Expected `.inf/.sys/.cat` +
  `.exe/.msi/.cab/.zip`; brand-website collect instructions + links
  (HP/Dell/Lenovo/Acer/ASUS/MSI/Surface/Samsung/Intel), counts and
  missing-`.cat` warnings. After installation: pnputil INF install,
  CAB expand, EXE/MSI installers, Windows Update drivers, brand agent
  + winget, missing-driver report; DISM injection commands in bundle.
- **Screensaver / user icon**: custom `.scr` (trusted source only —
  it is a program) or lock-image slideshow + timeout; login icon
  square PNG 32–448 into account pictures + registry.
- **Kirra apps**: KirraWatch agent default + Backup/Rescue/Deploy/NVR
  optional; MSI upload/browse/drag-drop or pull latest from GitHub
  KirraSyncAU releases; server URL/token masked (build-time only);
  first-boot silent install with progress/log.
- **Essential Eight**: suggest + apply ML1/ML2/ML3 (ML2 suggested),
  8 control cards with warnings/tradeoffs, GPO-registry first-boot
  settings, summary report in bundle. MFA enrolment, WDAC signing,
  central GPO/Intune and backup tests remain organisation tasks.
- **KirraSecure Firewall**: Windows Firewall + DNS filtering/ad
  blocker; categories ads/trackers/malware/phishing/adult/gambling/
  social/gaming/streaming; app allow/block; allowlist domains; IP
  feeds Spamhaus DROP/FireHOL L1/IPsum; update schedule + category
  hours; KirraWatch report; guide on card. No AV option — Defender
  stays Windows default (note only).
