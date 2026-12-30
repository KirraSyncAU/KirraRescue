#!/usr/bin/env python3
"""KirraRescue Windows native engine.

Tray icon + browser UI + local Windows service (admin elevation for raw
disk access). Disk detection via PowerShell Storage cmdlets with WMI
fallback, SMART/NVMe reliability counters, VSS live image/clone,
partition studio plans, surface scan / benchmark / TRIM / secure wipe.
Everything here is pure/testable on Linux with mocked PowerShell JSON;
real execution happens on Windows. NAS/boot-ISO-only items are named
plainly so the UI never fakes them.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import hashlib, json, os, pathlib, re, subprocess, time

NAS_ONLY = [
    {"feature": "ZFS/Btrfs pool import & manager",
     "where": "Connect to KirraNAS Rescue or boot the Rescue ISO — Windows cannot do this properly."},
    {"feature": "ext/XFS deep filesystem tools",
     "where": "Connect to KirraNAS Rescue or boot the Rescue ISO."},
    {"feature": "GRUB / Linux boot repair",
     "where": "Boot the Rescue ISO (Windows BCD/EFI repair is native here)."},
    {"feature": "md RAID / LVM management",
     "where": "Connect to KirraNAS Rescue or boot the Rescue ISO."},
]

def is_windows():
    return os.name == "nt"

def is_admin():
    if not is_windows():
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False

def human_size(n):
    try: n = float(n)
    except Exception: return str(n or "")
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1000 or unit == "PB":
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1000

def physical_drive_path(number):
    return "\\\\.\\PhysicalDrive" + str(int(number))

BUS_LABELS = {"SATA": "SATA", "NVMe": "NVMe", "USB": "USB", "SAS": "SAS",
              "SCSI": "SCSI", "ATA": "SATA", "SD": "SD/MMC", "MMC": "SD/MMC",
              "RAID": "RAID", "iSCSI": "iSCSI", "Fibre Channel": "Fibre Channel",
              "File Backed Virtual": "Virtual", "Virtual": "Virtual"}

# PowerShell: one JSON document with disks, physical disks, partitions,
# volumes and BitLocker state. Storage cmdlets first, WMI fallback in
# the caller when this returns nothing.
DISK_SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'
$disks = @(Get-Disk | Select-Object Number,FriendlyName,SerialNumber,Size,BusType,
  PartitionStyle,IsSystem,IsBoot,IsOffline,IsReadOnly,HealthStatus,OperationalStatus)
$phys = @(Get-PhysicalDisk | Select-Object DeviceId,FriendlyName,SerialNumber,Size,
  BusType,MediaType,HealthStatus,OperationalStatus,SpindleSpeed)
$parts = @(Get-Partition | Select-Object DiskNumber,PartitionNumber,DriveLetter,
  Size,Type,IsSystem,IsBoot,IsActive,AccessPaths)
$vols = @(Get-Volume | Select-Object DriveLetter,FileSystem,FileSystemLabel,Size,
  SizeRemaining,HealthStatus,DriveType,Path)
$bl = @(Get-BitLockerVolume | Select-Object MountPoint,VolumeStatus,ProtectionStatus,EncryptionPercentage)
[pscustomobject]@{disks=$disks;physical=$phys;partitions=$parts;volumes=$vols;bitlocker=$bl} |
  ConvertTo-Json -Depth 5 -Compress
"""

WMI_DISK_SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'
$d = @(Get-CimInstance Win32_DiskDrive | Select-Object Index,Model,SerialNumber,Size,
  InterfaceType,MediaType,Status)
$p = @(Get-CimInstance Win32_DiskPartition | Select-Object DiskIndex,Index,Size,Type,BootPartition)
[pscustomobject]@{disks=$d;partitions=$p} | ConvertTo-Json -Depth 5 -Compress
"""

SMART_SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'
$out = @()
foreach ($pd in Get-PhysicalDisk) {
  $rc = $pd | Get-StorageReliabilityCounter
  $out += [pscustomobject]@{DeviceId=$pd.DeviceId;FriendlyName=$pd.FriendlyName;
    Temperature=$rc.Temperature;Wear=$rc.Wear;PowerOnHours=$rc.PowerOnHours;
    ReadErrorsTotal=$rc.ReadErrorsTotal;WriteErrorsTotal=$rc.WriteErrorsTotal;
    ReadErrorsUncorrected=$rc.ReadErrorsUncorrected;
    WriteErrorsUncorrected=$rc.WriteErrorsUncorrected}
}
$pred = @(Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_FailurePredictStatus |
  Select-Object InstanceName,PredictFailure,Reason)
[pscustomobject]@{counters=$out;predict=$pred} | ConvertTo-Json -Depth 5 -Compress
"""

def _as_list(v):
    if v is None: return []
    return v if isinstance(v, list) else [v]

def parse_windows_disks(payload):
    """Normalize PowerShell Storage JSON to the KirraRescue disk shape
    (same keys as the Linux lsblk parser, so UI/safety code is shared)."""
    if isinstance(payload, str):
        payload = json.loads(payload or "{}")
    phys = {str(p.get("DeviceId")): p for p in _as_list(payload.get("physical"))}
    vols = {}
    for v in _as_list(payload.get("volumes")):
        letter = (v.get("DriveLetter") or "").strip(":")
        if letter: vols[letter.upper()] = v
    bl = {(b.get("MountPoint") or "").strip(":\\").upper(): b
          for b in _as_list(payload.get("bitlocker"))}
    parts_by_disk = {}
    for p in _as_list(payload.get("partitions")):
        parts_by_disk.setdefault(p.get("DiskNumber"), []).append(p)
    disks = []
    for d in _as_list(payload.get("disks")):
        num = d.get("Number")
        if num is None: continue
        p = phys.get(str(num), {})
        bus = str(d.get("BusType") or p.get("BusType") or "")
        interface = BUS_LABELS.get(bus, bus)
        usb = interface == "USB"
        media_type = str(p.get("MediaType") or "")
        rotational = media_type.upper() == "HDD" or (p.get("SpindleSpeed") or 0) not in (0, None)
        media = "HDD" if rotational else ("USB flash/SSD" if usb else "SSD")
        parts, mounts = [], []
        for part in sorted(parts_by_disk.get(num, []),
                           key=lambda x: x.get("PartitionNumber") or 0):
            letter = (part.get("DriveLetter") or "").strip(":")
            vol = vols.get(letter.upper(), {}) if letter else {}
            mount = [letter.upper() + ":\\"] if letter else []
            mounts += mount
            size = part.get("Size") or 0
            parts.append({
                "name": f"Disk{num}Part{part.get('PartitionNumber')}",
                "path": mount[0] if mount else f"Disk{num}Partition{part.get('PartitionNumber')}",
                "type": "part", "size": size, "size_bytes": size,
                "size_human": human_size(size),
                "fstype": vol.get("FileSystem") or part.get("Type"),
                "label": vol.get("FileSystemLabel") or "",
                "mountpoints": mount, "drive_letter": letter.upper(),
                "disk_number": num, "partition_number": part.get("PartitionNumber"),
                "is_system": bool(part.get("IsSystem")), "is_boot": bool(part.get("IsBoot")),
                "bitlocker": (bl.get(letter.upper(), {}).get("ProtectionStatus")
                              if letter else None)})
        system = bool(d.get("IsSystem") or d.get("IsBoot"))
        mounted = bool(mounts)
        reasons = []
        if system: reasons.append("system disk (Windows boot/system)")
        if mounted and not system: reasons.append("mounted: " + ", ".join(mounts))
        if d.get("IsOffline"): reasons.append("offline in Windows Disk Management")
        size = d.get("Size") or p.get("Size") or 0
        badges = (["USB"] if usb else []) + (["Removable"] if usb else []) + \
                 (["System"] if system else [])
        disks.append({
            "name": f"Disk{num}", "path": physical_drive_path(num), "number": num,
            "size": size, "size_bytes": size, "size_human": human_size(size),
            "model": (d.get("FriendlyName") or p.get("FriendlyName") or "").strip(),
            "serial": (d.get("SerialNumber") or p.get("SerialNumber") or "").strip(),
            "vendor": "", "interface": interface, "tran": interface.lower(),
            "usb": usb, "removable": usb, "hotplug": usb,
            "rotational": rotational, "media": media,
            "fstype": None, "label": "", "mountpoints": mounts,
            "partitions": parts, "system": system, "mounted": mounted,
            "pool": False, "protected": bool(reasons),
            "protection": "; ".join(reasons), "badges": badges, "virtual": False,
            "partition_style": d.get("PartitionStyle") or "",
            "health": d.get("HealthStatus") or p.get("HealthStatus") or "",
            "offline": bool(d.get("IsOffline"))})
    return sorted(disks, key=lambda x: x["number"])

def parse_wmi_disks(payload):
    """Fallback when Storage cmdlets are unavailable (older Windows)."""
    if isinstance(payload, str):
        payload = json.loads(payload or "{}")
    disks = []
    for d in _as_list(payload.get("disks")):
        num = d.get("Index")
        if num is None: continue
        iface = str(d.get("InterfaceType") or "")
        usb = iface.upper() == "USB"
        size = d.get("Size") or 0
        parts = [{"name": f"Disk{num}Part{p.get('Index')}", "path": "",
                  "type": "part", "size": p.get("Size") or 0,
                  "size_bytes": p.get("Size") or 0,
                  "size_human": human_size(p.get("Size") or 0),
                  "fstype": p.get("Type"), "label": "", "mountpoints": [],
                  "drive_letter": "", "disk_number": num,
                  "partition_number": p.get("Index"),
                  "is_system": bool(p.get("BootPartition")), "is_boot": bool(p.get("BootPartition"))}
                 for p in _as_list(payload.get("partitions")) if p.get("DiskIndex") == num]
        system = any(p["is_boot"] for p in parts)
        disks.append({"name": f"Disk{num}", "path": physical_drive_path(num),
                      "number": num, "size": size, "size_bytes": size,
                      "size_human": human_size(size), "model": (d.get("Model") or "").strip(),
                      "serial": (d.get("SerialNumber") or "").strip(), "vendor": "",
                      "interface": "USB" if usb else iface, "tran": iface.lower(),
                      "usb": usb, "removable": usb, "hotplug": usb,
                      "rotational": "fixed" in str(d.get("MediaType") or "").lower(),
                      "media": "HDD", "fstype": None, "label": "", "mountpoints": [],
                      "partitions": parts, "system": system, "mounted": False,
                      "pool": False, "protected": system,
                      "protection": "system disk (Windows boot/system)" if system else "",
                      "badges": (["USB", "Removable"] if usb else []) + (["System"] if system else []),
                      "virtual": False, "partition_style": "", "health": d.get("Status") or "",
                      "offline": False})
    return disks

def _powershell(script, runner=None, timeout=60):
    runner = runner or (lambda argv: subprocess.run(argv, capture_output=True,
                                                    text=True, timeout=timeout))
    r = runner(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-Command", script])
    return r.returncode, r.stdout or "", r.stderr or ""

def list_disks_windows(runner=None):
    rc, out, _ = _powershell(DISK_SCRIPT, runner)
    if rc == 0 and out.strip():
        try:
            disks = parse_windows_disks(out)
            if disks: return disks
        except Exception:
            pass
    rc, out, _ = _powershell(WMI_DISK_SCRIPT, runner)
    if rc == 0 and out.strip():
        try: return parse_wmi_disks(out)
        except Exception: pass
    return []

def parse_windows_smart(payload, disk_number=None):
    if isinstance(payload, str):
        try: payload = json.loads(payload or "{}")
        except Exception: payload = {}
    counters = _as_list(payload.get("counters"))
    row = next((c for c in counters if str(c.get("DeviceId")) == str(disk_number)),
               counters[0] if counters and disk_number is None else None)
    predict = [p for p in _as_list(payload.get("predict")) if p.get("PredictFailure")]
    if row is None and not predict:
        return {"verdict": "Unknown",
                "reasons": ["SMART/reliability counters not available for this disk "
                            "(common with USB enclosures). Disk can still be browsed, "
                            "imaged, cloned and recovered; for health, connect it "
                            "directly by SATA/NVMe."]}
    reasons, verdict = [], "Good"
    if predict:
        verdict = "Bad"
        reasons.append("Windows SMART failure prediction is ON — back up now and replace this disk")
    if row:
        temp = row.get("Temperature")
        if temp and temp >= 60:
            verdict = "Caution" if verdict == "Good" else verdict
            reasons.append(f"Running hot: {temp}°C")
        wear = row.get("Wear")
        if wear is not None and wear >= 80:
            verdict = "Caution" if verdict == "Good" else verdict
            reasons.append(f"SSD wear {wear}% — plan replacement")
        uncorr = (row.get("ReadErrorsUncorrected") or 0) + (row.get("WriteErrorsUncorrected") or 0)
        if uncorr:
            verdict = "Caution" if verdict == "Good" else verdict
            reasons.append(f"Uncorrected read/write errors: {uncorr} — image this disk first")
    if not reasons:
        extra = []
        if row and row.get("Temperature"): extra.append(f"{row['Temperature']}°C")
        if row and row.get("Wear") is not None: extra.append(f"wear {row['Wear']}%")
        reasons.append("Windows reliability counters report healthy" +
                       (", " + ", ".join(extra) if extra else ""))
    return {"verdict": verdict, "reasons": reasons,
            "temperature": row.get("Temperature") if row else None,
            "power_on_hours": row.get("PowerOnHours") if row else None,
            "wear": row.get("Wear") if row else None}

def smart_windows(disk_number, runner=None):
    rc, out, err = _powershell(SMART_SCRIPT, runner)
    if out.strip():
        return parse_windows_smart(out, disk_number)
    return {"verdict": "Unknown",
            "reasons": ["SMART query failed: " + (err or "no output").strip()[:200]]}

# ---- VSS live image / clone -------------------------------------------------
def vss_plan(volumes):
    """Dry-run command plan: shadow-copy each volume, image from the
    shadow device, delete shadows after. EFI/MSR/Recovery have no drive
    letter, so the whole-disk raw copy covers them; VSS freezes the
    Windows volume(s) so the live image is application-consistent."""
    vols = [v.rstrip("\\") for v in volumes if v]
    steps = [{"step": "bitlocker-status",
              "argv": ["manage-bde", "-status"],
              "note": "If BitLocker protection is on for the source, suspend it "
                      "(manage-bde -protectors -disable C:) before clone, re-enable after."}]
    for v in vols:
        steps.append({"step": "vss-create", "volume": v,
                      "argv": ["vssadmin", "create", "shadow", f"/for={v}"],
                      "note": f"Freeze {v} with VSS (admin). Parse 'Shadow Copy ID' and "
                              "'Shadow Copy Volume' from output; image from that device."})
    steps.append({"step": "image-or-clone",
                  "note": "Raw-copy the disk (EFI/MSR/Recovery included) while VSS holds "
                          "the Windows volume consistent. Source disk is only read."})
    for v in vols:
        steps.append({"step": "vss-delete", "volume": v,
                      "argv": ["vssadmin", "delete", "shadows", f"/for={v}", "/quiet"],
                      "note": "Remove the shadow copy after imaging."})
    return steps

def parse_vss_output(out):
    sid = re.search(r"Shadow Copy ID:\s*(\{[^}]+\})", out or "")
    vol = re.search(r"Shadow Copy Volume:\s*(\S+)", out or "")
    return {"shadow_id": sid.group(1) if sid else "",
            "shadow_volume": vol.group(1) if vol else ""}

def expand_plan(dest_disk_number, partition_number):
    """250GB -> 1TB: grow the Windows partition to fill the new disk."""
    return [
        {"step": "online-disk",
         "powershell": f"Set-Disk -Number {int(dest_disk_number)} -IsOffline $false; "
                       f"Set-Disk -Number {int(dest_disk_number)} -IsReadOnly $false"},
        {"step": "expand-partition",
         "powershell": (f"$max = (Get-PartitionSupportedSize -DiskNumber {int(dest_disk_number)} "
                        f"-PartitionNumber {int(partition_number)}).SizeMax; "
                        f"Resize-Partition -DiskNumber {int(dest_disk_number)} "
                        f"-PartitionNumber {int(partition_number)} -Size $max"),
         "note": "If the Recovery partition sits after C:, move it to the end first "
                 "(partition studio) or expand leaves the extra space unallocated."},
        {"step": "boot-fix",
         "argv": ["bcdboot", "C:\\Windows", "/s", "S:", "/f", "UEFI"],
         "note": "Run from WinRE/Rescue boot if the new disk does not boot: assign the "
                 "EFI partition letter S: first (diskpart), then bcdboot as shown. "
                 "Check BIOS/UEFI boot order points at the new disk."},
        {"step": "bitlocker-reenable",
         "argv": ["manage-bde", "-protectors", "-enable", "C:"],
         "note": "Re-enable BitLocker protection if it was suspended for the clone."}]

def copy_raw(source, dest, progress=None, chunk=4 << 20, total=None):
    """Chunked raw copy file/device -> file/device with progress.
    Used for Windows PhysicalDrive image/clone and testable on files."""
    done = 0
    with open(source, "rb") as f, open(dest, "r+b" if os.path.exists(dest) and
                                       not os.path.isfile(dest) else "wb") as o:
        while total is None or done < total:
            want = chunk if total is None else min(chunk, total - done)
            data = f.read(want)
            if not data: break
            o.write(data); done += len(data)
            if progress: progress(done, total)
        o.flush(); os.fsync(o.fileno())
    return done

def surface_scan(source, progress=None, chunk=4 << 20, total=None):
    """Read-only surface scan; returns bytes read + bad areas."""
    done, bad = 0, []
    with open(source, "rb") as f:
        while total is None or done < total:
            want = chunk if total is None else min(chunk, total - done)
            try:
                data = f.read(want)
            except OSError as e:
                bad.append({"offset": done, "error": str(e)})
                try: f.seek(done + want)
                except OSError: break
                done += want; continue
            if not data: break
            done += len(data)
            if progress: progress(done, total)
    return {"bytes_read": done, "bad_areas": bad}

def benchmark(source, sample_bytes=64 << 20, chunk=1 << 20):
    """Sequential read benchmark on a file/device (read-only)."""
    start, done = time.time(), 0
    with open(source, "rb") as f:
        while done < sample_bytes:
            data = f.read(min(chunk, sample_bytes - done))
            if not data: break
            done += len(data)
    secs = max(time.time() - start, 1e-6)
    return {"bytes": done, "seconds": round(secs, 3),
            "mb_per_s": round(done / secs / 1e6, 1)}

def trim_plan(drive_letter):
    letter = str(drive_letter).strip(":\\").upper()
    if not re.fullmatch(r"[A-Z]", letter):
        return {"error": "Choose a drive letter for TRIM"}
    return {"step": "trim", "powershell":
            f"Optimize-Volume -DriveLetter {letter} -ReTrim -Verbose",
            "note": "SSD TRIM via Windows Optimize-Volume (admin)."}

# ---- partition studio (Windows-safe plans, preview before write) -----------
DESTRUCTIVE = {"delete", "format", "convert", "wipe", "initialize"}

def partition_plan(action, params, disks, confirm=""):
    """Return {steps:[...]} preview, or {error}. Destructive actions need
    typed ERASE and refuse the system disk. Move is honestly unsupported
    by Storage cmdlets — use Resize + unallocated space instead."""
    params = params or {}
    num = params.get("disk_number")
    disk = next((d for d in disks if d.get("number") == num), None)
    if action == "move":
        return {"error": "Moving a partition start is not supported by Windows Storage "
                         "cmdlets. Shrink/extend with Resize, or boot the Rescue ISO "
                         "for partition move."}
    if disk is None:
        return {"error": "Disk not detected — rescan and choose a detected disk"}
    if action in DESTRUCTIVE and confirm != "ERASE":
        return {"error": "Type ERASE to confirm — this changes the disk layout/data"}
    if action in ("delete", "format", "convert", "initialize", "wipe") and disk.get("system"):
        return {"error": "Refused: that is the Windows system disk"}
    part = params.get("partition_number")
    letter = str(params.get("drive_letter") or "").strip(":\\").upper()
    label = re.sub(r"[^A-Za-z0-9 _\-]", "", str(params.get("label") or ""))[:32]
    fs = str(params.get("filesystem") or "NTFS").upper()
    if fs not in ("NTFS", "FAT32", "EXFAT", "REFS"):
        return {"error": "Filesystem must be NTFS, FAT32, exFAT or ReFS"}
    if action == "create":
        size = int(params.get("size_bytes") or 0)
        size_arg = f"-Size {size}" if size else "-UseMaximumSize"
        letter_arg = f"-DriveLetter {letter}" if letter else "-AssignDriveLetter"
        return {"steps": [{"powershell":
                f"New-Partition -DiskNumber {num} {size_arg} {letter_arg} | "
                f"Format-Volume -FileSystem {fs} -NewFileSystemLabel '{label}' -Confirm:$false"}],
                "note": "Creates + formats in unallocated space. Preview only until applied."}
    if action == "delete":
        return {"steps": [{"powershell":
                f"Remove-Partition -DiskNumber {num} -PartitionNumber {part} -Confirm:$false"}],
                "note": "Partition and its data are deleted. Backup partition table first: "
                        "Get-Disk / Get-Partition export is saved in the journal."}
    if action == "format":
        if not letter: return {"error": "Choose the drive letter to format"}
        return {"steps": [{"powershell":
                f"Format-Volume -DriveLetter {letter} -FileSystem {fs} "
                f"-NewFileSystemLabel '{label}' -Confirm:$false"}],
                "note": "All data on that volume is erased."}
    if action == "label":
        if not letter: return {"error": "Choose the drive letter to label"}
        return {"steps": [{"powershell":
                f"Set-Volume -DriveLetter {letter} -NewFileSystemLabel '{label}'"}]}
    if action == "letter":
        if not letter: return {"error": "Choose the new drive letter"}
        return {"steps": [{"powershell":
                f"Set-Partition -DiskNumber {num} -PartitionNumber {part} "
                f"-NewDriveLetter {letter}"}]}
    if action == "resize":
        size = int(params.get("size_bytes") or 0)
        if not size: return {"error": "Choose the new size"}
        return {"steps": [{"powershell":
                f"Resize-Partition -DiskNumber {num} -PartitionNumber {part} -Size {size}"}],
                "note": "Shrink is limited by unmovable files; extend needs unallocated "
                        "space immediately after the partition."}
    if action in ("convert", "initialize"):
        style = str(params.get("style") or "GPT").upper()
        if style not in ("GPT", "MBR"): return {"error": "Style must be GPT or MBR"}
        return {"steps": [{"powershell":
                f"Initialize-Disk -Number {num} -PartitionStyle {style}" if action == "initialize"
                else f"Set-Disk -Number {num} -PartitionStyle {style}"}],
                "note": "Only works on an empty/uninitialized disk in Windows; converting "
                        "a disk with data needs the Rescue ISO. Boot mode must match "
                        "(UEFI=GPT, legacy=MBR). Partition-table backup first."}
    return {"error": f"Unknown partition action: {action}"}

def wipe_plan(disk, confirm=""):
    if confirm != "ERASE":
        return {"error": "Type ERASE to confirm secure wipe — all data on the disk is destroyed"}
    if disk.get("system"):
        return {"error": "Refused: that is the Windows system disk"}
    if disk.get("mounted"):
        return {"error": "Refused: disk has mounted volumes — remove drive letters / dismount first"}
    return {"steps": [
        {"powershell": f"Clear-Disk -Number {disk['number']} -RemoveData -RemoveOEM -Confirm:$false"},
        {"note": "Then overwrite pass (zero-fill raw device) + verify read-back sample. "
                 "SSD honest limit: wear-levelling means overwrite cannot reach every "
                 "cell — for SSDs use the maker's Secure Erase / crypto-erase; "
                 "certificate records the method used."}],
        "certificate": {"disk": disk.get("path"), "model": disk.get("model"),
                        "serial": disk.get("serial"), "size": disk.get("size_human"),
                        "method": "Clear-Disk + zero overwrite + verify sample",
                        "time": time.strftime("%Y-%m-%d %H:%M:%S")}}

def validate_recovery_dest(source, dest, disks):
    """Recovered files must not land on the source physical disk."""
    m = re.match(r"\\\\\.\\PhysicalDrive(\d+)$", str(source or ""))
    if not m or not dest: return ""
    src_num = int(m.group(1))
    letter = str(dest)[:1].upper()
    for d in disks:
        for p in d.get("partitions", []):
            if p.get("drive_letter") == letter and d.get("number") == src_num:
                return ("Refused: destination is on the source disk — recovered "
                        "files must go to a different disk")
    return ""

def capabilities():
    return {"windows": is_windows(), "admin": is_admin(),
            "native": ["Disk detection internal/USB/SD + hotplug rescan",
                       "SMART/NVMe health verdict", "Browse/extract NTFS/FAT/exFAT/ReFS",
                       "Data recovery carving (raw PhysicalDrive, admin)",
                       "Live image/clone with VSS + expand + BCD/EFI boot fix",
                       "Partition studio (create/delete/format/label/letter/resize)",
                       "Surface scan, benchmark, TRIM, secure wipe + certificate",
                       "BitLocker status/suspend guidance (your key only)"],
            "nas_or_boot_iso_only": NAS_ONLY}
