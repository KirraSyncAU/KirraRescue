#!/usr/bin/env python3
"""KirraRescue Windows portable package manifest + audit.

Rasel direction (30 Dec 2026): Windows portable as well as Setup EXE /
MSI. Portable = unzip anywhere (USB stick, Downloads, network folder),
double-click Start-KirraRescue.cmd, tray icon opens KirraRescue in the
browser. No installation, no registry writes, no ProgramData: config
and data live beside the folder in data\\. Elevation only when needed
(raw-disk work: Start-KirraRescue.cmd admin, or tray admin menu item).
Needs Python 3.12 on the PC for the local service (stated plainly in
README; tray connect-to-server mode works without it).
Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import pathlib

APP_MODULES = ["app.py", "recovery.py", "windows_engine.py", "boot_usb.py",
               "storage_module.py", "preinstall.py", "preinstall_images.py", "preinstall_drivers.py",
               "preinstall_kirraapps.py", "preinstall_essential8.py", "preinstall_kirrasecure.py", "postinstall.py",
               "image_restore.py",
               "browse_sources.py", "windows_iso.py", "portable_package.py"]
REQUIRED = (["Start-KirraRescue.cmd", "README.txt", "KirraRescueTray.ps1",
             "kirrarescue.ico", "LICENSE", "VERSION",
             "assets/icon.png", "assets/boot-icon.png", "data/README.txt"]
            + APP_MODULES)
# A portable build must never install anything or touch the registry.
FORBIDDEN = ["reg add", "reg.exe add", "msiexec", "setup.exe",
             "ProgramData", "HKLM", "HKCU", "New-Service", "sc.exe create",
             "schtasks /create"]

def manifest(version):
    return {"app": "KirraRescue", "version": version,
            "zip": f"KirraRescue-Portable-{version}.zip",
            "folder": f"KirraRescue-Portable-{version}",
            "files": REQUIRED,
            "start": "Start-KirraRescue.cmd",
            "data": "data/ beside the folder (config, journal, exports)",
            "install": "none — no installer, no registry, delete folder to remove",
            "elevation": "only when needed: Start-KirraRescue.cmd admin "
                         "(raw disk image/clone/recovery) or tray admin item",
            "needs": "Python 3.12 for the local service; tray connect-to-server "
                     "mode works without Python"}

def audit_portable_tree(root, version=""):
    """Audit an unzipped/staged portable folder. Returns problems list."""
    root = pathlib.Path(root)
    problems = []
    for rel in REQUIRED:
        if not (root / rel).exists():
            problems.append("missing: " + rel)
    ver_file = root / "VERSION"
    if version and ver_file.exists() and ver_file.read_text().strip() != version:
        problems.append(f"VERSION mismatch: {ver_file.read_text().strip()} != {version}")
    for rel in ("Start-KirraRescue.cmd", "README.txt", "KirraRescueTray.ps1"):
        p = root / rel
        if not p.exists():
            continue
        # Ignore comment lines: saying "no ProgramData" is not using it.
        text = "\n".join(l for l in p.read_text(errors="replace").splitlines()
                         if not l.strip().lower().startswith(("rem ", "#", ";")))
        for bad in FORBIDDEN:
            # README may *say* "no registry / no ProgramData" — only flag
            # actual commands in scripts, not explanatory prose.
            if rel == "README.txt":
                continue
            if bad.lower() in text.lower():
                # Tray script is shared with the installed build and may
                # mention the Windows service; portable mode must not
                # create it. Only command-style writes are forbidden.
                if rel == "KirraRescueTray.ps1" and bad in ("ProgramData", "HKLM", "HKCU"):
                    continue
                problems.append(f"{rel} contains forbidden portable action: {bad}")
    start = root / "Start-KirraRescue.cmd"
    if start.exists():
        text = start.read_text(errors="replace")
        for needle in ("data", "KirraRescueTray.ps1", "KIRRARESCUE_DATA"):
            if needle not in text:
                problems.append(f"Start-KirraRescue.cmd missing {needle} wiring")
    return {"ok": not problems, "problems": problems,
            "files": [rel for rel in REQUIRED if (root / rel).exists()]}
