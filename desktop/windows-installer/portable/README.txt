KirraRescue - Windows PORTABLE
==============================
Concept, founder and project management: Rasel Mahmud (KirraSyncAU).
Developers: Ashi and Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
GitHub: https://github.com/KirraSyncAU/KirraRescue

No installation. No registry. Nothing is copied to Program Files or
ProgramData. Unzip anywhere (USB stick, Downloads, network folder),
double-click Start-KirraRescue.cmd, and the shield tray icon opens
KirraRescue in your browser (http://127.0.0.1:8772).
Config and data live beside this folder in data\ - carry the folder
and your settings travel with it. Delete the folder to remove it.

Start
-----
1. Double-click Start-KirraRescue.cmd (no admin prompt).
2. Right-click the tray icon near the clock (click ^ if hidden):
   Start local Rescue service, then Open KirraRescue.
3. Or Connect to KirraNAS / Rescue server from the tray menu -
   that mode needs no local service at all.

Admin only when needed
----------------------
Browse, Pre-Install checklist + Debloat, Windows ISO browse/export and
Create bootable custom Windows ISO work without admin. Raw-disk work
(image / clone / recovery / wipe of internal disks) needs elevation:
run  Start-KirraRescue.cmd admin  or tray "Start local Rescue service
(admin - raw disks)" and accept the Windows prompt.

Needs Python 3.12 for the local service
---------------------------------------
The local service is Python (app.py + modules in this folder).
If Python is missing the tray says so plainly; install it once with:
  winget install -e --id Python.Python.3.12
or from python.org. Connect-to-server tray mode works without Python.

First run creates your admin account in the browser (stored hashed in
data\config.json). Installed from KirraNAS instead? Use the App Store
build with SSO - portable is the standalone/USB option.

Windows ISO note: Kirra never bundles Windows. Pre-Install ISO browse
selects your own official Windows ISO (this PC picker/drag-drop,
server/NAS folder, network/cloud remote) and can create a bootable
custom ISO from it (autounattend + Debloat + drivers/apps/branding).
Rebuilding needs xorriso (NAS/Linux) or oscdimg from the Windows ADK;
the app states tool requirements plainly before building.
Portable opens straight in - NO login, local-only (127.0.0.1). Optional lock: Settings > Portable lock. Installed/NAS version keeps login + KirraNAS SSO.
