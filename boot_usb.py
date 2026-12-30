#!/usr/bin/env python3
"""KirraBoot — drag-and-drop multiboot USB creator inside KirraRescue.

Clean-room design (Rasel Mahmud, 30 Dec 2026): one USB disk holds many
ISOs. The visible exFAT partition (KIRRA_ISOS) has an /ISO folder created
by default — the user just drags & drops .iso files into it from Windows
Explorer / Linux / macOS Finder, no app needed after creation, and the
boot menu picks them up. Space is shared by all ISOs, never wasted on a
single-ISO disk.

Two discovery layers, both honest:
1. Boot time: the GRUB menu script scans /ISO/*.iso (and subfolders)
   when the PC boots and builds menu entries dynamically.
2. App side: when a KirraBoot USB is plugged in, KirraRescue detects it,
   scans the ISO folder and regenerates the saved menu (fallback list),
   preserving every ISO.

Safety: USB/removable target only, typed ERASE + serial confirm, create
is verified (partitions, ISO folder, README, boot files) before success
is claimed. Windows/Linux/macOS installer ISOs are user-supplied only,
never bundled. Secure Boot / Windows-ISO boot limits stated plainly.

Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import hashlib, json, os, pathlib, re, shutil, subprocess, tempfile, time

ESP_MB = 512
MIN_USB_BYTES = 4 << 30
ISO_DIR_NAME = "ISO"            # visible folder the user drags ISOs into
LEGACY_ISO_DIR_NAME = "isos"    # v0.2.0 layout, still read
PERSIST_DIR_NAME = "persistence"
DATA_LABEL = "KIRRA_ISOS"
BOOT_LABEL = "KIRRA_BOOT"
MARKER_NAME = "KIRRA_BOOT.txt"

README_TEXT = """KirraBoot multiboot USB - by KirraRescue (KirraSyncAU)
========================================================

HOW TO USE (no app needed after this USB is created)
----------------------------------------------------
1. Drag and drop your .iso files into the ISO folder on this drive
   (the big KIRRA_ISOS partition you are looking at now).
   You can make subfolders inside ISO, e.g. ISO/Linux, ISO/Windows.
   File names with spaces are fine.
2. Safely eject the USB, plug it into the PC you want to boot, and
   choose this USB in the PC boot menu (often F12 / F8 / Esc at start).
3. KirraBoot scans the ISO folder at boot and shows every ISO in the
   menu. Pick one and it boots. Add or delete ISOs any time - the
   menu updates itself next boot. One USB, many ISOs, no wasted space.

PLEASE DO NOT
-------------
- Do not format this drive or delete the ISO folder / this README.
- Do not rename the ISO folder. ISOs outside the ISO folder are not
  shown in the boot menu.
- The small KIRRA_BOOT partition holds the boot menu - leave it alone.

GOOD TO KNOW
------------
- KirraRescue / KirraNAS / Linux ISOs boot directly from the menu.
- Windows installer ISOs are listed, but booting them needs the
  wimboot helper (not included yet) - KirraRescue says so plainly.
- macOS installers only work on Apple hardware (Apple recovery).
- Secure Boot: KirraBoot is not Microsoft-signed yet. If the PC
  refuses to boot this USB, turn Secure Boot off in BIOS/UEFI setup.
- Persistence (Linux live ISOs): KirraRescue can add a persistence
  file next to an ISO so settings/files survive reboots.

Concept, founder and project management: Rasel Mahmud.
Developers: Ashi and Arizrah. MIT licence. KirraSyncAU@gmail.com
"""

# ---------------------------------------------------------------- safety
def validate_boot_target(disk, confirm="", serial_confirm=""):
    """Only USB/removable, never internal/system/pool. Typed ERASE and
    the disk serial (or model when no serial) must match."""
    if not disk:
        return "Choose a detected USB disk — rescan first"
    if disk.get("system"):
        return "Refused: that is the system disk"
    if disk.get("pool"):
        return "Refused: that is a storage pool / RAID / LVM member"
    if not (disk.get("usb") or disk.get("removable")):
        return ("Refused: KirraBoot only writes to USB/removable disks — "
                "that disk is internal. Plug in a USB stick/HDD and rescan.")
    if (disk.get("size_bytes") or 0) and disk["size_bytes"] < MIN_USB_BYTES:
        return "Refused: USB disk is smaller than 4 GB — too small for boot + ISOs"
    if confirm != "ERASE":
        return "Type ERASE to confirm — the whole USB disk will be erased"
    expected = (disk.get("serial") or disk.get("model") or "").strip()
    if expected and serial_confirm.strip() != expected:
        return (f"Type the disk serial to confirm the right USB disk: {expected} "
                f"({disk.get('model','')} {disk.get('size_human','')})")
    return ""

def partition_path(disk_path, number):
    """Partition device path: /dev/sdb1, /dev/nvme0n1p1, /dev/mmcblk0p1."""
    sep = "p" if re.search(r"\d$", disk_path or "") else ""
    return f"{disk_path}{sep}{number}"

def layout_plan(disk):
    """Partition layout + per-OS command plans (preview, no writes)."""
    path = disk.get("path", "")
    num = disk.get("number")
    esp = ESP_MB << 20
    data = max((disk.get("size_bytes") or 0) - esp, 0)
    p1, p2 = partition_path(path, 1), partition_path(path, 2)
    linux = [
        ["parted", "-s", path, "mklabel", "gpt"],
        ["parted", "-s", path, "mkpart", BOOT_LABEL, "fat32", "1MiB", f"{ESP_MB + 1}MiB"],
        ["parted", "-s", path, "set", "1", "esp", "on"],
        ["parted", "-s", path, "mkpart", DATA_LABEL, "1", f"{ESP_MB + 1}MiB", "100%"],
        ["mkfs.vfat", "-F", "32", "-n", BOOT_LABEL, p1],
        ["mkfs.exfat", "-n", DATA_LABEL, p2],
        ["grub-install", "--target=x86_64-efi", "--efi-directory=<boot-mount>",
         "--boot-directory=<boot-mount>/boot", "--removable"],
        ["grub-install", "--target=i386-pc", "--boot-directory=<boot-mount>/boot", path],
    ]
    diskpart = "\n".join([
        f"select disk {num}", "clean", "convert gpt",
        f"create partition efi size={ESP_MB}", f"format fs=fat32 label={BOOT_LABEL} quick",
        "assign letter=S", "create partition primary",
        f"format fs=exfat label={DATA_LABEL} quick", "assign letter=T", "exit"])
    windows = [
        {"powershell": f"Clear-Disk -Number {num} -RemoveData -RemoveOEM -Confirm:$false"},
        {"diskpart_script": diskpart,
         "note": "Run diskpart as admin with this script (letters S:/T: are examples, "
                 "picked free at apply time). GRUB EFI files are copied to S:\\EFI\\BOOT "
                 "(BOOTX64.EFI) from the KirraBoot boot-files bundle; BIOS boot needs "
                 "the Linux/NAS or boot-ISO route — Windows cannot install GRUB BIOS "
                 "boot code natively, stated plainly in UI."},
    ]
    return {"disk": path, "model": disk.get("model"), "serial": disk.get("serial"),
            "size_human": disk.get("size_human"),
            "partitions": [
                {"number": 1, "label": BOOT_LABEL, "filesystem": "FAT32",
                 "size_bytes": esp, "role": "ESP + GRUB2 UEFI/BIOS boot files"},
                {"number": 2, "label": DATA_LABEL, "filesystem": "exFAT",
                 "size_bytes": data,
                 "role": "Visible drive: /ISO folder to drag & drop ISOs into, "
                         "README.txt, persistence files — shared by all ISOs"}],
            "iso_folder": f"/{ISO_DIR_NAME}",
            "drag_drop": "After creation, drag .iso files into the ISO folder "
                         "in Explorer/Finder — boot menu picks them up at boot.",
            "linux_commands": linux, "windows_plan": windows,
            "tools_needed_linux": ["parted", "mkfs.vfat (dosfstools)",
                                   "mkfs.exfat (exfatprogs)", "grub-install (grub2)"]}

def tool_status():
    tools = {t: bool(shutil.which(t)) for t in
             ("parted", "mkfs.vfat", "mkfs.exfat", "grub-install", "grub2-install")}
    missing = [t for t, ok in tools.items() if not ok and t != "grub2-install"]
    return {"tools": tools,
            "message": ("Boot USB tools ready." if not missing else
                        "Missing tools on this host: " + ", ".join(missing) +
                        " — install parted/dosfstools/exfatprogs/grub2, or create "
                        "the boot USB from KirraNAS/Rescue ISO where they are included.")}

# ---------------------------------------------------------------- ISO folder
def sha256_file(path, chunk=4 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data: break
            h.update(data)
    return h.hexdigest()

def human(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1000

def _data_root(root):
    """Accept the data-partition root, or the ISO folder itself."""
    r = pathlib.Path(root)
    if r.name.upper() == ISO_DIR_NAME and r.is_dir():
        return r.parent
    return r

def iso_base(root):
    """The ISO folder: /ISO (new), legacy /isos if that is all there is."""
    r = _data_root(root)
    if (r / ISO_DIR_NAME).exists() or not (r / LEGACY_ISO_DIR_NAME).exists():
        return r / ISO_DIR_NAME
    return r / LEGACY_ISO_DIR_NAME

def ensure_iso_folder(root):
    """Create the default visible layout on the data partition:
    /ISO folder + README.txt + persistence folder + marker.
    Idempotent — never deletes or overwrites user ISOs."""
    r = _data_root(root)
    (r / ISO_DIR_NAME).mkdir(parents=True, exist_ok=True)
    (r / PERSIST_DIR_NAME).mkdir(parents=True, exist_ok=True)
    for readme in (r / "README.txt", r / ISO_DIR_NAME / "README.txt"):
        if not readme.exists():
            readme.write_text(README_TEXT)
    marker = r / MARKER_NAME
    if not marker.exists():
        marker.write_text(
            "KirraBoot multiboot USB - created by KirraRescue\n"
            "Concept/founder: Rasel Mahmud. Developers: Ashi, Arizrah. MIT.\n"
            f"Drag .iso files into the {ISO_DIR_NAME} folder; the boot menu "
            "scans it at boot.\n"
            f"Created: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    return {"root": str(r), "iso_folder": str(r / ISO_DIR_NAME),
            "readme": str(r / "README.txt")}

def _persistence_for(root, iso_path):
    """Persistence sidecar next to the ISO or in /persistence:
    <name>.dat, <name>.img, <stem>.dat, <stem>-persistence.img …"""
    r = _data_root(root)
    stem, name = iso_path.stem, iso_path.name
    candidates = [iso_path.with_name(name + ".dat"),
                  iso_path.with_name(stem + ".dat"),
                  iso_path.with_name(stem + ".img"),
                  iso_path.with_name(stem + "-persistence.img"),
                  r / PERSIST_DIR_NAME / f"{stem}-persistence.img",
                  r / PERSIST_DIR_NAME / f"{stem}.dat",
                  r / PERSIST_DIR_NAME / f"{stem}.img"]
    for c in candidates:
        if c.exists():
            return {"path": str(c), "name": c.name, "size_bytes": c.stat().st_size}
    return None

def list_isos(root):
    """Every ISO in /ISO including subfolders (drag & drop layout).
    Names with spaces are fine. Legacy /isos folder is read too."""
    r = _data_root(root)
    out, seen = [], set()
    for base in (r / ISO_DIR_NAME, r / LEGACY_ISO_DIR_NAME):
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.suffix.lower() != ".iso" or p in seen:
                continue
            seen.add(p)
            rel = p.relative_to(r).as_posix()
            size = p.stat().st_size
            out.append({"name": p.name, "rel": rel, "path": str(p),
                        "size_bytes": size, "size_human": human(size),
                        "sha256": "", "kind": iso_kind(p.name),
                        "persistence": _persistence_for(r, p)})
    return sorted(out, key=lambda i: i["rel"].lower())

def free_space(root):
    try:
        u = shutil.disk_usage(_data_root(root))
        return {"total_bytes": u.total, "used_bytes": u.used, "free_bytes": u.free,
                "free_human": human(u.free), "total_human": human(u.total), "free": u.free, "total": u.total}
    except OSError:
        return {"total_bytes": 0, "used_bytes": 0, "free_bytes": 0,
                "free_human": "unknown", "total_human": "unknown"}

def iso_kind(name):
    n = name.lower()
    if "kirrarescue" in n: return "KirraRescue"
    if "kirranas" in n: return "KirraNAS"
    if n.startswith("kirra"): return "Kirra app ISO"
    if "windows" in n or "win11" in n or "win10" in n: return "Windows installer (user-supplied)"
    if "macos" in n or "osx" in n: return "macOS installer (user-supplied, Apple hardware only)"
    return "Linux / other ISO (user-supplied)"

def verify_iso(path, expected_sha256=""):
    digest = sha256_file(path)
    return {"path": str(path), "sha256": digest,
            "ok": (digest == expected_sha256.lower()) if expected_sha256 else None}

def add_iso(root, source, expected_sha256="", progress=None):
    """Copy an ISO into /ISO with progress + checksum while copying.
    (Drag & drop in Explorer/Finder works too — this is the app route.)"""
    src = pathlib.Path(source)
    if src.suffix.lower() != ".iso":
        raise ValueError("Only .iso files can be added to the boot USB library")
    if not src.exists():
        raise ValueError("ISO file not found — pick it from the local/NAS library or upload it")
    ensure_iso_folder(root)
    dest = _data_root(root) / ISO_DIR_NAME / src.name
    if dest.exists():
        raise ValueError("ISO already on this boot USB — delete it first or rename")
    total = src.stat().st_size
    free = free_space(root)["free_bytes"]
    if free and total > free:
        raise ValueError(f"Not enough free space on boot USB: ISO is {human(total)}, "
                         f"free is {human(free)} — delete an ISO first")
    h, done = hashlib.sha256(), 0
    try:
        with open(src, "rb") as fin, open(dest, "wb") as fout:
            while True:
                chunk = fin.read(4 << 20)
                if not chunk: break
                fout.write(chunk); h.update(chunk); done += len(chunk)
                if progress: progress(done, total)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    digest = h.hexdigest()
    if expected_sha256 and digest != expected_sha256.lower():
        dest.unlink(missing_ok=True)
        raise ValueError("Checksum mismatch after copy — ISO removed, copy it again")
    return {"name": dest.name, "rel": f"{ISO_DIR_NAME}/{dest.name}", "path": str(dest),
            "sha256": digest, "size_bytes": dest.stat().st_size,
            "size_human": human(dest.stat().st_size), "kind": iso_kind(dest.name)}

def save_uploaded_iso(root, filename, stream, length=0, progress=None):
    """Browser drag-drop upload: stream bytes into /ISO, checksum as we go."""
    name = pathlib.Path(filename or "").name
    if not name.lower().endswith(".iso"):
        raise ValueError("Only .iso files can be dropped on the boot USB")
    ensure_iso_folder(root)
    dest = _data_root(root) / ISO_DIR_NAME / name
    if dest.exists():
        raise ValueError("ISO already on this boot USB — delete it first or rename")
    free = free_space(root)["free_bytes"]
    if free and length and length > free:
        raise ValueError(f"Not enough free space on boot USB: ISO is {human(length)}, "
                         f"free is {human(free)} — delete an ISO first")
    h, done = hashlib.sha256(), 0
    try:
        with open(dest, "wb") as fout:
            while True:
                # never read past Content-Length: a socket stream would
                # otherwise block waiting for bytes that are not coming
                want = 1 << 20
                if length:
                    want = min(want, length - done)
                    if want <= 0: break
                chunk = stream.read(want)
                if not chunk: break
                fout.write(chunk); h.update(chunk); done += len(chunk)
                if progress: progress(done, length)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    if length and done != length:
        dest.unlink(missing_ok=True)
        raise ValueError("Upload incomplete — ISO removed, drop it again")
    return {"name": name, "rel": f"{ISO_DIR_NAME}/{name}", "path": str(dest),
            "sha256": h.hexdigest(), "size_bytes": done,
            "size_human": human(done), "kind": iso_kind(name)}

def _safe_iso_path(root, name):
    """Resolve an ISO by rel path or bare name inside the ISO folders;
    refuse anything escaping them."""
    r = _data_root(root)
    for cand in (r / name, r / ISO_DIR_NAME / name,
                 r / ISO_DIR_NAME / pathlib.Path(name).name,
                 r / LEGACY_ISO_DIR_NAME / pathlib.Path(name).name):
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved.exists() and resolved.suffix.lower() == ".iso" and \
                (r.resolve() in resolved.parents):
            return resolved
    # bare name in a subfolder
    for iso in list_isos(r):
        if iso["name"] == pathlib.Path(name).name:
            return pathlib.Path(iso["path"])
    return None

def delete_iso(root, name):
    target = _safe_iso_path(root, name)
    if not target:
        raise ValueError("ISO not found on this boot USB")
    rel = target.relative_to(_data_root(root).resolve()).as_posix() \
        if _data_root(root).resolve() in target.parents else target.name
    target.unlink()
    return {"deleted": target.name, "rel": rel}

def create_persistence(root, iso_name, size_mb=4096):
    """Persistence sidecar for a Linux live ISO: <stem>.dat next to the
    ISO (boot menu detects it) plus the /persistence copy. Sparse file;
    filesystem format is done by live-system tools — labelled honestly."""
    if size_mb < 256 or size_mb > 65536:
        raise ValueError("Persistence size must be 256 MB to 64 GB")
    ensure_iso_folder(root)
    r = _data_root(root)
    iso = _safe_iso_path(r, iso_name)
    stem = re.sub(r"[^A-Za-z0-9_.-]", "_", pathlib.Path(iso_name).stem)
    sidecar = (iso.parent / f"{stem}.dat") if iso else (r / ISO_DIR_NAME / f"{stem}.dat")
    dest = r / PERSIST_DIR_NAME / f"{stem}-persistence.img"
    for f in (sidecar, dest):
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "wb") as fh:
            fh.truncate(size_mb << 20)
    return {"path": str(dest), "sidecar": str(sidecar), "size_mb": size_mb,
            "note": "Persistence sidecar created next to the ISO; the boot menu "
                    "adds 'persistent' for casper/live-boot ISOs. Format the file "
                    "ext4 with label persistence/casper-rw from Linux/NAS if the "
                    "distro needs it pre-formatted."}

# ---------------------------------------------------------------- GRUB menu
def _grub_entry_body(kind_expr_note=""):
    """Shared GRUB entry body. $isofile is set by caller (static entry or
    auto-discovery loop argument)."""
    return [
        "  loopback loop $isofile",
        '  set persist_args=""',
        '  if [ -f "${isofile}.dat" ]; then set persist_args="persistent"; fi',
        '  if [ -f "/persistence/${isoname}-persistence.img" ]; then set persist_args="persistent"; fi',
        "  if [ -f (loop)/boot/grub/grub.cfg ]; then",
        "    set root=(loop); configfile /boot/grub/grub.cfg",
        "  elif [ -f (loop)/casper/vmlinuz ]; then",
        "    linux (loop)/casper/vmlinuz boot=casper iso-scan/filename=$isofile $persist_args quiet",
        "    initrd (loop)/casper/initrd",
        "  elif [ -f (loop)/live/vmlinuz ]; then",
        "    linux (loop)/live/vmlinuz boot=live findiso=$isofile $persist_args quiet",
        "    initrd (loop)/live/initrd.img",
        "  else",
        '    echo "No known live kernel in this ISO - Windows installer ISOs need wimboot (deferred), macOS needs Apple hardware. See README.txt on the KIRRA_ISOS drive."',
        "    sleep 8",
        "  fi",
    ]

def auto_discovery_cfg():
    """GRUB script that scans /ISO at boot — drag & drop an ISO in
    Explorer/Finder and it appears next boot, no app needed.
    GRUB glob + menuentry-with-argument is standard GRUB2 scripting;
    the saved static list below is the fallback if a GRUB build or
    filesystem cannot glob."""
    lines = [
        "# --- Auto-discovery: scan the ISO folder at boot (drag & drop) ---",
        "insmod regexp",
        f"for isofile in /{ISO_DIR_NAME}/*.iso /{ISO_DIR_NAME}/*.ISO "
        f"/{ISO_DIR_NAME}/*/*.iso /{ISO_DIR_NAME}/*/*.ISO "
        f"/{ISO_DIR_NAME}/*/*/*.iso /{ISO_DIR_NAME}/*/*/*.ISO "
        f"/{LEGACY_ISO_DIR_NAME}/*.iso; do",
        '  if [ -f "$isofile" ]; then',
        "    regexp -s isoname '^.*/([^/]+)\\.[iI][sS][oO]$' \"$isofile\"",
        '    menuentry "Boot ISO: $isofile" "$isofile" "$isoname" {',
        '      set isofile="$2"',
        '      set isoname="$3"',
    ]
    lines += ["  " + l for l in _grub_entry_body()]
    lines += ["    }", "  fi", "done", ""]
    return lines

def grub_cfg(isos, branding="KirraBoot", auto=True):
    """GRUB2 loopback menu: auto-discovery scan of /ISO at boot, plus a
    saved static fallback list generated by KirraRescue. Windows/macOS
    entries are honest about wimboot / Apple-hardware limits."""
    lines = [
        "# KirraBoot multiboot menu - generated by KirraRescue",
        "# Concept/founder: Rasel Mahmud. Developers: Ashi, Arizrah. MIT.",
        f"# Drag .iso files into the /{ISO_DIR_NAME} folder on the {DATA_LABEL} "
        "drive - this menu scans it at boot.",
        "set timeout=15", "set default=0",
        "insmod part_gpt", "insmod part_msdos", "insmod fat", "insmod exfat",
        "insmod loopback", "insmod iso9660", "insmod chain",
        f'set menu_title="{branding} - choose an ISO to boot"',
        "",
    ]
    if auto:
        lines += auto_discovery_cfg()
    lines.append('submenu "Saved ISO list (fallback, updated by KirraRescue)" {')
    if not isos:
        lines.append('  menuentry "No ISOs yet - drag .iso files into the ISO folder" { sleep 5 }')
    for iso in isos:
        if isinstance(iso, dict):
            name, rel = iso["name"], iso.get("rel") or f"{ISO_DIR_NAME}/{iso['name']}"
            persist = iso.get("persistence")
        else:
            name, rel, persist = str(iso), f"{ISO_DIR_NAME}/{iso}", None
        kind = iso_kind(name)
        safe_name = name.replace('"', "")
        safe_rel = rel.replace('"', "")
        stem = re.sub(r"[^A-Za-z0-9_.-]", "_", pathlib.Path(name).stem)
        lines.append(f'  menuentry "{safe_name} ({kind})" {{')
        lines.append(f'    set isofile="/{safe_rel}"')
        lines.append(f'    set isoname="{stem}"')
        if kind.startswith("Windows"):
            lines.append("    # Windows installer ISO: needs wimboot to boot install.wim.")
            lines.append("    # KirraBoot lists it honestly; boot via wimboot plugin")
            lines.append("    # (deferred) or extract ISO to a FAT32 partition.")
            lines.append('    echo "Windows ISO boot needs wimboot - see README.txt / KirraRescue Help"')
            lines.append("    sleep 8")
        elif kind.startswith("macOS"):
            lines.append('    echo "macOS installer: Apple hardware only, use Apple recovery/installer"')
            lines.append("    sleep 8")
        else:
            if persist:
                lines.append(f'    # persistence sidecar: {persist["name"]}')
            lines += ["  " + l for l in _grub_entry_body()]
        lines.append("  }")
    lines.append("}")
    lines += ["", 'menuentry "Boot from internal disk" {',
              "  insmod chain; chainloader +1", "}",
              'menuentry "Reboot" { reboot }',
              'menuentry "Power off" { halt }', ""]
    return "\n".join(lines)

def update_boot_files(boot_root, data_root, icon_source=None):
    """Rewrite GRUB menu (+ icon) from the ISO folder scan. Ensures the
    /ISO folder + README exist. Never touches ISOs — update/repair
    preserves the library."""
    ensure_iso_folder(data_root)
    boot = pathlib.Path(boot_root)
    grub_dir = boot / "boot" / "grub"
    grub_dir.mkdir(parents=True, exist_ok=True)
    isos = list_isos(data_root)
    cfg = grub_cfg(isos)
    (grub_dir / "grub.cfg").write_text(cfg)
    (boot / MARKER_NAME).write_text(
        "KirraBoot multiboot USB - created by KirraRescue\n"
        "Concept/founder: Rasel Mahmud. Developers: Ashi, Arizrah. MIT.\n"
        f"Drag .iso files into the {ISO_DIR_NAME} folder on the {DATA_LABEL} drive.\n"
        f"ISOs found at last update: {len(isos)}\n"
        f"Updated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    if icon_source and pathlib.Path(icon_source).exists():
        shutil.copyfile(icon_source, boot / "kirraboot-icon.png")
    return {"isos": [i["name"] for i in isos],
            "iso_rels": [i["rel"] for i in isos],
            "grub_cfg": str(grub_dir / "grub.cfg"),
            "preserved_isos": len(isos),
            "auto_discovery": True,
            "free": free_space(data_root)}

# ---------------------------------------------------------------- detection
def is_kirraboot_root(root):
    r = pathlib.Path(root)
    return bool(r.is_dir() and ((r / MARKER_NAME).exists() or
                ((r / ISO_DIR_NAME).is_dir() and (r / "README.txt").exists())))

def detect_kirraboot(disks):
    """Find plugged-in KirraBoot USBs from detected disks: data partition
    labelled KIRRA_ISOS (or marker/README+ISO folder) with a mountpoint.
    Boot partition mount is used too when present."""
    found = []
    for d in disks or []:
        data_mount = boot_mount = None
        for p in d.get("partitions", []):
            mounts = p.get("mountpoints") or []
            if not mounts:
                continue
            if (p.get("label") or "") == DATA_LABEL or is_kirraboot_root(mounts[0]):
                data_mount = mounts[0]
            if (p.get("label") or "") == BOOT_LABEL:
                boot_mount = mounts[0]
        if data_mount:
            found.append({"disk": d.get("path"), "model": d.get("model"),
                          "serial": d.get("serial"), "data_root": data_mount,
                          "boot_root": boot_mount or data_mount,
                          "boot_mounted": bool(boot_mount)})
    return found

def sync_kirraboot(boot_root, data_root, icon_source=None):
    """App-side fallback layer: scan ISO folder, regenerate saved menu,
    preserve ISOs. Returns a toast-ready summary."""
    r = update_boot_files(boot_root, data_root, icon_source)
    r["message"] = (f"KirraBoot USB detected: {r['preserved_isos']} ISO(s) in "
                    f"/{ISO_DIR_NAME}, {r['free']['free_human']} free — boot menu "
                    "updated, ISOs preserved. Drag more .iso files into the "
                    "ISO folder any time.")
    return r

# ---------------------------------------------------------------- create apply
def _run_norm(runner, argv):
    if runner is None:
        p = subprocess.run(argv, capture_output=True, text=True)
        return p.returncode, p.stdout or "", p.stderr or ""
    out = runner(argv)
    if isinstance(out, tuple):
        return (out + ("", ""))[:3] if len(out) < 3 else out[:3]
    return (getattr(out, "returncode", 0), getattr(out, "stdout", "") or "",
            getattr(out, "stderr", "") or "")

def verify_created(boot_root, data_root):
    """Verify after create — success is never claimed without this."""
    boot, data = pathlib.Path(boot_root), pathlib.Path(data_root)
    checks = {
        "iso_folder": (data / ISO_DIR_NAME).is_dir(),
        "readme": (data / "README.txt").exists() and
                  "drag" in (data / "README.txt").read_text(errors="ignore").lower(),
        "marker": (data / MARKER_NAME).exists(),
        "grub_cfg": (boot / "boot" / "grub" / "grub.cfg").exists(),
        "auto_discovery": False,
        "efi_boot_file": (boot / "EFI" / "BOOT" / "BOOTX64.EFI").exists(),
    }
    cfg = boot / "boot" / "grub" / "grub.cfg"
    if cfg.exists():
        text = cfg.read_text(errors="ignore")
        checks["auto_discovery"] = f"/{ISO_DIR_NAME}/" in text and "for isofile in" in text
    checks["ok"] = all(checks[k] for k in
                       ("iso_folder", "readme", "marker", "grub_cfg", "auto_discovery"))
    return checks

def apply_create_linux(disk, confirm="", serial_confirm="", runner=None,
                       progress=None, boot_mount=None, data_mount=None,
                       icon_source=None):
    """Real create job on Linux/NAS/Rescue ISO: partition, format,
    grub-install UEFI+BIOS, /ISO folder + README, menu, verify.
    runner is injectable for mocked command tests (no real USB wipe)."""
    err = validate_boot_target(disk, confirm, serial_confirm)
    if err:
        raise ValueError(err)
    real = runner is None
    if real:
        missing = [t for t, ok in tool_status()["tools"].items()
                   if not ok and t != "grub2-install"]
        if missing:
            raise ValueError(tool_status()["message"])
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            raise ValueError("Creating a boot USB needs root/admin — run KirraRescue "
                             "as root (NAS/Rescue ISO service already does)")
    path = disk["path"]
    p1, p2 = partition_path(path, 1), partition_path(path, 2)
    log = []
    def step(pct, label, argv=None):
        log.append(label + (": " + " ".join(argv) if argv else ""))
        if progress: progress(pct, label)
        if argv:
            rc, out, errtxt = _run_norm(runner, argv)
            if out.strip(): log.append(out.strip()[-500:])
            if rc != 0:
                raise RuntimeError(f"Failed at '{label}' (exit {rc}): "
                                   f"{(errtxt or out).strip()[-500:]}")
    tmp = None
    mounted = []
    try:
        step(5, "Partition table (GPT, whole USB erased)", ["parted", "-s", path, "mklabel", "gpt"])
        step(15, "Boot partition", ["parted", "-s", path, "mkpart", BOOT_LABEL,
                                     "fat32", "1MiB", f"{ESP_MB + 1}MiB"])
        step(20, "ESP flag", ["parted", "-s", path, "set", "1", "esp", "on"])
        step(30, "ISO data partition (rest of disk, shared by all ISOs)",
             ["parted", "-s", path, "mkpart", DATA_LABEL, "1", f"{ESP_MB + 1}MiB", "100%"])
        if real:
            _run_norm(runner, ["partprobe", path]); time.sleep(1)
        step(45, f"Format {BOOT_LABEL} FAT32", ["mkfs.vfat", "-F", "32", "-n", BOOT_LABEL, p1])
        step(60, f"Format {DATA_LABEL} exFAT", ["mkfs.exfat", "-n", DATA_LABEL, p2])
        if boot_mount is None or data_mount is None:
            tmp = tempfile.mkdtemp(prefix="kirraboot-")
            boot_mount = boot_mount or str(pathlib.Path(tmp) / "boot")
            data_mount = data_mount or str(pathlib.Path(tmp) / "data")
        pathlib.Path(boot_mount).mkdir(parents=True, exist_ok=True)
        pathlib.Path(data_mount).mkdir(parents=True, exist_ok=True)
        step(68, "Mount boot partition", ["mount", p1, str(boot_mount)]); mounted.append(str(boot_mount))
        step(72, "Mount ISO data partition", ["mount", p2, str(data_mount)]); mounted.append(str(data_mount))
        grub = "grub-install" if shutil.which("grub-install") or not real else "grub2-install"
        step(80, "Install GRUB UEFI (removable)",
             [grub, "--target=x86_64-efi", f"--efi-directory={boot_mount}",
              f"--boot-directory={boot_mount}/boot", "--removable"])
        step(86, "Install GRUB BIOS",
             [grub, "--target=i386-pc", f"--boot-directory={boot_mount}/boot", path])
        step(92, f"Create /{ISO_DIR_NAME} folder + README (drag & drop ISOs here)")
        ensure_iso_folder(data_mount)
        update_boot_files(boot_mount, data_mount, icon_source)
        step(96, "Verify partitions, ISO folder and boot files")
        checks = verify_created(boot_mount, data_mount)
        if real:
            rc, out, _ = _run_norm(runner, ["lsblk", "-no", "LABEL", p1, p2])
            labels = out.split()
            checks["partition_labels"] = BOOT_LABEL in labels and DATA_LABEL in labels
            checks["ok"] = checks["ok"] and checks["partition_labels"]
        if not checks["ok"]:
            raise RuntimeError("Create finished but verification failed: " +
                               json.dumps(checks) + " — boot USB NOT claimed ready")
        if progress: progress(100, "KirraBoot USB created and verified")
        return {"status": "created", "verified": checks, "log": log,
                "disk": path, "model": disk.get("model"), "serial": disk.get("serial"),
                "iso_folder": f"/{ISO_DIR_NAME} on {DATA_LABEL}",
                "message": "KirraBoot USB created and verified. Drag .iso files into "
                           f"the {ISO_DIR_NAME} folder on the {DATA_LABEL} drive — "
                           "the boot menu scans it at boot."}
    finally:
        for m in reversed(mounted):
            try: _run_norm(runner, ["umount", m])
            except Exception: pass
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

def apply_create_windows(disk, confirm="", serial_confirm="", runner=None,
                         progress=None, boot_root=None, data_root=None,
                         icon_source=None, grub_bundle=None):
    """Windows create path (admin): Clear-Disk + diskpart layout, /ISO
    folder + README, menu. GRUB EFI files copied from the KirraBoot
    boot-files bundle when provided; without BOOTX64.EFI the result is
    honestly 'partial', never claimed bootable. BIOS boot is Linux/NAS
    route. runner injectable for mocked tests."""
    err = validate_boot_target(disk, confirm, serial_confirm)
    if err:
        raise ValueError(err)
    num = disk.get("number")
    if num is None:
        raise ValueError("Windows disk number unknown — rescan disks first")
    boot_root = boot_root or "S:\\"
    data_root = data_root or "T:\\"
    log = []
    def step(pct, label, argv=None):
        log.append(label + (": " + " ".join(str(a) for a in argv) if argv else ""))
        if progress: progress(pct, label)
        if argv:
            rc, out, errtxt = _run_norm(runner, argv)
            if out.strip(): log.append(out.strip()[-500:])
            if rc != 0:
                raise RuntimeError(f"Failed at '{label}' (exit {rc}): "
                                   f"{(errtxt or out).strip()[-500:]}")
    step(10, "Clear disk (whole USB erased, admin)",
         ["powershell.exe", "-NoProfile", "-Command",
          f"Clear-Disk -Number {num} -RemoveData -RemoveOEM -Confirm:$false"])
    plan = layout_plan(disk)
    script = plan["windows_plan"][1]["diskpart_script"]
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(script); script_path = f.name
    try:
        step(40, "diskpart layout: ESP FAT32 + exFAT ISO partition",
             ["diskpart.exe", "/s", script_path])
    finally:
        pathlib.Path(script_path).unlink(missing_ok=True)
    step(70, f"Create /{ISO_DIR_NAME} folder + README (drag & drop ISOs here)")
    ensure_iso_folder(data_root)
    if grub_bundle and pathlib.Path(grub_bundle).exists():
        dest = pathlib.Path(boot_root) / "EFI" / "BOOT"
        dest.mkdir(parents=True, exist_ok=True)
        for src in pathlib.Path(grub_bundle).rglob("*"):
            if src.is_file():
                target = pathlib.Path(boot_root) / src.relative_to(grub_bundle)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        log.append(f"GRUB boot files copied from bundle {grub_bundle}")
    update_boot_files(boot_root, data_root, icon_source)
    step(95, "Verify ISO folder, README and boot files")
    checks = verify_created(boot_root, data_root)
    if not checks["ok"]:
        raise RuntimeError("Create finished but verification failed: " +
                           json.dumps(checks) + " — boot USB NOT claimed ready")
    bootable = checks["efi_boot_file"]
    if progress: progress(100, "KirraBoot USB created" + ("" if bootable else " (partial)"))
    return {"status": "created" if bootable else "partial",
            "verified": checks, "log": log, "disk_number": num,
            "model": disk.get("model"), "serial": disk.get("serial"),
            "iso_folder": f"/{ISO_DIR_NAME} on {DATA_LABEL}",
            "message": ("KirraBoot USB created and verified. Drag .iso files into "
                        f"the {ISO_DIR_NAME} folder on the {DATA_LABEL} drive."
                        if bootable else
                        "Partitions + ISO folder created and verified, but GRUB EFI "
                        "boot file (BOOTX64.EFI) is not installed yet — finish from "
                        "KirraNAS/Linux (Update/repair boot) before booting. "
                        "BIOS boot is Linux/NAS route. Not claimed bootable yet.")}

def secure_boot_status():
    return {"status": "honest",
            "message": ("Secure Boot: KirraBoot GRUB is not Microsoft-signed. On PCs with "
                        "Secure Boot on, either disable Secure Boot in BIOS/UEFI, or enrol "
                        "the KirraBoot key/MOK if a signed shim is provided in a future "
                        "release. KirraRescue does not claim Secure Boot works until a "
                        "signed shim is shipped and hardware-tested.")}

def capabilities():
    return {"feature": "KirraBoot drag-and-drop multiboot USB creator",
            "layout": f"ESP/FAT32 {ESP_MB}MB boot + exFAT {DATA_LABEL} with /{ISO_DIR_NAME} "
                      "folder created by default — drag & drop ISOs in Explorer/Finder, "
                      "GRUB menu scans /ISO at boot (subfolders + spaces OK), "
                      "app regenerates saved menu on plug-in as fallback",
            "secure_boot": secure_boot_status(), "tools": tool_status()}
