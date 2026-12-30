#!/usr/bin/env python3
"""KirraRescue Pre-Install Windows ISO browse / export / custom ISO.

Rasel direction (30 Dec 2026): Pre-Install must let the user Browse and
select a Windows ISO (server/NAS path browser, this-computer picker /
drag-drop upload, network + cloud via browse_sources rclone remotes),
choose an export destination the same way (server folder, this-computer
save/download, rclone/cloud), and Create a bootable custom Windows ISO
from their own official Windows ISO + checklist (autounattend, debloat,
drivers, apps, branding) with job progress + checksum.

Honest tool requirements: rebuilding a bootable ISO needs xorriso or
genisoimage (Linux/NAS) or oscdimg from the Windows ADK (Windows).
Servicing install.wim itself (inject drivers / remove components inside
the image) needs DISM on Windows or wimlib; without them Kirra adds
overlay files only (autounattend.xml, first-boot script, driver folder,
branding) and says so plainly. Kirra NEVER bundles a Windows ISO —
the source is always the user's own official ISO.

Path browser safety: only folders under the configured safe roots can
be browsed/selected/written (env KIRRARESCUE_BROWSE_ROOTS, os.pathsep
separated; defaults: app data, /srv/kirra-apps, /srv, /mnt, /media and
on Windows the fixed drive roots). Symlink/traversal escapes refused.

Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import hashlib, os, pathlib, re, shutil, subprocess, tempfile, time

SECTOR = 2048
CUSTOM_OPTIONS = [
    {"id": "autounattend", "label": "autounattend.xml (name, locale, OOBE, first-logon)",
     "default": True, "needs": "overlay"},
    {"id": "debloat", "label": "⭐ Debloat (tick list from Pre-Install step: apps/capabilities/privacy-AI/services)",
     "default": True, "needs": "overlay; inside-image removal needs DISM/wimlib"},
    {"id": "drivers", "label": "🧩 Drivers folder (KirraDrivers drag-drop pack) + DISM inject commands",
     "default": False, "needs": "overlay; injecting into install.wim/boot.wim needs DISM/wimlib"},
    {"id": "apps", "label": "First-boot apps (winget) + brand agent + Kirra apps (KirraWatch agent etc)",
     "default": True, "needs": "overlay"},
    {"id": "branding", "label": "Kirra branding files (README, OEM info, wallpaper note)",
     "default": True, "needs": "overlay"},
    {"id": "images", "label": "🖼 Wallpaper / lock / logon images (KirraPreInstall/assets + OEM backgrounds 1920x1080)",
     "default": True, "needs": "overlay; set images in Customize first"},
]
# Conservative consumer-app removal list for the generated debloat script.
# The script logs and continues; nothing is removed at ISO-build time.
DEBLOAT_APPS = ["Microsoft.BingNews", "Microsoft.BingWeather",
                "Microsoft.GetHelp", "Microsoft.Getstarted",
                "Microsoft.MicrosoftSolitaireCollection",
                "Microsoft.People", "Microsoft.Todos",
                "Microsoft.WindowsFeedbackHub", "Microsoft.XboxApp",
                "Microsoft.ZuneMusic", "Microsoft.ZuneVideo",
                "Clipchamp.Clipchamp", "MicrosoftTeams"]
TOOLS = [
    {"id": "xorriso", "label": "xorriso", "exe": ["xorriso"],
     "purpose": "extract + rebuild bootable ISO (BIOS + UEFI El Torito)",
     "install": "apt install xorriso  ·  winget install GNU.Xorriso (or use oscdimg on Windows)"},
    {"id": "genisoimage", "label": "genisoimage / mkisofs", "exe": ["genisoimage", "mkisofs"],
     "purpose": "rebuild bootable ISO from an extracted folder (cannot extract an ISO itself)",
     "install": "apt install genisoimage"},
    {"id": "oscdimg", "label": "oscdimg (Windows ADK Deployment Tools)", "exe": ["oscdimg", "oscdimg.exe"],
     "purpose": "rebuild bootable Windows ISO on Windows (mount source ISO, copy, oscdimg)",
     "install": "Install Windows ADK Deployment Tools from Microsoft — Kirra never bundles it"},
    {"id": "dism", "label": "DISM (Windows)", "exe": ["dism", "dism.exe"],
     "purpose": "service install.wim/boot.wim: inject drivers, remove components inside the image",
     "install": "Built into Windows / Windows ADK"},
    {"id": "wimlib", "label": "wimlib (wimlib-imagex)", "exe": ["wimlib-imagex", "wimlib-imagex.exe"],
     "purpose": "inspect/apply/update WIM images on Linux/NAS",
     "install": "apt install wimtools  ·  wimlib.net download on Windows"},
]

def human_size(n):
    try: n = float(n)
    except Exception: return str(n or "")
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1000

# --------------------------------------------------------------- safe roots
def safe_roots(data_dir=None, env=None):
    """Configured browse roots. Only these trees may be browsed/written."""
    env = os.environ if env is None else env
    raw = env.get("KIRRARESCUE_BROWSE_ROOTS", "")
    if raw.strip():
        paths = [p.strip() for p in raw.split(os.pathsep) if p.strip()]
    elif os.name == "nt":
        paths = [str(data_dir)] if data_dir else []
        paths += [f"{chr(c)}:\\" for c in range(ord("C"), ord("Z") + 1)
                  if pathlib.Path(f"{chr(c)}:\\").exists()]
    else:
        paths = [str(data_dir)] if data_dir else []
        paths += ["/srv/kirra-apps", "/srv", "/mnt", "/media"]
    out, seen = [], set()
    for p in paths:
        try: rp = pathlib.Path(p).expanduser().resolve()
        except Exception: continue
        if str(rp) in seen: continue
        seen.add(str(rp))
        label = ("This server / NAS — " + str(rp)) if str(rp) not in ("/",) else "This server / NAS — /"
        out.append({"path": str(rp), "label": label, "exists": rp.exists()})
    return out

def _root_paths(roots):
    if roots is None:
        roots = safe_roots()
    return [pathlib.Path(r["path"] if isinstance(r, dict) else r).resolve() for r in roots]

def resolve_under_roots(path, roots=None, must_exist=True):
    """Resolve path and refuse anything outside the safe roots."""
    if not str(path or "").strip():
        raise ValueError("Choose a folder/file first (Browse).")
    target = pathlib.Path(str(path)).expanduser().resolve()
    allowed = _root_paths(roots)
    if not any(target == r or r in target.parents for r in allowed):
        raise ValueError("Path is outside the allowed browse roots ("
                         + ", ".join(str(r) for r in allowed)
                         + "). Set KIRRARESCUE_BROWSE_ROOTS on the server to allow more.")
    if must_exist and not target.exists():
        raise ValueError("Not found on this server: " + str(target))
    return target

def browse_path(path="", roots=None, iso_only=True):
    """Visual path browser for the server/NAS. Empty path = safe roots."""
    roots = safe_roots() if roots is None else roots
    if not str(path or "").strip():
        items = [{"name": r["label"], "path": r["path"], "dir": True,
                  "size": 0, "size_human": "", "is_iso": False,
                  "exists": r["exists"]} for r in roots]
        return {"ok": True, "path": "", "parent": "", "roots": roots, "items": items}
    target = resolve_under_roots(path, roots)
    if not target.is_dir():
        raise ValueError("Not a folder: " + str(target))
    allowed = _root_paths(roots)
    parent = str(target.parent) if any(target.parent == r or r in target.parent.parents
                                       for r in allowed) else ""
    items = []
    for p in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:500]:
        try:
            # Refuse symlink escapes: only list entries that stay in roots.
            rp = p.resolve()
            if not any(rp == r or r in rp.parents for r in allowed):
                continue
            st = p.stat()
        except OSError:
            continue
        is_iso = p.is_file() and p.suffix.lower() == ".iso"
        if iso_only and p.is_file() and not is_iso:
            continue
        items.append({"name": p.name, "path": str(p), "dir": p.is_dir(),
                      "size": st.st_size if p.is_file() else 0,
                      "size_human": human_size(st.st_size) if p.is_file() else "",
                      "is_iso": is_iso, "exists": True,
                      "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
    return {"ok": True, "path": str(target), "parent": parent,
            "roots": roots, "items": items}

# --------------------------------------------------------------- ISO inspect
def _iso9660_files(f, max_entries=4000):
    """Best-effort ISO9660 root walk -> lowercase posix paths.
    Windows ISOs also carry UDF; ISO9660 names (8.3, ;1) still reveal
    sources/install.wim, boot/etfsboot.com, efi/.../efisys.bin."""
    f.seek(16 * SECTOR)
    pvd = f.read(SECTOR)
    if len(pvd) < 190 or pvd[1:6] != b"CD001":
        return [], ""
    volume = pvd[40:72].decode("ascii", "replace").strip()
    root_rec = pvd[156:190]
    extent = int.from_bytes(root_rec[2:6], "little")
    size = int.from_bytes(root_rec[10:14], "little")
    found, stack = [], [(extent, size, "")]
    while stack and len(found) < max_entries:
        ext, sz, prefix = stack.pop()
        f.seek(ext * SECTOR)
        data = f.read(sz)
        off = 0
        while off < len(data):
            rec_len = data[off]
            if rec_len == 0:  # padding to next sector
                off = (off // SECTOR + 1) * SECTOR
                continue
            rec = data[off:off + rec_len]
            off += rec_len
            if len(rec) < 34:
                continue
            name_len = rec[32]
            raw = rec[33:33 + name_len]
            if raw in (b"\x00", b"\x01"):
                continue
            name = raw.decode("ascii", "replace").split(";")[0].lower()
            flags = rec[25]
            rel = (prefix + "/" + name).strip("/")
            if flags & 2:
                stack.append((int.from_bytes(rec[2:6], "little"),
                              int.from_bytes(rec[10:14], "little"), rel))
            else:
                found.append(rel)
    return found, volume

def inspect_iso(path, roots=None, compute_hash=False):
    """Inspect a selected ISO: size, ISO9660/El Torito, Windows markers."""
    target = resolve_under_roots(path, roots) if roots is not None else pathlib.Path(str(path)).resolve()
    if not target.exists():
        raise ValueError("ISO not found: " + str(target))
    if target.suffix.lower() != ".iso":
        raise ValueError("Select a .iso file (your official Windows ISO).")
    size = target.stat().st_size
    info = {"ok": True, "path": str(target), "name": target.name, "size": size,
            "size_human": human_size(size), "iso9660": False, "volume_id": "",
            "el_torito": False, "bootable_bios": False, "bootable_uefi": False,
            "windows": False, "markers": {}, "warnings": [],
            "note": "Kirra never bundles a Windows ISO — this is your own official ISO."}
    with open(target, "rb") as f:
        files, volume = _iso9660_files(f)
        info["iso9660"] = bool(volume) or bool(files)
        info["volume_id"] = volume
        f.seek(17 * SECTOR)
        boot_rec = f.read(SECTOR)
        info["el_torito"] = b"EL TORITO SPECIFICATION" in boot_rec
    names = set(files)
    markers = {
        "setup.exe": "setup.exe" in names,
        "sources/install.wim": "sources/install.wim" in names,
        "sources/install.esd": "sources/install.esd" in names,
        "sources/boot.wim": "sources/boot.wim" in names,
        "boot/etfsboot.com": "boot/etfsboot.com" in names,
        "efi/microsoft/boot/efisys.bin": "efi/microsoft/boot/efisys.bin" in names,
        "efi/boot/bootx64.efi": "efi/boot/bootx64.efi" in names,
        "autounattend.xml": "autounattend.xml" in names,
    }
    info["markers"] = markers
    info["file_count"] = len(files)
    info["bootable_bios"] = bool(info["el_torito"] and markers["boot/etfsboot.com"])
    info["bootable_uefi"] = bool(markers["efi/microsoft/boot/efisys.bin"]
                                 or markers["efi/boot/bootx64.efi"])
    info["windows"] = bool(markers["setup.exe"] and
                           (markers["sources/install.wim"] or markers["sources/install.esd"]))
    if not info["iso9660"]:
        info["warnings"].append("No ISO9660 volume found — UDF-only or not a real ISO; "
                                "custom build may fail, check the download checksum.")
    if info["iso9660"] and not info["windows"]:
        info["warnings"].append("Windows Setup markers not found (setup.exe + sources/install.wim|esd) — "
                                "is this a Windows installation ISO?")
    if size < 100 * 1024 * 1024:
        info["warnings"].append("ISO is under 100 MB — a full Windows ISO is several GB; "
                                "this looks like a stub/test file.")
    if compute_hash:
        info["sha256"] = sha256_file(target)
    return info

def sha256_file(path, progress=None):
    h, total = hashlib.sha256(), pathlib.Path(path).stat().st_size or 1
    done = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk: break
            h.update(chunk); done += len(chunk)
            if progress: progress(min(99, int(done / total * 100)), "Checksum…")
    return h.hexdigest()

# --------------------------------------------------------------- export plan
EXPORT_KINDS = ("server", "this-computer", "rclone", "cloud")
def export_plan(kind, filename="", server_folder="", remote="", remote_path="",
                roots=None, data_dir=None):
    """Validate an export destination choice (bundle or custom ISO).
    server: folder under safe roots on this server/NAS.
    this-computer: browser save/download picker (File System Access API
    with download fallback) — file is built on the server, then saved
    by the PC accessing the browser. rclone/cloud: Connected Remote."""
    kind = (kind or "server").strip().lower()
    if kind not in EXPORT_KINDS:
        raise ValueError("Export destination must be server, this-computer, rclone or cloud.")
    safe_name = pathlib.Path(str(filename or "KirraCustom-Windows.iso")).name
    if not safe_name or safe_name in (".", ".."):
        raise ValueError("Export file name required.")
    plan = {"ok": True, "kind": kind, "filename": safe_name,
            "label": {"server": "This server / NAS folder",
                      "this-computer": "This computer (browser save picker / download)",
                      "rclone": "Network share (rclone remote)",
                      "cloud": "Kirra cloud share (rclone remote)"}[kind]}
    if kind == "server":
        if not str(server_folder or "").strip():
            raise ValueError("Browse and choose a destination folder on this server / NAS first.")
        folder = resolve_under_roots(server_folder, roots, must_exist=False)
        if folder.exists() and not folder.is_dir():
            raise ValueError("Destination is not a folder: " + str(folder))
        dest = folder / safe_name
        plan.update({"folder": str(folder), "dest": str(dest),
                     "exists": dest.exists(),
                     "steps": [f"Write to {dest} on this server / NAS",
                               "Show progress + sha256 checksum when done",
                               "Existing file is never silently overwritten — pick a new name if it exists"]})
    elif kind == "this-computer":
        staging = pathlib.Path(data_dir or ".") / "exports"
        plan.update({"folder": str(staging), "dest": str(staging / safe_name),
                     "exists": (staging / safe_name).exists(),
                     "steps": ["Build/write on this server first (progress shown)",
                               "Then your browser opens the save picker for this computer "
                               "(showSaveFilePicker where available, normal download otherwise)",
                               "Honest limit: a browser cannot write silently to a chosen PC folder"]})
    else:
        remote = str(remote or "").strip()
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,40}$", remote):
            raise ValueError("Choose a Connected Remote first (Browse sources → network/cloud).")
        rp = str(remote_path or "").strip().strip("/")
        if ".." in pathlib.PurePosixPath(rp).parts or any(c in rp for c in ";\n\r`$|&<>"):
            raise ValueError("Remote folder path is not allowed.")
        target = remote + ":" + ((rp + "/") if rp else "") + safe_name
        staging = pathlib.Path(data_dir or ".") / "exports"
        plan.update({"remote": remote, "remote_path": rp, "dest": target,
                     "staging": str(staging / safe_name), "exists": False,
                     "steps": ["Build/write on this server first (progress shown)",
                               f"Upload with rclone to {target} (progress shown)",
                               "Secrets stay in rclone.conf (0600), never shown in the browser"]})
    return plan

# --------------------------------------------------------------- custom ISO
def tool_status(which=None):
    which = which or shutil.which
    out = []
    for t in TOOLS:
        found = next((which(e) for e in t["exe"] if which(e)), "")
        out.append({**t, "found": bool(found), "path": found or ""})
    by_id = {t["id"]: t for t in out}
    rebuild = by_id["xorriso"]["found"] or by_id["oscdimg"]["found"] or by_id["genisoimage"]["found"]
    extract = by_id["xorriso"]["found"] or by_id["oscdimg"]["found"]
    return {"tools": out, "can_rebuild": bool(rebuild), "can_extract": bool(extract),
            "can_service_wim": bool(by_id["dism"]["found"] or by_id["wimlib"]["found"]),
            "message": ("Bootable ISO rebuild ready ("
                        + ", ".join(t["label"] for t in out if t["found"]) + ")."
                        if extract else
                        "No ISO rebuild tool found yet — install xorriso (NAS/Linux) or "
                        "oscdimg from the Windows ADK (Windows), then reopen Pre-Install. "
                        "genisoimage alone can rebuild from a folder but cannot extract your ISO. "
                        "DISM (Windows) / wimlib is only needed to service install.wim itself.")}

def normalise_options(options=None):
    options = options or {}
    return {o["id"]: bool(options.get(o["id"], o["default"])) for o in CUSTOM_OPTIONS}

def custom_iso_plan(source_iso, export, options=None, roots=None, tools=None,
                    checklist_name=""):
    """Plan (no writes): source inspect + export dest + checklist + tools."""
    if not isinstance(export, dict) or not export.get("ok"):
        raise ValueError("Choose an export destination first (server / this computer / rclone / cloud).")
    src = resolve_under_roots(source_iso, roots) if roots is not None \
        else pathlib.Path(str(source_iso)).resolve()
    info = inspect_iso(src)
    opts = normalise_options(options)
    dest = export.get("staging") or export["dest"]
    if pathlib.Path(dest).resolve() == src:
        raise ValueError("Custom ISO destination must not overwrite the source Windows ISO.")
    if not str(dest).lower().endswith(".iso"):
        raise ValueError("Custom ISO destination must end in .iso")
    ts = tools or tool_status()
    stages = [
        (5, "Inspect source ISO (Windows markers, boot images)"),
        (15, "Extract source ISO to staging (xorriso / mount+copy for oscdimg)"),
    ]
    if opts["autounattend"]:
        stages.append((35, "Add autounattend.xml from the Pre-Install checklist"))
    if opts["apps"]:
        stages.append((45, "Add KirraPreInstall/first-boot.ps1 (brand agent + winget apps)"))
    if opts["debloat"]:
        stages.append((55, "Add ⭐ Debloat + Privacy/AI + Customize first-boot scripts (logged, continues on failure)"))
    if opts["drivers"]:
        stages.append((62, "Add KirraDrivers folder (inject into install.wim needs DISM/wimlib)"))
    if opts["branding"]:
        stages.append((68, "Add Kirra branding files (README / OEM info)"))
    if opts.get("images"):
        stages.append((72, "Add wallpaper/lock images: KirraPreInstall/assets + "
                           "$OEM$ C:\\Windows\\Web\\Wallpaper\\Kirra + backgroundDefault.jpg"))
    stages += [(78, "Rebuild bootable ISO (BIOS + UEFI El Torito)"),
               (92, "Verify output ISO boot markers"),
               (97, "sha256 checksum"),
               (100, "Export to chosen destination")]
    warnings = list(info["warnings"])
    if opts["drivers"] and not ts["can_service_wim"]:
        warnings.append("Drivers: no DISM/wimlib here, so drivers ship in KirraDrivers folder only — "
                        "they are not injected into install.wim/boot.wim. Inject on Windows with DISM if Setup needs them to see the disk.")
    if opts["debloat"] and not ts["can_service_wim"]:
        warnings.append("Debloat runs at first boot (script), it does not remove components inside install.wim — that needs DISM/wimlib.")
    if not ts["can_extract"]:
        warnings.append(ts["message"])
    return {"ok": True, "source": info, "export": export, "options": opts,
            "option_labels": CUSTOM_OPTIONS, "dest": dest,
            "computer_name": checklist_name, "tools": ts,
            "can_build": bool(ts["can_extract"]),
            "stages": [{"pct": p, "label": l} for p, l in stages],
            "warnings": warnings,
            "never_bundled": "Source Windows ISO is your own official ISO — Kirra never bundles or redistributes Windows."}

def debloat_script(selection=None):
    """Standalone debloat.ps1 from the Pre-Install tick list."""
    import preinstall as _pre
    return _pre.debloat_script(selection)

def overlay_files(bundle, options):
    """Files injected into the custom ISO staging tree (rel -> text)."""
    opts = normalise_options(options)
    files = {}
    bundle_files = (bundle or {}).get("files") or {}
    if opts["autounattend"] and bundle_files.get("autounattend.xml"):
        files["autounattend.xml"] = bundle_files["autounattend.xml"]
    if opts["apps"]:
        for rel in ("KirraPreInstall/first-boot.ps1", "KirraPreInstall/customize.ps1",
                    "KirraPreInstall/preinstall-profile.json",
                    "KirraPreInstall/README.txt"):
            if bundle_files.get(rel):
                files[rel] = bundle_files[rel]
    if opts["debloat"]:
        selection = ((bundle or {}).get("profile") or {}).get("debloat")
        files["KirraPreInstall/debloat.ps1"] = debloat_script(selection)
    if opts["drivers"]:
        files["KirraDrivers/README.txt"] = (
            "Put extracted driver folders (.inf/.sys/.cat) here before building,\n"
            "or copy them in after install. To inject into install.wim/boot.wim\n"
            "use DISM on Windows: DISM /Image:<mount> /Add-Driver /Driver:KirraDrivers /Recurse\n"
            "Kirra never bundles vendor drivers - use the maker's official driver pack.\n")
    if opts["branding"]:
        _brand = (((bundle or {}).get("profile") or {}).get("customize") or {}).get("branding") or {}
        files["KirraBranding/README.txt"] = (
            "Custom Windows ISO created with KirraRescue Pre-Install.\n"
            f"OEM manufacturer: {_brand.get('manufacturer', 'KirraSyncAU')}\n"
            f"Support: {_brand.get('support_url', '')} {_brand.get('support_phone', '')}\n"
            "Concept, founder and project management: Rasel Mahmud (KirraSyncAU).\n"
            "Developers: Ashi and Arizrah. MIT. KirraSyncAU@gmail.com\n"
            "Windows itself is Microsoft's - this ISO was built from your own official ISO.\n")
        files["sources/$OEM$/$$/System32/OEMDefaultAssociations.xml"] = (
            "<!-- Kirra branding placeholder: OEM info applied by first-boot script. -->\n")
    binary = (bundle or {}).get("binary_files") or {}
    if opts.get("images") or opts["branding"]:
        # Binary wallpaper/lock/icon/screensaver assets: bundle assets,
        # $OEM$ Windows backgrounds, C:\\KirraDeploy\\assets for first-boot.
        for rel, blob in binary.items():
            if rel.startswith(("KirraPreInstall/assets/", "KirraBranding/",
                               "sources/$OEM$/$$/Web/", "sources/$OEM$/$$/System32/",
                               "sources/$OEM$/$1/KirraDeploy/assets/",
                               "sources/$OEM$/$1/ProgramData/")):
                files[rel] = blob
    if opts["drivers"]:
        for rel, blob in binary.items():
            if rel.startswith(("KirraDrivers/",
                               "sources/$OEM$/$1/KirraDeploy/drivers/")):
                files[rel] = blob
        # DISM injection commands + driver README from bundle text files
        for rel in ("KirraDrivers/inject-drivers-dism.cmd",
                    "KirraDrivers/README.txt"):
            if bundle_files.get(rel):
                files[rel] = bundle_files[rel]
    if opts["apps"]:
        for rel, blob in binary.items():
            if rel.startswith(("KirraApps/",
                               "sources/$OEM$/$1/KirraDeploy/kirra-apps/")):
                files[rel] = blob
    return files

def build_commands(source, staging, dest, tools=None):
    """Exact rebuild commands for the available tool (pure, testable)."""
    ts = tools or tool_status()
    by_id = {t["id"]: t for t in ts["tools"]}
    staging, dest, source = str(staging), str(dest), str(source)
    if by_id["xorriso"]["found"]:
        return {"tool": "xorriso",
                "extract": ["xorriso", "-osirrox", "on", "-indev", source,
                            "-extract", "/", staging],
                "rebuild": ["xorriso", "-as", "mkisofs", "-iso-level", "3",
                            "-R", "-J", "-joliet-long", "-D", "-N",
                            "-relaxed-filenames", "-V", "KIRRA_CUSTOM_WIN",
                            "-o", dest,
                            "-b", "boot/etfsboot.com", "-no-emul-boot",
                            "-boot-load-size", "8", "-boot-info-table",
                            "-eltorito-alt-boot",
                            "-e", "efi/microsoft/boot/efisys.bin", "-no-emul-boot",
                            staging]}
    if by_id["oscdimg"]["found"]:
        return {"tool": "oscdimg",
                "extract": ["powershell", "-NoProfile", "-Command",
                            f"$img = Mount-DiskImage -ImagePath '{source}' -PassThru; "
                            "$drv = ($img | Get-Volume).DriveLetter; "
                            f"Copy-Item \"$drv`:\\*\" '{staging}' -Recurse -Force; "
                            "Dismount-DiskImage -ImagePath '" + source + "'"],
                "rebuild": ["oscdimg", "-m", "-o", "-u2", "-udfver102",
                            "-bootdata:2#p0,e,b" + staging + "\\boot\\etfsboot.com"
                            "#pEF,e,b" + staging + "\\efi\\microsoft\\boot\\efisys.bin",
                            staging, dest]}
    if by_id["genisoimage"]["found"]:
        return {"tool": "genisoimage", "extract": [],
                "rebuild": ["genisoimage", "-iso-level", "3", "-R", "-J",
                            "-joliet-long", "-D", "-N", "-relaxed-filenames",
                            "-V", "KIRRA_CUSTOM_WIN", "-o", dest,
                            "-b", "boot/etfsboot.com", "-no-emul-boot",
                            "-boot-load-size", "8", "-boot-info-table",
                            "-eltorito-alt-boot",
                            "-e", "efi/microsoft/boot/efisys.bin", "-no-emul-boot",
                            staging],
                "error": "genisoimage can rebuild but cannot extract your ISO — "
                         "install xorriso (NAS/Linux) or oscdimg/ADK (Windows) to build."}
    return {"tool": "", "extract": [], "rebuild": [], "error": ts["message"]}

def build_custom_iso(plan, bundle, progress=None, runner=None, staging_root=None):
    """Build the custom ISO. Real extract -> overlay -> rebuild -> verify
    -> checksum. Returns {ok, dest, sha256, size, inspect, log} or
    {error, log} plainly when tools are missing/fail — never fake."""
    log = []
    def prog(pct, label):
        log.append(label)
        if progress: progress(pct, label)
    cmds = build_commands(plan["source"]["path"], "<staging>", plan["dest"],
                          plan.get("tools"))
    if cmds.get("error") or not cmds["extract"]:
        return {"error": cmds.get("error") or plan["tools"]["message"], "log": log}
    run = runner or (lambda argv: subprocess.run(argv, capture_output=True,
                                                 text=True, timeout=7200))
    dest = pathlib.Path(plan["dest"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        return {"error": f"Destination already exists: {dest} — choose a new name "
                         "(source and existing files are never overwritten).", "log": log}
    staging = pathlib.Path(tempfile.mkdtemp(prefix="kirra-custom-iso-",
                                            dir=str(staging_root) if staging_root else None))
    try:
        prog(5, "Inspect source ISO: " + plan["source"]["name"])
        cmds = build_commands(plan["source"]["path"], staging, dest, plan.get("tools"))
        prog(15, f"Extracting source ISO with {cmds['tool']} (several GB, progress in task bar)…")
        r = run(cmds["extract"])
        if r.returncode != 0:
            tail = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()
            return {"error": "ISO extract failed: " + (tail[-1] if tail else str(r.returncode)),
                    "log": log}
        # xorriso extract preserves read-only modes; make writable for overlay.
        for p in staging.rglob("*"):
            try: os.chmod(p, 0o755 if p.is_dir() else 0o644)
            except OSError: pass
        files = overlay_files(bundle, plan["options"])
        for rel, content in files.items():
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content)
        prog(68, "Checklist overlay added: " + (", ".join(sorted(files)) or "none"))
        # Boot images must exist or the rebuild is not bootable — say so.
        bios = (staging / "boot/etfsboot.com").exists()
        uefi = (staging / "efi/microsoft/boot/efisys.bin").exists()
        if not bios and not uefi:
            return {"error": "Source ISO has no boot/etfsboot.com or efi/microsoft/boot/efisys.bin — "
                             "cannot rebuild a bootable ISO from it. Use an official Windows ISO.",
                    "log": log}
        if not uefi:
            log.append("Warning: no UEFI boot image in source — output boots BIOS only.")
            cmds["rebuild"] = [a for a in cmds["rebuild"]
                               if "efisys" not in a and a != "-eltorito-alt-boot"]
            # drop the now-dangling -e flag pair left by the filter above
            cleaned, skip = [], False
            for a in cmds["rebuild"]:
                if skip: skip = False; continue
                if a == "-e": skip = True; continue
                cleaned.append(a)
            cmds["rebuild"] = cleaned
        prog(78, f"Rebuilding bootable ISO with {cmds['tool']}…")
        r = run(cmds["rebuild"])
        if r.returncode != 0 or not dest.exists():
            tail = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()
            return {"error": "ISO rebuild failed: " + (tail[-1] if tail else str(r.returncode)),
                    "log": log}
        prog(92, "Verifying output ISO boot markers…")
        info = inspect_iso(dest)
        prog(97, "sha256 checksum…")
        digest = sha256_file(dest)
        (dest.parent / (dest.name + ".sha256")).write_text(
            f"{digest}  {dest.name}\n")
        prog(100, "Custom ISO ready: " + str(dest))
        return {"ok": True, "dest": str(dest), "name": dest.name,
                "size": dest.stat().st_size, "size_human": human_size(dest.stat().st_size),
                "sha256": digest, "inspect": info, "log": log,
                "checksum_file": str(dest.parent / (dest.name + ".sha256"))}
    finally:
        shutil.rmtree(staging, ignore_errors=True)
