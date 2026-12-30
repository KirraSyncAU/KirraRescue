#!/usr/bin/env python3
"""KirraRescue Pre-Install Drivers — collect, bundle, automate, report.

Rasel direction (30 Dec 2026): Drivers drag-drop folder/zip, browse
server/this computer (network/rclone too); expected .inf/.sys/.cat plus
.exe/.msi/.cab/.zip installers/packs; instructions to collect drivers
from the brand website (HP/Dell/Lenovo/...); automate after
installation — first-boot pnputil install, Windows Update drivers,
brand support agent + winget; inject into ISO via DISM where available
(exact commands generated, honest when DISM/wimlib is missing);
progress/log; missing-driver report at first boot.

Vendor drivers are never bundled/redistributed by Kirra — the user
downloads them from the maker for their model/serial and drops them in.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import hashlib, io, json, pathlib, re, shutil, time, zipfile

ACCEPT_EXTS = (".inf", ".sys", ".cat", ".exe", ".msi", ".cab", ".zip",
               ".dll", ".mui", ".dat", ".bin")
MAX_FILE_BYTES = 500 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
MAX_ENTRIES = 5000

BRAND_SITES = [
    {"brand": "HP", "name": "HP Support — drivers & software",
     "url": "https://support.hp.com/au-en/drivers",
     "tip": "Enter model/serial → Driver Pack / SCCM pack (CAB) if offered, else chipset/network/storage/graphics drivers."},
    {"brand": "DELL", "name": "Dell Support — drivers & downloads",
     "url": "https://www.dell.com/support/home/en-au?app=drivers",
     "tip": "Enter Service Tag → Dell Command / driver pack (CAB) for the model if offered."},
    {"brand": "LENOVO", "name": "Lenovo Support — drivers",
     "url": "https://support.lenovo.com/au/en/downloads",
     "tip": "Enter model/serial → SCCM driver pack (ZIP) if offered, else individual drivers."},
    {"brand": "ACER", "name": "Acer Support — drivers & manuals",
     "url": "https://www.acer.com/au-en/support/drivers-and-manuals",
     "tip": "Enter model/SNID → chipset, LAN/WLAN, VGA, audio, touchpad drivers."},
    {"brand": "ASUS", "name": "ASUS Support — download center",
     "url": "https://www.asus.com/au/support/download-center/",
     "tip": "Enter model → chipset/network/graphics; MyASUS also updates after install."},
    {"brand": "MSI", "name": "MSI Support — downloads",
     "url": "https://www.msi.com/support/download",
     "tip": "Enter model → chipset/LAN/WLAN/VGA/audio; MSI Center updates after install."},
    {"brand": "SURFACE", "name": "Microsoft Surface drivers & firmware",
     "url": "https://support.microsoft.com/en-au/surface/download-drivers-and-firmware-for-surface-0908e2f0-4d63-515d-1293-09d3a9a8a07a",
     "tip": "Download the MSI driver/firmware pack for the exact Surface model."},
    {"brand": "SAMSUNG", "name": "Samsung Support — drivers",
     "url": "https://www.samsung.com/au/support/",
     "tip": "Enter model → drivers, or Samsung Update after install."},
    {"brand": "INTEL", "name": "Intel Download Center",
     "url": "https://www.intel.com/content/www/us/en/download-center/home.html",
     "tip": "Graphics/Wi-Fi/Bluetooth/chipset INF packs for Intel hardware."},
]

GUIDE = [
    "1. On the brand website (links below) enter the exact model + serial/Service Tag.",
    "2. Prefer the full driver pack (HP/Dell CAB, Lenovo SCCM ZIP, Surface MSI) — one file with every .inf/.sys/.cat.",
    "3. No pack? Download at least chipset, storage (Intel RST/RAID), network LAN + Wi-Fi, graphics, audio, touchpad.",
    "4. Drag-drop the folder or .zip here (or browse server/NAS, this computer, network/rclone). ZIPs are unpacked safely; .cab/.exe/.msi installers run at first boot.",
    "5. Expected inside: .inf (driver definition) + .sys (driver) + .cat (signed catalogue) together per device. An .inf alone will not install.",
    "6. After installation Kirra automates: pnputil installs the INF drivers, installers run silently where supported, Windows Update driver search runs, and the brand support agent + winget keep drivers updated. Missing/unknown devices are reported to C:\\KirraDeploy\\logs\\missing-drivers.txt.",
    "Vendor drivers are yours from the maker — Kirra never bundles or redistributes them. Only drop drivers from the official brand site.",
]


def drivers_dir(data_dir):
    return pathlib.Path(data_dir) / "preinstall-drivers"


def _safe_rel(rel):
    rel = str(rel or "").replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".", "..")]
    if not parts:
        raise ValueError("Driver file name missing.")
    clean = []
    for part in parts:
        part = re.sub(r"[^A-Za-z0-9._+ -]", "_", part).strip()
        if part in ("", ".", ".."):
            raise ValueError("Unsafe driver path: " + rel)
        clean.append(part)
    return "/".join(clean)


def _manifest_path(data_dir):
    return drivers_dir(data_dir) / "manifest.json"


def _load_manifest(data_dir):
    try:
        return json.loads(_manifest_path(data_dir).read_text())
    except Exception:
        return {"sources": [], "updated": 0}


def _save_manifest(data_dir, manifest):
    d = drivers_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    manifest["updated"] = int(time.time())
    _manifest_path(data_dir).write_text(json.dumps(manifest, indent=2))


def _store_bytes(data_dir, rel, data):
    rel = _safe_rel(rel)
    if pathlib.PurePosixPath(rel).suffix.lower() not in ACCEPT_EXTS:
        return None
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{rel} is over {MAX_FILE_BYTES // 1048576} MB — "
                         "split the driver pack or drop the extracted folder.")
    dest = drivers_dir(data_dir) / "files" / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return rel


def add_driver_bytes(data_dir, name, data, origin="this computer",
                     rel=None, progress=None):
    """Add one file (zip unpacked) or one file of a dropped folder."""
    name = pathlib.Path(name or "").name
    ext = pathlib.PurePath(name).suffix.lower()
    if ext not in ACCEPT_EXTS:
        raise ValueError(f"{name}: expected driver files .inf/.sys/.cat or "
                         "installers/packs .exe/.msi/.cab/.zip.")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{name} is over {MAX_FILE_BYTES // 1048576} MB.")
    added = []
    if ext == ".zip":
        if progress:
            progress(30, f"Unpacking {name}…")
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except Exception:
            raise ValueError(f"{name} is not a readable .zip driver pack.")
        entries = [i for i in zf.infolist() if not i.is_dir()]
        if len(entries) > MAX_ENTRIES:
            raise ValueError(f"{name} has {len(entries)} files — over the "
                             f"{MAX_ENTRIES} safety limit.")
        total = sum(i.file_size for i in entries)
        if total > MAX_TOTAL_BYTES:
            raise ValueError(f"{name} unpacks to over 2 GB — drop the "
                             "extracted driver folder instead.")
        stem = pathlib.PurePath(name).stem
        for info in entries:
            if pathlib.PurePosixPath(info.filename).suffix.lower() not in ACCEPT_EXTS:
                continue
            if progress:
                progress(60, f"Storing {pathlib.PurePosixPath(info.filename).name}…")
            stored = _store_bytes(data_dir, f"{stem}/{info.filename}",
                                  zf.read(info))
            if stored:
                added.append(stored)
        if not added:
            raise ValueError(f"{name} contains no .inf/.sys/.cat/.exe/.msi/.cab "
                             "driver files — is it the right pack?")
    else:
        stored = _store_bytes(data_dir, rel or name, data)
        if stored:
            added.append(stored)
    manifest = _load_manifest(data_dir)
    manifest["sources"].append({"name": name, "origin": origin,
                                "files": len(added), "at": int(time.time())})
    _save_manifest(data_dir, manifest)
    if progress:
        progress(100, "Drivers stored")
    return {"ok": True, "added": added, "drivers": status(data_dir)}


def add_driver_path(data_dir, path, origin="server/NAS", progress=None):
    """Add a server/NAS file, zip, or whole folder (recursive)."""
    src = pathlib.Path(path)
    if not src.exists():
        raise ValueError("Not found on this server: " + str(src))
    added = []
    if src.is_dir():
        files = [p for p in sorted(src.rglob("*")) if p.is_file()
                 and p.suffix.lower() in ACCEPT_EXTS]
        if not files:
            raise ValueError("That folder has no .inf/.sys/.cat/.exe/.msi/.cab/.zip "
                             "driver files.")
        if len(files) > MAX_ENTRIES:
            raise ValueError(f"Folder has {len(files)} driver files — over the "
                             f"{MAX_ENTRIES} safety limit.")
        for i, p in enumerate(files):
            if progress:
                progress(int((i + 1) / len(files) * 100), f"Storing {p.name}…")
            if p.suffix.lower() == ".zip":
                r = add_driver_bytes(data_dir, p.name, p.read_bytes(),
                                     origin=origin)
                added += r["added"]
            else:
                stored = _store_bytes(
                    data_dir, f"{src.name}/{p.relative_to(src).as_posix()}",
                    p.read_bytes())
                if stored:
                    added.append(stored)
        manifest = _load_manifest(data_dir)
        manifest["sources"].append({"name": src.name + " (folder)",
                                    "origin": origin, "files": len(added),
                                    "at": int(time.time())})
        _save_manifest(data_dir, manifest)
    else:
        r = add_driver_bytes(data_dir, src.name, src.read_bytes(),
                             origin=origin, progress=progress)
        added = r["added"]
    return {"ok": True, "added": added, "drivers": status(data_dir)}


def clear_drivers(data_dir):
    d = drivers_dir(data_dir) / "files"
    if d.exists():
        shutil.rmtree(d)
    _save_manifest(data_dir, {"sources": [], "updated": int(time.time())})
    return status(data_dir)


def _inventory(data_dir):
    base = drivers_dir(data_dir) / "files"
    files = []
    if base.exists():
        for p in sorted(base.rglob("*")):
            if p.is_file():
                files.append({"rel": p.relative_to(base).as_posix(),
                              "name": p.name, "size": p.stat().st_size,
                              "ext": p.suffix.lower()})
    return files


def status(data_dir):
    files = _inventory(data_dir)
    counts = {}
    for f in files:
        counts[f["ext"]] = counts.get(f["ext"], 0) + 1
    total = sum(f["size"] for f in files)
    warnings = []
    inf_dirs = {str(pathlib.PurePosixPath(f["rel"]).parent)
                for f in files if f["ext"] == ".inf"}
    for d in sorted(inf_dirs):
        exts = {f["ext"] for f in files
                if str(pathlib.PurePosixPath(f["rel"]).parent) == d}
        if ".sys" not in exts and ".cat" not in exts:
            warnings.append(f"{d}: .inf without .sys/.cat beside it — "
                            "drop the whole extracted driver folder.")
        elif ".cat" not in exts:
            warnings.append(f"{d}: no .cat catalogue — unsigned driver may "
                            "be refused by Windows; get the signed pack "
                            "from the brand site.")
    if files and not counts.get(".inf") and not counts.get(".cab") \
            and not counts.get(".exe") and not counts.get(".msi"):
        warnings.append("No .inf driver or installer yet — add the driver "
                        "pack/folder from the brand website.")
    manifest = _load_manifest(data_dir)
    return {"ok": True, "set": bool(files), "files": files[:300],
            "file_count": len(files), "counts": counts, "total_size": total,
            "total_mb": round(total / 1048576, 1),
            "inf_count": counts.get(".inf", 0),
            "installers": counts.get(".exe", 0) + counts.get(".msi", 0)
            + counts.get(".cab", 0),
            "warnings": warnings, "sources": manifest.get("sources", [])[-10:],
            "accept": list(ACCEPT_EXTS), "brands": BRAND_SITES,
            "guide": GUIDE,
            "summary": (f"Drivers: {len(files)} files "
                        f"({counts.get('.inf', 0)} INF, "
                        f"{counts.get('.sys', 0)} SYS, "
                        f"{counts.get('.cat', 0)} CAT, "
                        f"{counts.get('.exe', 0) + counts.get('.msi', 0) + counts.get('.cab', 0)} installers/packs, "
                        f"{round(total / 1048576, 1)} MB) in KirraDrivers"
                        if files else
                        "Drivers: none added yet — drop a folder/zip from "
                        "the brand website, or rely on Windows Update + "
                        "brand agent after installation")}


def bundle_files(data_dir):
    """Binary bundle/ISO files: KirraDrivers/** + C:\\KirraDeploy\\drivers."""
    base = drivers_dir(data_dir) / "files"
    out = {}
    if base.exists():
        for p in sorted(base.rglob("*")):
            if p.is_file():
                rel = p.relative_to(base).as_posix()
                blob = p.read_bytes()
                out[f"KirraDrivers/{rel}"] = blob
                out[f"sources/$OEM$/$1/KirraDeploy/drivers/{rel}"] = blob
    return out


def dism_inject_commands():
    """Exact DISM commands to inject KirraDrivers into install/boot WIM
    (Windows + ADK/DISM). Generated into the bundle; on NAS/Linux
    without DISM/wimlib drivers ship as folder + first-boot pnputil."""
    return [
        "rem KirraRescue driver injection (run on Windows, admin, DISM built in)",
        "rem Mount install.wim, add every INF in KirraDrivers, commit:",
        "mkdir C:\\KirraMount",
        "DISM /Mount-Wim /WimFile:sources\\install.wim /Index:1 /MountDir:C:\\KirraMount",
        "DISM /Image:C:\\KirraMount /Add-Driver /Driver:KirraDrivers /Recurse",
        "DISM /Unmount-Wim /MountDir:C:\\KirraMount /Commit",
        "rem Storage/network drivers Setup itself needs go into boot.wim index 2 too:",
        "DISM /Mount-Wim /WimFile:sources\\boot.wim /Index:2 /MountDir:C:\\KirraMount",
        "DISM /Image:C:\\KirraMount /Add-Driver /Driver:KirraDrivers /Recurse",
        "DISM /Unmount-Wim /MountDir:C:\\KirraMount /Commit",
        "rem Then rebuild the ISO (KirraRescue custom ISO does this part).",
        "rem No DISM/wimlib on the build host = folder + first-boot pnputil, stated plainly.",
    ]


def first_boot_driver_lines():
    """PowerShell after installation: pnputil INF install, CAB expand,
    EXE/MSI installers, Windows Update drivers, missing-driver report.
    Brand agent + winget run in the checklist first-boot section."""
    return [
        "# --- Drivers: pnputil + installers + Windows Update + report ---",
        "$kirraDrivers = $null",
        "foreach ($cand in @('C:\\KirraDeploy\\drivers', 'C:\\KirraDrivers')) { "
        "if (Test-Path $cand) { $kirraDrivers = $cand; break } }",
        "if (-not $kirraDrivers) { foreach ($drv in Get-PSDrive -PSProvider FileSystem) { "
        "$cand = Join-Path $drv.Root 'KirraDrivers'; "
        "if (Test-Path $cand) { $kirraDrivers = $cand; break } } }",
        "if ($kirraDrivers) { Write-Host \"Driver folder: $kirraDrivers\"; "
        "Get-ChildItem $kirraDrivers -Recurse -Filter *.cab | ForEach-Object { "
        "$out = Join-Path $env:TEMP ('kirra-cab-' + $_.BaseName); "
        "New-Item -ItemType Directory -Force $out | Out-Null; "
        "expand.exe $_.FullName -F:* $out | Out-Null; "
        "Write-Host \"Expanded driver CAB: $($_.Name)\" }; "
        "pnputil /add-driver \"$kirraDrivers\\*.inf\" /subdirs /install; "
        "Write-Host 'pnputil INF driver install done (see log above)'; "
        "Get-ChildItem $kirraDrivers -Recurse -Filter *.msi | ForEach-Object { "
        "Write-Host \"Installing driver MSI: $($_.Name)\"; "
        "Start-Process msiexec.exe -ArgumentList \"/i `\"$($_.FullName)`\" /qn /norestart\" -Wait }; "
        "Get-ChildItem $kirraDrivers -Recurse -Filter *.exe | ForEach-Object { "
        "Write-Host \"Running driver installer (silent switches tried): $($_.Name)\"; "
        "Start-Process $_.FullName -ArgumentList '/S','/silent','/quiet','/norestart' -Wait -ErrorAction SilentlyContinue } "
        "} else { Write-Host 'No KirraDrivers folder found - Windows Update + brand agent only' }",
        "# Windows Update drivers (built-in COM API, no extra module)",
        "try { $session = New-Object -ComObject Microsoft.Update.Session; "
        "$searcher = $session.CreateUpdateSearcher(); "
        "Write-Host 'Searching Windows Update for drivers...'; "
        "$result = $searcher.Search(\"IsInstalled=0 and Type='Driver'\"); "
        "Write-Host \"Windows Update drivers found: $($result.Updates.Count)\"; "
        "if ($result.Updates.Count -gt 0) { $downloader = $session.CreateUpdateDownloader(); "
        "$downloader.Updates = $result.Updates; $downloader.Download() | Out-Null; "
        "$installer = $session.CreateUpdateInstaller(); $installer.Updates = $result.Updates; "
        "$installResult = $installer.Install(); "
        "Write-Host \"Windows Update driver install result: $($installResult.ResultCode) reboot=$($installResult.RebootRequired)\" } "
        "} catch { Write-Host \"Windows Update driver search skipped/failed (offline?): $_\" }",
        "Write-Host 'Brand support agent + winget (checklist step) keep drivers updated after this.'",
        "# Missing / unknown driver report",
        "New-Item -ItemType Directory -Force -Path 'C:\\KirraDeploy\\logs' | Out-Null",
        "$missing = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
        "Where-Object { $_.Status -ne 'OK' -or $_.ConfigManagerErrorCode -ne 0 }",
        "$report = @('KirraRescue missing-driver report ' + (Get-Date -Format s), "
        "\"Devices with problems: $(@($missing).Count)\")",
        "foreach ($dev in $missing) { $hw = (Get-PnpDeviceProperty -InstanceId $dev.InstanceId "
        "-KeyName 'DEVPKEY_Device_HardwareIds' -ErrorAction SilentlyContinue).Data -join ', '; "
        "$report += \"- $($dev.FriendlyName) [$($dev.Class)] status=$($dev.Status) code=$($dev.ConfigManagerErrorCode) hardware=$hw\" }",
        "if (-not $missing) { $report += 'All present devices OK - no missing drivers.' }",
        "$report += 'Fix: download the driver for the hardware ID/model from the brand website, drop the folder/zip into KirraRescue Pre-Install Drivers, or run the brand support agent / Windows Update.'",
        "$report | Set-Content 'C:\\KirraDeploy\\logs\\missing-drivers.txt'",
        "$report | ForEach-Object { Write-Host $_ }",
    ]
