#!/usr/bin/env python3
"""KirraRescue v1 — storage rescue server app (port 8772).

Separate Kirra server app: installed from KirraNAS it auto-connects to
This KirraNAS (SSO via integration token, per-app ACL); standalone it has
its own login/token. Read-only by default; destructive jobs need typed
ERASE and refuse source = destination, system and mounted disks.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import argparse, hashlib, hmac, html, json, os, pathlib, secrets, shutil
import subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

VERSION = "0.6.11"
PORT = 8772

# Portable mode (Rasel 31 Dec 2026): portable = NO login, local-only.
# Installed/NAS keeps own login + KirraNAS SSO. Optional lock in Settings
# (config portable_lock / env KIRRARESCUE_PORTABLE_LOCK=1) restores login even
# portable. No-login only ever for loopback clients on a loopback bind.
APP_DIR = pathlib.Path(__file__).resolve().parent
# PyInstaller portable EXE: data beside the .exe, never in _MEIPASS temp.
import sys as _sys
_EXE_DIR = (pathlib.Path(_sys.executable).resolve().parent
            if getattr(_sys, "frozen", False) else APP_DIR)
if getattr(_sys, "frozen", False):
    PORTABLE_FLAG_FROZEN = True
PORTABLE = (os.environ.get("KIRRARESCUE_PORTABLE") == "1"
            or os.environ.get("KIRRA_PORTABLE") == "1"
            or "--portable" in __import__("sys").argv
            or (APP_DIR / "portable.flag").exists()
            or getattr(__import__("sys"), "frozen", False))
def portable_lock():
    return bool(PORTABLE and (os.environ.get("KIRRARESCUE_PORTABLE_LOCK") == "1"
                or os.environ.get("KIRRA_PORTABLE_LOCK") == "1"
                or load_cfg().get("portable_lock")))
def portable_no_login():
    return bool(PORTABLE and not portable_lock())
def _loopback(addr):
    return str(addr) in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
_DEFAULT_DATA = (pathlib.Path(os.environ.get("ProgramData", "C:\\ProgramData")) / "KirraRescue"
                 if os.name == "nt" else pathlib.Path("/srv/kirra-apps/kirrarescue"))
DATA = pathlib.Path(os.environ.get("KIRRARESCUE_DATA") or (str(_EXE_DIR / "data") if PORTABLE else str(_DEFAULT_DATA)))
try:
    DATA.mkdir(parents=True, exist_ok=True)
except OSError:
    DATA = pathlib.Path.home() / ".kirrarescue"; DATA.mkdir(parents=True, exist_ok=True)
CFG_PATH = DATA / "config.json"
JOURNAL = DATA / "journal.jsonl"
SESSIONS = {}
JOBS = {}
SCANS = {}
_LOCK = threading.Lock()

try:
    import account_recovery as _acct
except Exception:
    _acct = None
try:
    import recovery as _recovery
except Exception:
    _recovery = None
try:
    import image_restore as _img
except Exception:
    _img = None
try:
    import preinstall as _pre
except Exception:
    _pre = None
try:
    import windows_engine as _win
except Exception:
    _win = None
try:
    import boot_usb as _boot
except Exception:
    _boot = None
try:
    import browse_sources as _bsrc
except Exception:
    _bsrc = None
try:
    import storage_module as _store
except Exception:
    _store = None
try:
    import windows_iso as _wiso
except Exception:
    _wiso = None
try:
    import oem_builder as _oem
except Exception:
    _oem = None
try:
    import portable_package as _portable
except Exception:
    _portable = None
try:
    import preinstall_images as _pimg
except Exception:
    _pimg = None
try:
    import preinstall_drivers as _pdrv
except Exception:
    _pdrv = None
try:
    import preinstall_kirraapps as _kapp
except Exception:
    _kapp = None
try:
    import preinstall_essential8 as _e8
except Exception:
    _e8 = None
try:
    import preinstall_kirrasecure as _ks
except Exception:
    _ks = None
try:
    import postinstall as _post
except Exception:
    _post = None
PLAN_QUEUE = _store.PlanQueue() if _store else None
IS_WINDOWS = os.name == "nt"

def load_cfg():
    try: return json.loads(CFG_PATH.read_text())
    except Exception: return {"users": {}, "acl": {"allow": [], "deny": []}, "token_hash": "", "nas_url": os.environ.get("KIRRANAS_URL", "")}
def save_cfg(c):
    CFG_PATH.write_text(json.dumps(c, indent=2))
    try: os.chmod(CFG_PATH, 0o600)
    except OSError: pass
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 120000).hex()
def check_pw(pw, rec):
    try: return hmac.compare_digest(hash_pw(pw, rec.split("$")[0]), rec)
    except Exception: return False
def journal(action, detail="", actor="system", result="ok"):
    e = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "action": action, "detail": detail, "actor": actor, "result": result}
    with _LOCK:
        with open(JOURNAL, "a") as f: f.write(json.dumps(e) + "\n")
    return e
def read_journal(limit=200):
    try: lines = JOURNAL.read_text().splitlines()[-limit:]
    except Exception: return []
    out = []
    for l in reversed(lines):
        try: out.append(json.loads(l))
        except Exception: pass
    return out
def run(argv, timeout=8):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except Exception as e: return 1, "", str(e)

POOL_FSTYPES = {"zfs_member", "btrfs", "linux_raid_member", "LVM2_member", "crypto_LUKS"}
TRAN_LABELS = {"sata": "SATA", "ata": "SATA", "nvme": "NVMe", "usb": "USB", "sas": "SAS",
               "virtio": "Virtio", "mmc": "SD/MMC", "scsi": "SCSI", "iscsi": "iSCSI", "fc": "Fibre Channel"}

def human_size(n):
    try: n = float(n)
    except Exception: return str(n or "")
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1000 or unit == "PB":
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1000

def _flat_parts(children, out=None):
    out = [] if out is None else out
    for c in children or []:
        size = c.get("size")
        out.append({"name": c.get("name"), "path": c.get("path") or "/dev/" + str(c.get("name")),
                    "type": c.get("type") or "part", "size": size,
                    "size_bytes": size if isinstance(size, int) else 0,
                    "size_human": human_size(size) if isinstance(size, int) else str(size or ""),
                    "fstype": c.get("fstype"), "label": c.get("label"),
                    "mountpoints": [m for m in (c.get("mountpoints") or []) if m]})
        _flat_parts(c.get("children"), out)
    return out

def parse_lsblk(data, include_virtual=False):
    """All real disks: internal SATA/SAS/NVMe, USB HDD/SSD/flash/enclosure,
    SD/MMC and virtual disks. loop/ram/zram hidden unless expert toggle."""
    disks = []
    for d in data.get("blockdevices", []):
        name = d.get("name") or ""
        if d.get("type") not in ("disk", "loop"):
            continue
        virtual = d.get("type") == "loop" or name.startswith(("loop", "ram", "zram", "pmem"))
        if virtual and not include_virtual:
            continue
        parts = _flat_parts(d.get("children"))
        mounts = [m for m in (d.get("mountpoints") or []) if m]
        all_mounts = list(dict.fromkeys(mounts + [m for p in parts for m in p["mountpoints"]]))
        tran = (d.get("tran") or "").lower()
        if not tran and name.startswith("nvme"): tran = "nvme"
        if not tran and name.startswith("mmcblk"): tran = "mmc"
        removable = bool(d.get("rm")); hotplug = bool(d.get("hotplug"))
        usb = tran == "usb"
        system = "/" in all_mounts or "/boot" in all_mounts or "/boot/efi" in all_mounts
        pool = (d.get("fstype") in POOL_FSTYPES or any(p["fstype"] in POOL_FSTYPES for p in parts)
                or any(m.startswith(("/srv/pool", "/srv/kirra-pool", "/mnt/pool")) for m in all_mounts))
        mounted = bool(all_mounts)
        reasons = []
        if system: reasons.append("system disk")
        if pool: reasons.append("storage pool / RAID / LVM / encrypted member")
        if mounted and not system: reasons.append("mounted: " + ", ".join(all_mounts))
        size = d.get("size")
        model = " ".join(x for x in [(d.get("vendor") or "").strip(), (d.get("model") or "").strip()] if x)
        badges = (["USB"] if usb else []) + (["Removable"] if removable else []) + \
                 (["System"] if system else []) + (["Pool"] if pool else [])
        disks.append({"name": name, "path": d.get("path") or "/dev/" + name,
                      "size": size, "size_bytes": size if isinstance(size, int) else 0,
                      "size_human": human_size(size) if isinstance(size, int) else str(size or ""),
                      "model": model, "serial": (d.get("serial") or "").strip(),
                      "vendor": (d.get("vendor") or "").strip(),
                      "interface": TRAN_LABELS.get(tran, tran.upper()), "tran": tran,
                      "usb": usb, "removable": removable, "hotplug": hotplug,
                      "rotational": bool(d.get("rota")),
                      "media": "HDD" if d.get("rota") else ("USB flash/SSD" if usb else "SSD"),
                      "fstype": d.get("fstype"), "label": d.get("label"),
                      "mountpoints": mounts, "partitions": parts,
                      "system": system, "mounted": mounted, "pool": pool,
                      "protected": bool(reasons), "protection": "; ".join(reasons),
                      "badges": badges, "virtual": virtual})
    return disks

_DISK_CACHE = {"t": 0.0, "expert": None, "disks": None}
_DISK_LOCK = threading.Lock()
def list_disks(include_virtual=False, force=False):
    """Cached (8s) so page load / 5s hotplug poll never queue lsblk scans.
    lsblk itself is capped at 6s; on timeout the last good list is served."""
    now = time.time()
    with _DISK_LOCK:
        if (not force and _DISK_CACHE["disks"] is not None
                and _DISK_CACHE["expert"] == include_virtual
                and now - _DISK_CACHE["t"] < 8):
            return _DISK_CACHE["disks"]
    if IS_WINDOWS and _win:
        disks = _win.list_disks_windows()
    else:
        cols = "NAME,PATH,SIZE,TYPE,MODEL,SERIAL,TRAN,ROTA,RM,HOTPLUG,VENDOR,MOUNTPOINTS,FSTYPE,LABEL"
        rc, out, _ = run(["lsblk", "-J", "-b", "-o", cols], timeout=6)
        disks = None
        if rc == 0:
            try: disks = parse_lsblk(json.loads(out), include_virtual)
            except Exception: disks = None
        if disks is None:  # lsblk slow/failed: serve stale, never hang page
            with _DISK_LOCK:
                return _DISK_CACHE["disks"] or []
    with _DISK_LOCK:
        _DISK_CACHE.update(t=time.time(), expert=include_virtual, disks=disks)
    return disks

def disk_key(d): return (d.get("path", ""), d.get("serial", ""))

def diff_disks(old, new):
    oldk = {disk_key(d): d for d in old}; newk = {disk_key(d): d for d in new}
    return {"added": [newk[k] for k in newk if k not in oldk],
            "removed": [oldk[k] for k in oldk if k not in newk]}

_KNOWN_DISKS = None
def check_hotplug(disks=None):
    """Journal + return hotplug events. First call sets the baseline silently,
    so a USB disk plugged in later appears and is logged without restart."""
    global _KNOWN_DISKS
    disks = list_disks() if disks is None else disks
    if _KNOWN_DISKS is None:
        _KNOWN_DISKS = disks; return {"added": [], "removed": [], "disks": disks}
    diff = diff_disks(_KNOWN_DISKS, disks); _KNOWN_DISKS = disks
    for d in diff["added"]:
        kind = "USB disk detected" if d.get("usb") else "Disk detected"
        journal(kind, f"{d.get('model') or d['path']} {d.get('serial','')} {d.get('size_human','')} ({d['path']})".strip())
    for d in diff["removed"]:
        journal("Disk removed", f"{d.get('model') or d['path']} {d.get('serial','')} ({d['path']})".strip())
    # KirraBoot fallback layer: a plugged-in KirraBoot USB gets its ISO
    # folder scanned and saved boot menu regenerated (ISOs preserved).
    # The boot menu also scans /ISO itself at boot, so drag & drop in
    # Explorer/Finder works even without this app running.
    kirraboot = []
    if _boot and diff["added"]:
        try:
            for found in _boot.detect_kirraboot(diff["added"]):
                icon = pathlib.Path(__file__).parent / "assets/boot-icon.png"
                r = _boot.sync_kirraboot(found["boot_root"], found["data_root"],
                                         str(icon) if icon.exists() else None)
                journal("KirraBoot USB detected", r["message"])
                kirraboot.append({**found, **r})
        except Exception as e:
            journal("KirraBoot sync error", str(e), result="error")
    return {**diff, "disks": disks, "kirraboot": kirraboot}

def _smart_parse(out):
    try: d = json.loads(out)
    except Exception: return None
    if not (d.get("smart_status") or d.get("ata_smart_attributes") or d.get("nvme_smart_health_information_log")):
        return None
    reasons, verdict = [], "Good"
    if (d.get("smart_status") or {}).get("passed") is False:
        verdict = "Bad"; reasons.append("SMART overall health FAILED — back up now and replace this disk")
    temp = (d.get("temperature") or {}).get("current")
    if temp and temp >= 60:
        verdict = "Caution" if verdict == "Good" else verdict; reasons.append(f"Running hot: {temp}°C")
    for a in (d.get("ata_smart_attributes") or {}).get("table", []):
        if a.get("name") in ("Reallocated_Sector_Ct", "Current_Pending_Sector", "Offline_Uncorrectable") and (a.get("raw") or {}).get("value", 0) > 0:
            verdict = "Caution" if verdict == "Good" else verdict
            reasons.append(f"{a['name']} = {a['raw']['value']} — bad areas found, image this disk first")
    nvme = d.get("nvme_smart_health_information_log") or {}
    if nvme.get("media_errors", 0) > 0:
        verdict = "Caution" if verdict == "Good" else verdict; reasons.append(f"NVMe media errors: {nvme['media_errors']}")
    if not reasons: reasons.append("SMART reports healthy" + (f", {temp}°C" if temp else ""))
    return {"verdict": verdict, "reasons": reasons, "temperature": temp,
            "power_on_hours": (d.get("power_on_time") or {}).get("hours")}

def smart_verdict(name, disks=None, _run=None):
    _run = _run or run
    if not name or "/" in name: return {"verdict": "Unknown", "reasons": ["No disk selected"]}
    disks = list_disks() if disks is None else disks
    disk = next((d for d in disks if d.get("name") == name), {})
    if IS_WINDOWS and _win:
        return _win.smart_windows(disk.get("number"))
    rc, out, err = _run(["smartctl", "-j", "-a", "/dev/" + name], timeout=15)
    result = _smart_parse(out) if out else None
    if result: return result
    if disk.get("usb"):
        # Many USB enclosures need SAT pass-through to reach the drive's SMART.
        rc, out, err = _run(["smartctl", "-j", "-a", "-d", "sat", "/dev/" + name], timeout=15)
        result = _smart_parse(out) if out else None
        if result:
            result["reasons"].append("Read via USB bridge (SAT pass-through)")
            return result
        return {"verdict": "Unknown", "reasons": ["SMART not available via this USB bridge — "
                "the enclosure does not pass SMART through. Disk can still be browsed, imaged and cloned; "
                "for health, connect it directly by SATA/NVMe or try another enclosure."]}
    return {"verdict": "Unknown", "reasons": ["smartctl not available or disk does not report SMART: " + (err or "").strip()[:200]]}

def validate_clone(source, dest, confirm, disks=None):
    disks = disks if disks is not None else list_disks()
    by = {d["path"]: d for d in disks}
    if confirm != "ERASE": return "Type ERASE to confirm — destination will be overwritten"
    if not source or not dest: return "Choose source and destination"
    if source == dest: return "Refused: source and destination are the same disk"
    s, d = by.get(source), by.get(dest)
    if not s: return "Refused: source disk not detected — rescan and choose a detected disk"
    if not d: return "Refused: destination disk not detected — rescan and choose a detected disk"
    if d.get("system"): return "Refused: destination is the system disk"
    if d.get("pool"): return "Refused: destination is a storage pool / RAID / LVM member"
    if d.get("mounted"): return "Refused: destination has mounted partitions — unmount first"
    if s.get("size_bytes") and d.get("size_bytes") and d["size_bytes"] < s["size_bytes"]:
        return "Refused: destination is smaller than source (smaller-disk clone is deferred until shrink is proven)"
    return ""  # USB destination is allowed when unmounted + ERASE confirmed

def start_job(kind, source, dest, actor):
    jid = secrets.token_hex(4)
    job = {"id": jid, "kind": kind, "source": source, "dest": dest, "status": "running",
           "progress": 0, "log": [], "started": time.strftime("%H:%M:%S")}
    JOBS[jid] = job
    def work():
        if IS_WINDOWS and _win and kind in ("image", "clone", "surface", "benchmark", "wipe"):
            journal(kind + " started", f"{source} -> {dest}", actor, "running")
            try:
                src_disk = next((d for d in list_disks() if d["path"] == source), {})
                total = src_disk.get("size_bytes") or None
                def prog(done, tot):
                    job["progress"] = round(100 * done / tot, 1) if tot else 0
                    job["log"] = [f"{done} bytes"] if not job["log"] else job["log"][-1:] + [f"{done} bytes"]
                if kind == "surface":
                    r = _win.surface_scan(source, prog, total=total)
                    job["log"].append(f"Surface scan read {r['bytes_read']} bytes, bad areas: {len(r['bad_areas'])}")
                elif kind == "benchmark":
                    r = _win.benchmark(source)
                    job["log"].append(f"Benchmark: {r['mb_per_s']} MB/s sequential read ({r['bytes']} bytes)")
                elif kind == "wipe":
                    pathlib.Path(dest).parent.mkdir(parents=True, exist_ok=True) if dest else None
                    cert = _win.wipe_plan(src_disk, "ERASE").get("certificate", {})
                    with open(source, "r+b") as o:
                        done = 0
                        while total is None or done < total:
                            n = min(4 << 20, (total - done) if total else 4 << 20)
                            o.write(b"\x00" * n); done += n; prog(done, total)
                            if total is None: break
                    if dest:
                        pathlib.Path(dest).write_text(json.dumps(cert, indent=1))
                    job["log"].append("Secure wipe overwrite done. Certificate: " + json.dumps(cert))
                else:
                    if kind == "image":
                        pathlib.Path(dest).parent.mkdir(parents=True, exist_ok=True)
                        vols = [pp["mountpoints"][0] for pp in src_disk.get("partitions", []) if pp.get("mountpoints")]
                        job["log"].append("VSS plan: " + json.dumps(_win.vss_plan(vols)))
                    n = _win.copy_raw(source, dest, prog, total=total)
                    job["log"].append(f"Copied {n} bytes (source untouched)")
                    if kind == "clone":
                        dst_disk = next((d for d in list_disks() if d["path"] == dest), {})
                        job["log"].append("Expand/boot-fix plan: " + json.dumps(
                            _win.expand_plan(dst_disk.get("number", 0), 3)))
                job["status"] = "done"; job["progress"] = 100
                journal(kind + " done", f"{source} -> {dest}", actor, "done")
            except Exception as e:
                job["status"] = "error"; job["log"].append(str(e) +
                    (" (admin elevation required for raw disk access)" if IS_WINDOWS else ""))
                journal(kind + " error", str(e), actor, "error")
            return
        if kind == "image":
            pathlib.Path(dest).parent.mkdir(parents=True, exist_ok=True)
            cmd = ["ddrescue", "-f", source, dest, str(DATA / f"rescue-{jid}.map")] if shutil.which("ddrescue") \
                else ["dd", f"if={source}", f"of={dest}", "bs=4M", "status=progress", "conv=fsync"]
        elif kind == "surface":
            cmd = ["badblocks", "-sv", source] if shutil.which("badblocks") \
                else ["dd", f"if={source}", "of=/dev/null", "bs=4M", "status=progress"]
        else:
            cmd = ["dd", f"if={source}", f"of={dest}", "bs=4M", "status=progress", "conv=fsync"]
        job["log"].append("Running: " + " ".join(cmd))
        journal(kind + " started", f"{source} -> {dest}", actor, "running")
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            job["pid"] = p.pid
            for line in p.stdout:
                job["log"] = (job["log"] + [line.strip()])[-50:]
            p.wait()
            job["status"] = "done" if p.returncode == 0 else "error"
            job["progress"] = 100 if p.returncode == 0 else job["progress"]
            journal(kind + " " + job["status"], f"{source} -> {dest}", actor, job["status"])
        except Exception as e:
            job["status"] = "error"; job["log"].append(str(e))
            journal(kind + " error", str(e), actor, "error")
    threading.Thread(target=work, daemon=True).start()
    return job


def start_restore_job(plan, actor):
    jid = secrets.token_hex(4)
    job = {"id": jid, "kind": "restore", "source": plan["image"]["path"],
           "dest": plan["destination"]["path"], "status": "running",
           "progress": 0, "log": list(plan["steps"]), "started": time.strftime("%H:%M:%S")}
    JOBS[jid] = job
    def prog(done, total, speed, eta):
        job["progress"] = round(100 * done / total, 1) if total else 0
        job["log"] = (job["log"][:8] + [f"{done} / {total} bytes · {speed/1e6:.1f} MB/s · ETA {eta}s"])
    def work():
        journal("Image restore started", plan["steps"][0], actor, "running")
        try:
            r = _img.execute_restore(plan, progress=prog)
            job["log"] += r["log"]; job["status"] = "done"; job["progress"] = 100
            journal("Image restore done", f"{r['bytes_written']} bytes sha256 {r['sha256'][:16]}", actor, "done")
        except Exception as e:
            job["status"] = "error"; job["log"].append(str(e))
            journal("Image restore error", str(e), actor, "error")
    threading.Thread(target=work, daemon=True).start()
    return job

def start_boot_create(disk, confirm, serial, actor):
    """KirraBoot create as a tracked job with progress/log. Linux/NAS:
    partition/format/grub-install + verify. Windows: Clear-Disk/diskpart
    + ISO folder, honest partial if GRUB EFI file not installed."""
    jid = secrets.token_hex(4)
    job = {"id": jid, "kind": "kirraboot-create", "source": disk.get("path", ""),
           "dest": "KirraBoot USB", "status": "running", "progress": 0,
           "log": [], "started": time.strftime("%H:%M:%S")}
    JOBS[jid] = job
    def prog(pct, label):
        job["progress"] = pct; job["log"] = (job["log"] + [label])[-50:]
    def work():
        journal("KirraBoot create started",
                f"{disk.get('path')} {disk.get('model','')} {disk.get('serial','')}", actor, "running")
        try:
            icon = pathlib.Path(__file__).parent / "assets/boot-icon.png"
            icon = str(icon) if icon.exists() else None
            if IS_WINDOWS:
                r = _boot.apply_create_windows(disk, confirm, serial, progress=prog,
                                               icon_source=icon)
            else:
                r = _boot.apply_create_linux(disk, confirm, serial, progress=prog,
                                             icon_source=icon)
            job["log"] += r.get("log", [])
            job["status"] = "done" if r["status"] == "created" else "partial"
            job["progress"] = 100
            journal("KirraBoot create " + r["status"], r["message"], actor, job["status"])
        except Exception as e:
            job["status"] = "error"; job["log"].append(str(e))
            journal("KirraBoot create error", str(e), actor, "error")
    threading.Thread(target=work, daemon=True).start()
    return job

def start_remote_transfer(plan, actor):
    job = {"id": secrets.token_hex(4), "kind": "remote-" + plan["direction"],
           "source": plan["remote"] + ":" + plan["path"], "dest": plan["dest"],
           "status": "running", "progress": 1, "log": ["rclone transfer started"]}
    JOBS[job["id"]] = job
    def prog(pct, msg):
        job["progress"] = pct; job["log"].append(msg)
    def work():
        try:
            r = _bsrc.transfer(DATA, plan["remote"], plan["path"], plan["dest"],
                               plan["direction"], progress=prog)
            if r.get("error"):
                job["status"] = "error"; job["log"].append(r["error"])
                journal("Remote transfer error", r["error"], actor, "error")
            else:
                job["status"] = "done"; job["progress"] = 100
                job["log"].append("Done: " + r["dest"])
                journal("Remote transfer done", r["dest"], actor)
        except Exception as e:
            job["status"] = "error"; job["log"].append(str(e))
            journal("Remote transfer error", str(e), actor, "error")
    threading.Thread(target=work, daemon=True).start()
    journal("Remote transfer started", job["source"] + " -> " + job["dest"], actor)
    return job

def checklist_from(b):
    form = dict(b.get("checklist") or {})
    hw = form.pop("hardware_hash", "") or b.get("hardware_hash", "")
    return _pre.build_checklist(form), hw

def start_custom_iso_job(plan, bundle, actor):
    """Create bootable custom Windows ISO as tracked job: build with
    progress/checksum, then export (server stays, this-computer =
    browser save picker download, rclone/cloud = upload transfer)."""
    jid = secrets.token_hex(4)
    export = plan["export"]
    job = {"id": jid, "kind": "custom-windows-iso",
           "source": plan["source"]["name"], "dest": export["dest"],
           "status": "running", "progress": 1,
           "log": ["Custom ISO build started: " + plan["source"]["path"]],
           "download": "", "sha256": ""}
    JOBS[jid] = job
    def prog(pct, label):
        job["progress"] = pct; job["log"] = (job["log"] + [label])[-60:]
    def work():
        try:
            r = _wiso.build_custom_iso(plan, bundle, progress=prog)
            if r.get("error"):
                job["status"] = "error"; job["log"].append(r["error"])
                journal("Custom Windows ISO error", r["error"], actor, "error"); return
            job["sha256"] = r["sha256"]
            job["log"].append(f"Built {r['name']} {r['size_human']} sha256 {r['sha256']}")
            if export["kind"] in ("rclone", "cloud"):
                prog(98, "Uploading to " + export["dest"] + " via rclone…")
                tr = _bsrc.transfer(DATA, export["remote"],
                                    (export["remote_path"] + "/" if export["remote_path"] else "")
                                    + export["filename"],
                                    r["dest"], "upload",
                                    progress=lambda pct, msg: prog(98, msg))
                if tr.get("error"):
                    job["status"] = "error"; job["log"].append(tr["error"])
                    journal("Custom ISO upload error", tr["error"], actor, "error"); return
                job["log"].append("Uploaded: " + export["dest"])
            elif export["kind"] == "this-computer":
                job["download"] = "/api/preinstall/download?file=" + quote(r["name"])
                job["log"].append("Ready for this computer: use the Save / download button "
                                  "(browser save picker where available).")
            job["status"] = "done"; job["progress"] = 100
            journal("Custom Windows ISO ready",
                    r["dest"] + " sha256 " + r["sha256"][:16] + " export=" + export["kind"], actor)
        except Exception as e:
            job["status"] = "error"; job["log"].append(str(e))
            journal("Custom Windows ISO error", str(e), actor, "error")
    threading.Thread(target=work, daemon=True).start()
    journal("Custom Windows ISO started", plan["source"]["path"] + " -> " + export["dest"], actor)
    return job

def start_kirra_github_job(app_id, actor):
    jid = secrets.token_hex(4)
    job = {"id": jid, "kind": "kirraapp-github", "source": app_id,
           "dest": "GitHub latest release", "status": "running",
           "progress": 1, "log": ["Pulling latest " + app_id + " from GitHub…"]}
    JOBS[jid] = job
    def prog(pct, label):
        job["progress"] = pct; job["log"] = (job["log"] + [label])[-60:]
    def work():
        try:
            name, data, version = _kapp.github_latest(app_id, progress=prog)
            _kapp.save_installer(DATA, app_id, name, data,
                                 origin="github latest release", version=version)
            job["status"] = "done"; job["progress"] = 100
            job["log"].append(f"Stored {name} {version} for first boot")
            journal("Kirra app pulled from GitHub", app_id + " " + name + " " + version, actor)
        except Exception as e:
            job["status"] = "error"; job["log"].append(str(e))
            journal("Kirra app GitHub pull error", app_id + ": " + str(e), actor, "error")
    threading.Thread(target=work, daemon=True).start()
    journal("Kirra app GitHub pull started", app_id, actor)
    return job

def safe_browse(root, rel=""):
    rootp = pathlib.Path(root).resolve()
    target = (rootp / rel).resolve()
    if rootp != target and rootp not in target.parents: raise ValueError("Path escapes the chosen folder")
    if not target.exists(): raise ValueError("Not found")
    if target.is_dir():
        items = []
        for p in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:500]:
            try: st = p.stat()
            except OSError: continue
            items.append({"name": p.name, "dir": p.is_dir(), "size": st.st_size,
                          "rel": str(p.relative_to(rootp))})
        return {"path": str(target), "items": items}
    return {"path": str(target), "file": True, "size": target.stat().st_size}

PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>KirraRescue — Rescue &amp; Deploy</title><link rel="icon" type="image/png" href="/icon.png"><link rel="shortcut icon" href="/favicon.ico"><script>try{document.documentElement.dataset.theme=localStorage.getItem('kirra-theme')||'kirra'}catch(e){document.documentElement.dataset.theme='kirra'}</script><style>
/* Themes (Rasel 23:51): selector persists; status colours FIXED in every theme */
:root,[data-theme=kirra]{--bg:#1b0f33;--bg2:#160a2e;--surface:#2a1454;--surface2:#241047;--surface3:#3b1d73;--border:#4a2a8a;--text:#f4efff;--muted:#c9b8f5;--accent:#f2b63c;--accent2:#7c3aed;--good-bg:#123a2e}
[data-theme=dark]{--bg:#0f172a;--bg2:#020617;--surface:#1e293b;--surface2:#16213a;--surface3:#334155;--border:#475569;--text:#e2e8f0;--muted:#94a3b8;--accent:#f2b63c;--accent2:#2563eb;--good-bg:#052e22}
[data-theme=light]{--bg:#f4f1fb;--bg2:#e9e2f7;--surface:#ffffff;--surface2:#efe9fb;--surface3:#ddd0f5;--border:#b7a3e0;--text:#241047;--muted:#5b4a86;--accent:#b7791f;--accent2:#6d28d9;--good-bg:#dcfce7}
[data-theme=midnight]{--bg:#050816;--bg2:#02040d;--surface:#0b1226;--surface2:#0a0f22;--surface3:#16213a;--border:#26365e;--text:#dbeafe;--muted:#93a7c9;--accent:#f2b63c;--accent2:#2563eb;--good-bg:#052e22}
[data-theme=teal]{--bg:#04201d;--bg2:#021512;--surface:#07332e;--surface2:#062a26;--surface3:#0b4a42;--border:#147a6e;--text:#e6fff9;--muted:#9fd8cf;--accent:#f2b63c;--accent2:#0d9488;--good-bg:#064e3b}
/* Semantic status: identical green/yellow/red/blue in ALL themes, badge contrast */
:root{--status-good:#16a34a;--status-caution:#eab308;--status-bad:#dc2626;--status-info:#2563eb}
.good,.st-good{background:var(--status-good)!important;color:#fff!important;border-radius:999px;padding:1px 9px;font-weight:700}
.caution,.st-caution{background:var(--status-caution)!important;color:#111!important;border-radius:999px;padding:1px 9px;font-weight:700}
.bad,.st-bad{background:var(--status-bad)!important;color:#fff!important;border-radius:999px;padding:1px 9px;font-weight:700}
.info,.st-info{background:var(--status-info)!important;color:#fff!important;border-radius:999px;padding:1px 9px;font-weight:700}
.logchart div{background:var(--status-good)}.logchart div.err{background:var(--status-bad)}
#themesel{padding:5px;border-radius:999px}

*{box-sizing:border-box}body{font-family:system-ui;background:var(--bg);color:var(--text);margin:0;padding-bottom:64px}
header{display:flex;gap:12px;align-items:center;padding:10px 20px;background:var(--surface);position:sticky;top:0;z-index:30;min-height:64px}
header img{width:40px;height:40px;border-radius:10px}header .ver{cursor:pointer;text-decoration:underline dotted;margin-left:6px;font-size:13px;color:var(--muted)}
/* Top first-row menu (Rasel 23:18): same tabs as left column, sticky under header */
#topmenu{display:flex;gap:4px;flex-wrap:wrap;align-items:center;padding:7px 14px;background:var(--surface2);border-bottom:1px solid var(--border);position:sticky;top:64px;z-index:29}
#topmenu button{background:var(--surface3);color:#fff;border:1px solid var(--border);border-radius:999px;padding:6px 10px;cursor:pointer;font-size:12.5px;white-space:nowrap}
#topmenu button:hover{border-color:var(--accent)}
#topmenu button.on{background:var(--accent);color:var(--surface2);font-weight:700;border-color:var(--accent)}
#layout{display:grid;grid-template-columns:200px 300px minmax(0,1fr);align-items:start}
/* Left menu + HDD column: sticky, own independent scroll — page scroll never moves them */
/* Left column = submenu of the selected main-menu page (starred main first) */
#submenu{display:flex;flex-direction:column;gap:6px;padding:14px 10px;background:var(--surface2);position:sticky;top:112px;height:calc(100vh - 112px - 52px);overflow-y:auto;overscroll-behavior:contain;align-self:start}
#submenu .subhead{font-weight:800;color:var(--accent);padding:2px 6px 6px;font-size:13px;text-transform:uppercase;letter-spacing:.04em}
#submenu button{background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:9px 12px;cursor:pointer;text-align:left}
#submenu button:hover{border-color:var(--accent)}
#submenu button.star{border-color:var(--accent);font-weight:700;background:var(--surface3)}
#layout.no-rail{grid-template-columns:200px minmax(0,1fr)}
#layout.no-rail #diskrail{display:none}
#diskrail{background:var(--surface2);padding:12px 10px;border-right:1px solid var(--border);position:sticky;top:112px;height:calc(100vh - 112px - 52px);overflow-y:auto;overscroll-behavior:contain;align-self:start}
#diskrail h3{margin:4px 0 8px}.railcard{background:var(--surface2);border:2px solid var(--border);border-radius:14px;padding:10px;margin:8px 0;cursor:grab}
.railcard:hover,.railcard.sel{border-color:var(--accent)}.railcard:active{cursor:grabbing}
.dropzone{border:2px dashed var(--border);border-radius:14px;padding:14px;margin:8px 0;text-align:center;color:var(--muted)}
.dropzone.over{border-color:var(--status-good);background:var(--good-bg);color:#fff}
.guide{background:var(--good-bg);border:1px solid var(--status-good);border-radius:12px;padding:12px;margin:10px 0}
body.advanced .guide{display:none}.expert-only{display:none}body.advanced .expert-only{display:block}
#actionmenu{position:fixed;inset:auto 16px 76px auto;width:min(430px,94vw);max-height:76vh;overflow:auto;background:var(--surface);border:2px solid var(--accent);border-radius:16px;padding:16px;z-index:20;box-shadow:0 12px 40px #000c}
#actionmenu .btn{display:block;width:100%;margin:5px 0;text-align:left}
.partbar button{border:0;cursor:pointer;min-width:3px;display:grid;place-items:center;font-size:10px;color:var(--bg2);font-weight:700;overflow:hidden;white-space:nowrap;padding:0}
.partbar button:hover{outline:2px solid #fff}
.listrow{display:flex;gap:8px;align-items:center;background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:8px;margin:6px 0;cursor:grab}
.btn{background:var(--surface3);color:#fff;border:1px solid var(--accent);border-radius:10px;padding:9px 14px;cursor:pointer;text-align:left}
main{padding:18px;max-width:1180px;width:100%;margin:auto;min-width:0}
.card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px;margin:12px 0;scroll-margin-top:170px}
table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid var(--border);text-align:left}
.good{color:var(--status-good)}.caution{color:var(--accent)}.bad{color:var(--status-bad)}.muted{color:var(--muted)}
input,select{max-width:100%;background:var(--bg);color:#fff;border:1px solid var(--border);border-radius:8px;padding:9px;margin:4px}
.bar{height:16px;background:var(--bg);border-radius:8px;overflow:hidden;position:relative}
.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--status-good),var(--accent));border-radius:8px;transition:width .6s}
.bar span{position:absolute;inset:0;text-align:center;font-size:11px;line-height:16px;font-weight:700;color:#fff;text-shadow:0 1px 2px #000}
.chip{display:inline-block;padding:2px 10px;border-radius:999px;background:var(--surface3);border:1px solid var(--accent);margin:2px;font-size:12px}
.chip.usb{border-color:var(--status-good)}.chip.sys{border-color:var(--status-bad)}.chip.pool{border-color:var(--status-info)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}
.diskcard{background:var(--surface2);border:1px solid var(--border);border-radius:16px;padding:16px}
.diskhead{display:flex;gap:12px;align-items:center}.diskicon{font-size:38px;line-height:1}
.donut{width:74px;height:74px;border-radius:50%;display:grid;place-items:center;font-weight:800;font-size:13px;flex:none}
.donut b{background:var(--surface2);border-radius:50%;width:54px;height:54px;display:grid;place-items:center}
.partbar{display:flex;height:26px;border-radius:8px;overflow:hidden;background:var(--bg);margin:10px 0 4px}
.partbar div{min-width:3px;display:grid;place-items:center;font-size:10px;color:var(--bg2);font-weight:700;overflow:hidden;white-space:nowrap}
.legend{font-size:12px;color:var(--muted)}.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin:0 4px 0 10px}
.gauges{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
.gauge{background:var(--surface2);border:1px solid var(--border);border-radius:14px;padding:14px;text-align:center}
.gauge .big{font-size:30px;font-weight:800}
.filegrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.filecard{background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:12px;word-break:break-word}
#dock{position:fixed;right:16px;bottom:64px;display:flex;gap:6px;z-index:6}
#dock .btn{border-radius:999px;box-shadow:0 4px 16px #0008}
#taskbar{position:fixed;left:0;right:0;bottom:0;background:var(--bg2);padding:8px 16px;display:flex;gap:14px;align-items:center;z-index:6}
#taskbar .bar{flex:1;max-width:420px}
.steps{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}.step{flex:1 1 140px;background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:10px;text-align:center}.step b{font-size:20px}.step.on{border-color:var(--accent);background:var(--surface3)}
.logchart{display:flex;gap:4px;align-items:flex-end;height:70px;margin:10px 0}
.logchart div{flex:1;background:var(--status-good);border-radius:4px 4px 0 0;min-height:4px}
.logchart div.err{background:var(--status-bad)}
pre{white-space:pre-wrap;word-break:break-word}
@media(max-width:1100px){#layout,#layout.no-rail{grid-template-columns:180px minmax(0,1fr)}#diskrail{display:none!important}}
@media(max-width:760px){#layout,#layout.no-rail{grid-template-columns:minmax(0,1fr)}
#submenu{flex-direction:row;flex-wrap:nowrap;overflow-x:auto;overflow-y:hidden;height:auto;top:106px;z-index:20;padding:8px;-webkit-overflow-scrolling:touch}
#submenu .subhead{display:none}#submenu button{flex:none;white-space:nowrap;border-radius:999px;padding:7px 12px}
#topmenu{flex-wrap:nowrap;overflow-x:auto;top:60px;padding:6px 8px;-webkit-overflow-scrolling:touch}
#topmenu button{flex:none;padding:7px 12px}
main{padding:12px}header{flex-wrap:wrap;min-height:60px;padding:8px 12px}}

/* SOP card/list view toggle (Rasel 31 Dec 2026): cards default, list compact, persisted */
#viewsel{padding:5px;border-radius:999px}
.togglegrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin:8px 0}
.togglecard{background:var(--surface2,var(--bg));border:1px solid var(--border,var(--surface3));border-radius:14px;padding:12px;display:block;cursor:pointer}
.togglecard:has(input:checked){border-color:var(--status-good,#22c55e);background:var(--good-bg,rgba(34,197,94,.14))}
.togglecard small{display:block;margin-top:4px}
body[data-view=list] .grid,body[data-view=list] .togglegrid,body[data-view=list] .filegrid,body[data-view=list] .gauges{grid-template-columns:minmax(0,1fr);gap:6px}
body[data-view=list] .togglecard,body[data-view=list] .diskcard,body[data-view=list] .filecard,body[data-view=list] .gauge{padding:7px 12px;border-radius:10px;text-align:left}
body[data-view=list] .togglecard small{display:inline;margin:0 0 0 8px}
body[data-view=list] .card{padding:10px 14px;margin:8px 0}
body[data-view=list] .diskicon{font-size:20px}
body[data-view=list] .donut{width:44px;height:44px;font-size:10px}
body[data-view=list] .donut b{width:32px;height:32px}
body[data-view=list] .gauge .big{font-size:18px;display:inline;margin-right:8px}
</style></head><body>
<header><img src="/icon.png" alt="KirraRescue shield"><div><b>KirraRescue</b> <span class="muted ver" title="Help → About" onclick="show('help')">v__VER__</span><div class=muted>Rescue any machine — read-only first, no subscription</div></div>
<span style="margin-left:auto" id=who></span><label class=chip title="App theme — status colours stay green/yellow/red/blue in every theme">🎨 Theme <select id=themesel aria-label="Theme" onchange="setTheme(this.value)"><option value=kirra>Kirra Purple</option><option value=dark>Dark</option><option value=light>Light</option><option value=midnight>Midnight</option><option value=teal>Teal</option></select></label><label class=chip title="Card view (default, like Deploy Customize) or compact list view — remembered on this browser">▦ View <select id=viewsel aria-label="Card or list view" onchange="setView(this.value)"><option value=cards>▦ Cards</option><option value=list>☰ List</option></select></label><label class=chip title="Beginner shows teaching guides; Advanced shows expert tools"><input type=checkbox id=modeadv onchange="setMode(this.checked)"> Advanced mode</label><button class=btn onclick="logout()">Logout</button></header>
<nav id=topmenu aria-label="Main menu"></nav>
<div id=layout><nav id=submenu aria-label="Section submenu"></nav><aside id=diskrail aria-label="Detected disks column"></aside><main id=main>Loading…</main></div>
<div id=actionmenu style="display:none" role=dialog aria-label="Disk and partition actions"></div>
<div id=dock><button class=btn onclick="show('dashboard')">☰ Menu</button><button class=btn onclick="show('logs')">⚠ Action <span id=act></span></button><button class=btn onclick="scrollTo(0,0)">↑ Top</button></div>
<div id=taskbar><span>🛡 KirraRescue</span><span id=taskjob class=muted>No jobs</span><div class=bar id=taskprog style="display:none"><i style="width:0%"></i><span></span></div><span id=pill class=muted style="margin-left:auto">Ready</span></div>
<script>
function setTheme(t){document.documentElement.dataset.theme=t;try{localStorage.setItem('kirra-theme',t)}catch(e){}const s=document.getElementById('themesel');if(s)s.value=t}
function setView(v){v=(v=='list')?'list':'cards';document.body.dataset.view=v;try{localStorage.setItem('kirra-view',v)}catch(e){}const s=document.getElementById('viewsel');if(s)s.value=v}
try{setView(localStorage.getItem('kirra-view')||'cards')}catch(e){setView('cards')}
setTheme(document.documentElement.dataset.theme||'kirra');
const TABS=[['dashboard','Dashboard'],['disks','Disks & Health'],['storage','Storage Pools'],['browse','Browse & Extract'],['recovery','Data Recovery'],['image','Image & Clone'],['windows','Windows Tools'],['bootusb','Boot USB'],['preinstall','Pre-Install'],['oem','🏭 OEM Builder'],['postinstall','⭐ Post-Install'],['logs','Log Viewer'],['integrations','Integrations'],['agent','⭐ Agent Actions'],['help','Help ?'],['settings','Settings']];
let cur='dashboard',DISKS=[],EXPERT=false,DISKSIG='',SEL='',LISTVIEW=false,QUEUE=[];
const WHERE='Disks shown are attached to the machine running the KirraRescue service: NAS-attached disks when connected to a KirraNAS/Rescue server, this computer internal + USB disks in local tray mode. Plug in a USB disk and it appears here automatically.';
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function api(p,m,b){const c=new AbortController();const t=setTimeout(()=>c.abort(),12000);
 try{const r=await fetch(p,{method:m||'GET',headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):undefined,signal:c.signal});
 return await r.json()}catch(e){return {error:e.name=='AbortError'?'Timed out after 12s — host busy, press Retry':'Network error: '+e.message}}
 finally{clearTimeout(t)}}
function skeleton(label){return `<div class=card><h2>⏳ ${esc(label||'Loading')}…</h2>${progBar(35,'working — page stays responsive')}
 <p class=muted>Detecting disks/storage in the background (timeouts + cache, max ~12s).</p>
 <div class=gauges><div class=gauge><div class=big>💽 …</div>disks</div><div class=gauge><div class=big>🗄 …</div>storage</div>
 <div class=gauge><div class=big>⏳ …</div>jobs</div></div></div>`}
function loadErr(t,d){return `<div class=card><h2>⚠ Could not load ${esc(t)}</h2><p class=bad>${esc((d&&d.error)||'Unknown error')}</p>
 <button class=btn onclick="show('${t}')">↻ Retry</button></div>`}
const SUB={dashboard:[['⭐ Overview','sec-overview'],['Disks','sec-disks'],['Jobs','sec-jobs']],
disks:[['⭐ Disks & partitions','sec-disks'],['Health / SMART','sec-disks'],['Rescan','sec-disks']],
storage:[['⭐ Pools','sec-pools'],['Create pool','sec-pool-new'],['Datasets & shares','sec-datasets'],['Snapshots','sec-snaps'],['Queue (undo)','sec-queue']],
browse:[['⭐ Device drives','sec-browse-device'],['This computer','sec-browse-this'],['Network share','sec-browse-network'],['Kirra cloud share','sec-browse-cloud']],recovery:[['⭐ Data Recovery','sec-recovery'],['Scan progress','rscan'],['Results','rresults']],
image:[['⭐ Restore from image','sec-restore'],['Image a disk','sec-image'],['Clone disk','sec-clone'],['Convert','sec-restore'],['Jobs','jobs']],
windows:[['⭐ Windows Tools','sec-windows'],['🪟 Customisation','sec-win-customize'],['⭐ Debloat','sec-win-debloat'],['Privacy/AI','sec-win-privacy'],['Optimize','sec-win-optimize'],['Customize Theme/Taskbar/Wallpaper','sec-win-appearance'],['🖼 Wallpaper/Lock/Logon','sec-win-images'],['Region/Locale','sec-win-region'],['Accounts/OOBE','sec-win-accounts'],['Apps/WinGet','sec-win-apps'],['🧩 Drivers','sec-win-drivers'],['Branding','sec-win-branding'],['🛡 Essential Eight','sec-win-essential8'],['🧱 KirraSecure Firewall','sec-win-kirrasecure']],
bootusb:[['⭐ 1 Detect USB','boot-step1'],['2 Select USB','boot-step2'],['3 Create KirraBoot','boot-step3'],['4 Add ISO','boot-step4'],['5 Boot menu','boot-step5']],
preinstall:[['⭐ Pre-Install Checklist','sec-pre'],['Computer name','sec-pre'],['⭐ Debloat','sec-pre-debloat'],['Privacy/AI','sec-pre-privacy'],['Optimize','sec-pre-optimize'],['Customize Theme/Taskbar/Wallpaper','sec-pre-appearance'],['🖼 Wallpaper/Lock/Logon','sec-pre-images'],['Region/Locale','sec-pre-region'],['Accounts/OOBE','sec-pre-accounts'],['Intune hash','sec-pre-intune'],['Apps/WinGet','sec-pre-apps'],['🧩 Drivers','sec-pre-drivers'],['Branding','sec-pre-branding'],['🛡 Essential Eight','sec-pre-essential8'],['🧱 KirraSecure Firewall','sec-pre-kirrasecure'],['💿 Windows ISO Browse','sec-pre-iso'],['📤 Export destination','sec-pre-export'],['🛡 Create custom ISO','sec-pre-custom-iso'],['Summary','sec-pre-summary']],
oem:[['⭐ OEM Builder','sec-oem'],['💿 Windows ISO + edition','sec-oem-iso'],['⭐ Debloat','sec-oem-debloat'],['Privacy/AI','sec-oem-privacy'],['Optimize','sec-oem-optimize'],['Customize','sec-oem-appearance'],['🖼 Wallpaper/Lock/Logon','sec-oem-images'],['Region/Locale','sec-oem-region'],['Accounts/OOBE','sec-oem-accounts'],['Apps/WinGet','sec-oem-apps'],['🧩 Drivers','sec-oem-drivers'],['Branding','sec-oem-branding'],['🛡 Essential Eight','sec-oem-essential8'],['🧱 KirraSecure','sec-oem-kirrasecure'],['📤 Export','sec-oem-export'],['🏭 Build OEM ISO','sec-oem-build'],['💿 Built images','sec-oem-outputs']],
postinstall:[['⭐ Post-Install portable','sec-post'],['⭐ Debloat / Customise','sec-post-apply'],['⬇ Install allowed apps','sec-post-install'],['🩹 Patch applications','sec-post-patch'],['🗑 Uninstall apps','sec-post-uninstall'],['🔑 Intune enrol/hash','sec-post-intune'],['📡 KirraWatch policy','sec-post-watch'],['▶ Apply / progress','sec-post-run']],
logs:[['⭐ Log Viewer','sec-logs'],['Errors','sec-logs']],integrations:[['⭐ Integrations','sec-int'],['Agent token','sec-int'],['Downloads','dl']],
agent:[['⭐ Agent Actions','sec-agent']],help:[['⭐ Help','sec-help'],['About','sec-help']],settings:[['⭐ Settings','sec-set'],['ACL','sec-set'],['🔑 Account security','sec-account']]};
const RAIL_TABS=['dashboard','disks','storage','browse','recovery','image','windows','bootusb','preinstall','oem'];
function tabs(){$('#topmenu').innerHTML=TABS.map(t=>`<button class="${cur==t[0]?'on':''}" onclick="show('${t[0]}')">${t[1]}</button>`).join('');
 const label=(TABS.find(t=>t[0]==cur)||[])[1]||cur;
 $('#submenu').innerHTML=`<div class=subhead>${label}</div>`+(SUB[cur]||[]).map(x=>`<button class="${x[0].startsWith('⭐')?'star':''}" onclick="goSec('${x[1]}')">${x[0]}</button>`).join('');
 document.getElementById('layout').classList.toggle('no-rail',!RAIL_TABS.includes(cur))}
function goSec(id){const e=document.getElementById(id);if(e)e.scrollIntoView({behavior:'smooth',block:'start'})}
function progBar(pct,label){pct=Math.max(0,Math.min(100,Math.round(pct||0)));return `<div class=bar role=progressbar aria-valuenow=${pct}><i style="width:${pct}%"></i><span>${pct}%${label?' · '+esc(label):''}</span></div>`}
async function copySysInfo(){const d=await api('/api/health');await navigator.clipboard.writeText('KirraRescue v'+(d.version||'__VER__')+' '+location.origin+' '+navigator.userAgent);toast('System info copied (no secrets)')}
async function logout(){await api('/api/logout','POST',{});location.reload()}

function setMode(adv){document.body.classList.toggle('advanced',adv);EXPERT=adv;
 toast(adv?'Advanced mode: expert tools shown':'Beginner mode: guides shown, expert tools hidden')}


/* Build SOP: in-app modal instead of browser alert/confirm/prompt */
function kirraModal(html){return new Promise(res=>{document.querySelectorAll('.kirra-modal').forEach(e=>e.remove());
 const w=document.createElement('div');w.className='kirra-modal';w.setAttribute('role','dialog');w.setAttribute('aria-modal','true');
 w.style.cssText='position:fixed;inset:0;background:rgba(0,0,0,.55);display:grid;place-items:center;z-index:9999;padding:16px';
 w.innerHTML=`<div class=card style="max-width:520px;width:100%;max-height:88vh;overflow:auto;text-align:left">${html}</div>`;
 document.body.appendChild(w);const f=w.querySelector('button,input');if(f)f.focus();res(w)})}
function kirraClose(v){const w=document.querySelector('.kirra-modal');if(w)w.remove();return v}
async function kirraAlert(msg){msg=String(msg??'');
 const codes=msg.match(/[A-Z0-9]{4,}-[A-Z0-9]{4,}(?:-[A-Z0-9]{4,})*/g);
 if(/recovery codes/i.test(msg)&&codes&&codes.length>=3)return kirraRecoveryModal(codes,msg);
 const w=await kirraModal(`<h3>ℹ️ Kirra</h3><p style="white-space:pre-wrap">${esc(msg)}</p>
 <button class=btn id=kmOk>OK</button>`);
 return new Promise(r=>{w.querySelector('#kmOk').onclick=()=>{kirraClose();r(true)}})}
async function kirraRecoveryModal(codes,msg){
 const w=await kirraModal(`<h3>🔑 Save your recovery codes</h3>
 <p class=guide>🧭 Shown <b>ONCE</b> — each code works once if you forget your password or lose 2FA. No backdoor, no default password.</p>
 <pre id=kmCodes style="font-size:16px;line-height:1.7">${codes.join(String.fromCharCode(10))}</pre>
 <p><button class=btn id=kmMask>🙈 Hide codes</button>
 <button class=btn id=kmCopy>📋 Copy</button>
 <button class=btn id=kmDl>⬇️ Download .txt</button>
 <button class=btn id=kmPrint>🖨 Print</button></p>
 <label class=chip><input type=checkbox id=kmSaved> I have saved these recovery codes</label>
 <p><button class=btn id=kmOk disabled>Continue</button></p>`);
 let masked=false;const pre=w.querySelector('#kmCodes');
 w.querySelector('#kmMask').onclick=e=>{masked=!masked;
  pre.textContent=masked?codes.map(c=>'••••-••••-••••').join(String.fromCharCode(10)):codes.join(String.fromCharCode(10));
  e.target.textContent=masked?'👁 Show codes':'🙈 Hide codes'};
 w.querySelector('#kmCopy').onclick=async()=>{await navigator.clipboard.writeText(codes.join(String.fromCharCode(10)));
  w.querySelector('#kmCopy').textContent='✓ Copied'};
 w.querySelector('#kmDl').onclick=()=>{const a=document.createElement('a');
  a.href='data:text/plain;charset=utf-8,'+encodeURIComponent('Kirra recovery codes — keep private, each works once'+String.fromCharCode(10,10)+codes.join(String.fromCharCode(10)));
  a.download='kirra-recovery-codes.txt';a.click()};
 w.querySelector('#kmPrint').onclick=()=>{const p=window.open('','_blank');
  p.document.write('<h1>Kirra recovery codes</h1><p>Keep private. Each code works once.</p><pre style="font-size:18px">'+codes.join(String.fromCharCode(10))+'</pre>');p.document.close();p.print()};
 const ok=w.querySelector('#kmOk');
 w.querySelector('#kmSaved').onchange=e=>ok.disabled=!e.target.checked;
 return new Promise(r=>{ok.onclick=()=>{kirraClose();r(true)}})}
async function kirraConfirm(msg){const w=await kirraModal(`<h3>⚠ Are you sure?</h3>
 <p style="white-space:pre-wrap">${esc(String(msg))}</p>
 <button class=btn id=kmYes>Yes, continue</button> <button class=btn id=kmNo>Cancel</button>`);
 return new Promise(r=>{w.querySelector('#kmYes').onclick=()=>{kirraClose();r(true)};
  w.querySelector('#kmNo').onclick=()=>{kirraClose();r(false)}})}
async function kirraPrompt(msg){const w=await kirraModal(`<h3>✏️ Kirra</h3><p>${esc(String(msg))}</p>
 <input id=kmIn style="width:100%"><p><button class=btn id=kmOk>OK</button>
 <button class=btn id=kmNo>Cancel</button></p>`);
 return new Promise(r=>{w.querySelector('#kmOk').onclick=()=>{const v=w.querySelector('#kmIn').value;kirraClose();r(v)};
  w.querySelector('#kmNo').onclick=()=>{kirraClose();r(null)}})}

/* Build SOP login: password eye + strength + Essential Eight (all Kirra apps) */
function pwEyes(root){(root||document).querySelectorAll('input[type=password]:not([data-eye])').forEach(i=>{
 i.dataset.eye=1;const w=document.createElement('span');
 w.style.cssText='position:relative;display:inline-flex;vertical-align:middle';
 i.parentNode.insertBefore(w,i);w.appendChild(i);i.style.paddingRight='38px';
 const b=document.createElement('button');b.type='button';b.textContent='👁';b.title='Show/hide password';
 b.setAttribute('aria-label','Show/hide password');b.className='pweye';
 b.style.cssText='position:absolute;right:4px;top:50%;transform:translateY(-50%);margin:0;padding:2px 6px;background:transparent;border:0;cursor:pointer;font-size:15px';
 b.onclick=()=>{i.type=i.type=='password'?'text':'password';b.textContent=i.type=='password'?'👁':'🙈';i.focus()};
 w.appendChild(b);
 if(!/token|secret/i.test((i.id||'')+' '+(i.placeholder||''))){ /* strength on setup/reset/change AND sign-in hint */
  const m=document.createElement('div');m.className='pwstrength';m.setAttribute('aria-live','polite');
  m.style.cssText='font-size:12px;margin:2px 0 6px';w.after(m);
  const upd=()=>{const v=i.value;let s=0;if(v.length>=8)s++;if(v.length>=12)s++;
   if(/[a-z]/.test(v)&&/[A-Z]/.test(v))s++;if(/\d/.test(v))s++;if(/[^A-Za-z0-9]/.test(v))s++;
   const lab=['','Weak','Fair','Good','Strong','Excellent'][s];
   const col=['#888','#e5484d','#f5a524','#f5d90a','#30a46c','#30a46c'][s];
   m.innerHTML=v?`Password strength: <b style="color:${col}">${lab}</b> <span style="display:inline-block;width:90px;height:7px;background:#333;border-radius:4px;vertical-align:middle"><i style="display:block;height:7px;border-radius:4px;width:${s*20}%;background:${col}"></i></span> ${v.length<12?'— 12+ characters recommended (Essential Eight)':''}`:`Password strength: <b style="color:#888">—</b> <span style="display:inline-block;width:90px;height:7px;background:#333;border-radius:4px;vertical-align:middle"></span> 12+ characters recommended (Essential Eight)`};
  i.addEventListener('input',upd);upd();}
});}
try{new MutationObserver(()=>pwEyes()).observe(document.body,{childList:true,subtree:true});
document.addEventListener('DOMContentLoaded',()=>pwEyes());}catch(e){}
function essential8Card(){return `<div class=card style="margin-top:12px;text-align:left"><h3>🛡 Essential Eight recommendation</h3>
<p class=guide>🧭 <b>Recommended for every Kirra install:</b> strong unique password (12+), turn on <b>2FA</b> after first login, save recovery codes, keep updates on, use a separate admin account, restrict admin rights, application control, macro settings, user hardening and regular backups.</p>
<p><span class="badge good">Good</span> <span class="badge caution">Caution</span> <span class="badge bad">Bad</span> <span class="badge info">Info</span> status colours stay the same in every theme.</p></div>`}

function guide(txt){return `<div class=guide>🧭 <b>New here?</b> ${txt}</div>`}
function dropZone(id,label,hint){return `<div class=dropzone id=${id} data-dropzone="${id}"
 ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')"
 ondrop="dropDisk(event,'${id}')"><b>⬇ Drop a disk here — ${label}</b><br><span class=muted>${hint}</span></div>`}
function dragDisk(e,path){e.dataTransfer.setData('text/kirra-disk',path);e.dataTransfer.setData('text/plain',path)}
function dropDisk(e,zone){e.preventDefault();e.currentTarget.classList.remove('over');
 const path=e.dataTransfer.getData('text/kirra-disk')||e.dataTransfer.getData('text/plain');
 if(!path)return;SEL=path;renderRail();
 const map={'dz-source':['isrc','csrc','rsrc','wsrc'],'dz-dest':['cdest','rdest2'],'dz-browse':[],'dz-recover':['rsrc'],
  'dz-image':['isrc'],'dz-clone':['csrc'],'dz-restore':['rdest2'],'dz-boot':[],'dz-pool':[]};
 (map[zone]||[]).forEach(id=>{const el=document.getElementById(id);if(el)el.value=path});
 if(zone=='dz-browse'){const d=DISKS.find(x=>x.path==path);const mp=d&&d.partitions.find(p=>p.mountpoints.length);
  if(mp)browseMount(mp.mountpoints[0]);else toast('Disk has no mounted partition to browse — try Data Recovery')}
 if(zone=='dz-boot'){const r=document.querySelector(`input[name=bsel][value="${CSS.escape(path)}"]`);
  if(r){r.checked=true;bootSelect()}else toast('That disk is not a USB disk — Boot USB needs USB/removable')}
 if(zone=='dz-pool'){const c=document.querySelector(`.poolpick[value="${CSS.escape(path)}"]`);
  if(c){c.checked=true;toast('Disk added to pool selection')}else toast('Open Storage Pools to add this disk')}
 toast('Selected '+path+' → '+zone.replace('dz-',''))}
function selectDisk(path){SEL=path;renderRail();diskMenu(path)}
function renderRail(){const el=$('#diskrail');if(!el)return;
 el.innerHTML=`<h3>💽 Detected HDD / disks</h3>
 <p class=muted>Drag a disk card onto a target box, or click it for actions. Nothing changes until you confirm.</p>
 <button class=btn onclick="LISTVIEW=!LISTVIEW;renderRail()">${LISTVIEW?'🖼 Card view':'☰ List view'}</button>
 <button class=btn onclick="refreshRail()">↻ Rescan</button>`+
 (DISKS.length?DISKS.map(d=>LISTVIEW?
  `<div class=listrow draggable=true ondragstart="dragDisk(event,'${esc(d.path)}')" onclick="selectDisk('${esc(d.path)}')">
   <span>${d.usb?'🔌':'💽'}</span><span style="flex:1"><b>${esc(d.model||d.path)}</b><br>
   <span class=muted>${esc(d.serial||'no serial')} · ${esc(d.size_human)}</span></span></div>`
  :`<div class="railcard ${SEL==d.path?'sel':''}" draggable=true data-disk="${esc(d.path)}"
    ondragstart="dragDisk(event,'${esc(d.path)}')" onclick="selectDisk('${esc(d.path)}')" title="Click for actions, drag to a target">
   <b>${d.usb?'🔌':String(d.media).includes('SSD')?'⚡':'💽'} ${esc(d.model||'Unknown disk')}</b><br>
   <span class=muted>Serial: ${esc(d.serial||'not reported')}</span><br>
   <span class=chip>${esc(d.size_human)}</span><span class=chip>${esc(d.interface||'—')}</span><span class=chip>${esc(d.media)}</span>
   ${d.badges.map(b=>`<span class=chip>${esc(b)}</span>`).join('')}
   ${partBar(d).bar}
   <span class=muted>${d.partitions.length} partition(s) — click a colour segment for partition actions</span>
   ${d.protection?`<br><span class=caution>⚠ ${esc(d.protection)}</span>`:''}</div>`).join('')
  :'<p class=muted>No disks detected yet. Plug in a USB disk — it appears here automatically.</p>')}
async function refreshRail(){toast('Rescanning disks…');const d=await api('/api/disks?fresh=1&expert='+(EXPERT?1:0));if(d.error){toast(d.error);return}DISKS=d.disks;renderRail();toast('Disks rescanned: '+d.disks.length)}
function closeMenu(){$('#actionmenu').style.display='none'}
function diskMenu(path){const d=DISKS.find(x=>x.path==path);if(!d)return;SEL=path;renderRail();
 const mp=d.partitions.find(p=>p.mountpoints.length);
 $('#actionmenu').style.display='block';
 $('#actionmenu').innerHTML=`<button class=btn style="float:right;width:auto" onclick="closeMenu()">✕</button>
 <h3>${d.usb?'🔌':'💽'} ${esc(d.model||path)}</h3>
 <p class=muted>Serial: <b>${esc(d.serial||'not reported')}</b><br>${esc(d.path)} · ${esc(d.interface||'—')} · ${esc(d.media)} · ${esc(d.size_human)}</p>
 ${d.protection?`<p class=caution>⚠ Protected: ${esc(d.protection)}</p>`:''}
 ${guide('Pick what you want to do. Safe choices first — anything that erases asks you to type ERASE and the serial.')}
 ${mp?`<button class=btn onclick="closeMenu();browseMount('${esc(mp.mountpoints[0])}')">📁 Browse files</button>`:''}
 <button class=btn onclick="closeMenu();show('image').then(()=>{$('#isrc').value='${esc(path)}'})">💾 Image this disk (safe copy)</button>
 <button class=btn onclick="closeMenu();show('image').then(()=>{$('#csrc').value='${esc(path)}';goSec('sec-clone')})">🧬 Clone this disk → bigger disk</button>
 <button class=btn onclick="closeMenu();show('image').then(()=>{$('#rdest2').value='${esc(path)}';goSec('sec-restore')})">↩ Restore an image onto this disk</button>
 <button class=btn onclick="closeMenu();show('recovery').then(()=>{$('#rsrc').value='${esc(path)}'})">🛟 Recover deleted / lost files</button>
 <button class=btn onclick="partMenu('${esc(path)}','')">🧩 Partitions: expand / resize / create…</button>
 <button class=btn onclick="smart('${esc(d.name)}',this)">♥ SMART health check</button>
 <button class=btn onclick="surface('${esc(path)}')">🔍 Surface scan (read-only)</button>
 <button class=btn onclick="closeMenu();show('storage').then(()=>{const c=document.querySelector('.poolpick[value=\\'${esc(path)}\\']');if(c)c.checked=true})">🗄 Use in a storage pool</button>
 ${d.usb||d.removable?`<button class=btn onclick="closeMenu();show('bootusb')">🛡 Make KirraBoot USB</button>`:''}
 <button class="btn expert-only" onclick="closeMenu();show('windows')">⚠ Expert: wipe / sector tools</button>`}
function partMenu(diskPath,partPath){const d=DISKS.find(x=>x.path==diskPath);if(!d)return;
 const p=d.partitions.find(x=>x.path==partPath);
 $('#actionmenu').style.display='block';
 $('#actionmenu').innerHTML=`<button class=btn style="float:right;width:auto" onclick="closeMenu()">✕</button>
 <h3>🧩 ${p?esc(p.path):'Partitions on '+esc(d.model||diskPath)}</h3>
 ${p?`<p class=muted>${esc(p.size_human)} · ${esc(p.fstype||'no filesystem / RAW')}${p.label?' · label '+esc(p.label):''}
  ${p.mountpoints.length?' · mounted at '+esc(p.mountpoints.join(', ')):' · not mounted'}</p>`:partBar(d).bar}
 ${guide('Expand makes a partition bigger using free space next to it — your files stay. Format/delete erase: they ask for ERASE first. Every change is previewed and queued; remove from queue = undo.')}
 <label>Action <select id=pact><option value=expand>Expand to fill free space</option>
 <option value=resize>Resize…</option><option value=move>Move…</option><option value=create>Create new partition</option>
 <option value=format>Format… (erases)</option><option value=delete>Delete… (erases access)</option></select></label>
 <input id=psize placeholder="New size e.g. 500G (resize/create)">
 <select id=pfs><option>ext4</option><option>btrfs</option><option>xfs</option><option>ntfs</option><option>exfat</option><option>vfat</option></select>
 <input id=plabel placeholder="Label (format)">
 <button class=btn onclick="partPreview('${esc(diskPath)}','${esc(partPath)}')">👁 Preview plan (nothing runs)</button>
 <div id=pplan></div>`}
async function partPreview(disk,part){const body={action:$('#pact').value,params:{disk,partition:part,
 size:$('#psize').value,fstype:$('#pfs').value,label:$('#plabel').value}};
 const d=await api('/api/partition/plan','POST',body);
 $('#pplan').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:planHtml(d)}
function planHtml(d){return `<div class=card><b>${esc(d.title)}</b>
 ${(d.steps||[]).map(x=>`<p>${esc(x)}</p>`).join('')}
 ${(d.warnings||[]).map(x=>`<p class=caution>${esc(x)}</p>`).join('')}
 <details><summary class=muted>Exact commands (advanced)</summary><pre>${esc((d.commands||[]).map(c=>c.join(' ')).join('\\n'))}</pre></details>
 ${d.config_snippet?`<pre>${esc(d.config_snippet)}</pre>`:''}
 <p class=muted>${esc(d.progress_note||'')}</p>
 <button class=btn onclick='queuePlan(${JSON.stringify(d).replace(/'/g,"&#39;")})'>➕ Add to queue (undo before apply)</button></div>`}
async function queuePlan(plan){const d=await api('/api/queue','POST',{action:'add',plan});
 toast(d.error||'Queued — nothing has run yet. Remove from queue = undo.');if(cur=='storage')show('storage')}
async function queueAct(action,id){const d=await api('/api/queue','POST',{action,id});
 toast(d.message||d.error||'Queue updated');show('storage')}
async function queueApply(id){const confirm=await kirraPrompt('Applying queued plan '+id+'. If it erases, type ERASE:')||'';
 const serial=await kirraPrompt('Disk serial (only if asked on the plan):')||'';
 const d=await api('/api/queue','POST',{action:'apply',id,confirm,serial});
 kirraAlert(d.error||d.message);show('storage')}

function hashRoute(){const h=location.hash.replace(/^#/,'').split('/');return TABS.some(x=>x[0]==h[0])?h:['dashboard','']}
async function show(t,sec){cur=t;tabs();try{history.replaceState(null,'','#'+t+(sec?'/'+sec:''))}catch(e){}const m=$('#main');m.innerHTML=skeleton(t);renderRail();try{await showInner(t)}catch(e){m.innerHTML=loadErr(t,{error:e.message})}if(sec){const e=document.getElementById(sec);if(e)e.scrollIntoView({block:'start'})}}
async function showInner(t){const m=$('#main');
 if(t=='dashboard'){const d=await api('/api/dashboard');if(d.error||!d.disks){m.innerHTML=loadErr(t,d);return}DISKS=d.disks;renderRail();
  m.innerHTML=`<div class=card id=sec-overview><h2>⭐ KirraRescue — main settings</h2><p>${d.disks.length} disk(s) seen · ${d.jobs.filter(j=>j.status=='running').length} job(s) running · NAS: ${esc(d.nas_url||'standalone')}</p>
  <div class=gauges><div class=gauge><div class=big>💽 ${d.disks.length}</div>disk(s) detected</div>
  <div class=gauge><div class=big>⏳ ${d.jobs.filter(j=>j.status=='running').length}</div>job(s) running</div>
  <div class=gauge><div class=big>💾 ${esc(d.disks.reduce((a,x)=>a+(x.size_bytes||0),0)>0?Math.round(d.disks.reduce((a,x)=>a+(x.size_bytes||0),0)/1e9)+' GB':'—')}</div>total capacity seen</div>
  <div class=gauge><div class=big>${d.nas_url?'🔗 NAS':'🛡 Solo'}</div>${esc(d.nas_url||'standalone')}</div></div>
  <div id=sec-jobs></div><p class=muted>${WHERE}</p><p class=muted>Golden rule: image first, recover from the image, never write recovered files back to the source disk. Source disk stays untouched.</p></div>`+diskTable(d.disks)}
 if(t=='disks'){const d=await api('/api/disks?expert='+(EXPERT?1:0));if(d.error||!d.disks){m.innerHTML=loadErr(t,d);return}DISKS=d.disks;DISKSIG=sig(d.disks);renderRail();
  m.innerHTML=`<div class=card id=sec-disks><h2>⭐ Disks & partitions</h2>${guide('Left column lists every detected HDD. Click a disk or a coloured partition segment for actions, or drag the disk card onto a target box. Beginner mode explains each step; turn on Advanced mode (top right) for expert tools.')}<p class=muted>${WHERE}</p>${dropZone('dz-browse','Browse','Mounted partitions open read-only')}${dropZone('dz-recover','Recover','Deleted / formatted / lost files')}
  <button class=btn onclick="show('disks')">↻ Rescan disks</button>
  <label><input type=checkbox ${EXPERT?'checked':''} onchange="EXPERT=this.checked;show('disks')"> Expert: show loop/ram devices</label>
  <span class=muted>Auto-refresh on — USB hotplug is detected and logged.</span><div id=dtable>${diskTable(d.disks)}</div></div>`}
 if(t=='browse'){const d=await api('/api/browse/sources');DISKS=d.disks;
  const rem=(cat)=>d.remotes.filter(r=>r.category==cat).map(r=>`<div class=filecard><div style="font-size:30px">${cat=='cloud'?'☁️':'🌐'}</div><b>${esc(r.name)}</b><br><span class=chip>${esc(r.label)}</span>${r.host?`<span class=chip>${esc(r.host)}</span>`:''}<br><span class=muted>${r.has_secret?'secret/token saved (never shown)':'no secret saved'}</span><br><button class=btn onclick="remoteTest('${esc(r.name)}')">Test</button><button class=btn onclick="remoteBrowse('${esc(r.name)}','')">Browse</button><button class=btn onclick="remoteDelete('${esc(r.name)}')">Delete</button></div>`).join('')||'<p class=muted>No remotes yet — add one below.</p>';
  m.innerHTML=`${guide('Four places to browse: device drives, this computer, network share, Kirra cloud share. Browsing never writes to the source.')}<div class=card id=sec-browse-device><h2>⭐ Browse — logged-in device drives</h2>
  <p class=muted>Drives attached to the machine you are signed in to (NAS/LXC/Windows local service). Visual cards show model, serial, partitions. Browse a mounted partition, preview, extract — source is never written.</p>
  ${diskTable(d.disks)}
  ${dropZone('dz-dest','Copy destination','Drop a disk to copy files onto its mounted partition')}<input id=root placeholder="/mnt, /srv/pool, or D:\\ on Windows" size=40><input id=rel placeholder="subfolder (optional)"><button class=btn onclick="browse()">Browse folder</button><div id=blist></div></div>
  <div class=card id=sec-browse-this><h2>💻 Browse — this computer (browser)</h2>
  <p class=muted>Open the file browser of the computer you are accessing the web from. Pick files or a folder, preview, then copy to a destination on the logged-in device / NAS. Honest limit: a browser cannot read raw disks — for that use the Windows/Linux tray app local service or boot ISO.</p>
  <button class=btn onclick="thisFiles()">📂 Open files…</button><button class=btn onclick="thisFolder()">🗂 Open folder…</button>
  <div id=thisdrop style="border:2px dashed #f2b63c;border-radius:14px;padding:22px;text-align:center;margin:10px 0"><b>Drag &amp; drop files here</b><br><span class=muted>or use the buttons — fallback picker works in every browser</span><br>
  <input type=file id=thisfile multiple><input type=file id=thisdir webkitdirectory></div>
  <div id=thislist></div>
  <label>Copy to destination on logged-in device <input id=thisdest placeholder="/srv/pool/incoming or D:\\Incoming" size=38></label>
  <button class=btn onclick="thisUpload()">⬆ Copy selected to destination</button>
  <div id=thisprog></div></div>
  <div class=card id=sec-browse-network><h2>🌐 Browse — network share (rclone)</h2>
  <p class=muted>${esc(d.rclone.message)}</p>
  <div class=filegrid>${rem('network')}</div>
  <h3>Add network share</h3>
  <input id=nrname placeholder="Name e.g. office-share"><select id=nrtype>${d.rclone.network_types.map(x=>`<option value=${x.id}>${esc(x.label)}</option>`).join('')}</select>
  <input id=nrhost placeholder="Host / URL" size=26><input id=nruser placeholder="Username"><input id=nrpass type=password placeholder="Password">
  <input id=nrport placeholder="Port (optional)" size=10><button class=btn onclick="remoteAdd('network')">Add + save</button></div>
  <div class=card id=sec-browse-cloud><h2>☁️ Browse — Kirra cloud share</h2>
  <p class=muted>Same Connected Remotes code as KirraBackup &amp; Sync: S3, Google Drive, OneDrive, Dropbox, Box via rclone. Token panel: paste the rclone token for OAuth clouds (get it with <b>rclone authorize</b> on a desktop), or S3 keys. Tokens are stored only in rclone.conf on this host and never shown back.</p>
  <div class=filegrid>${rem('cloud')}</div>
  <h3>Add cloud remote</h3>
  <input id=crname placeholder="Name e.g. my-drive"><select id=crtype>${d.rclone.cloud_types.map(x=>`<option value=${x.id}>${esc(x.label)}</option>`).join('')}</select>
  <input id=crtoken placeholder="Token (OAuth clouds)" size=30><input id=crkey placeholder="S3 access key"><input id=crsecret type=password placeholder="S3 secret / client secret">
  <input id=crendpoint placeholder="S3 endpoint / region (optional)" size=26><button class=btn onclick="remoteAdd('cloud')">Add + save</button>
  <h3>Remote files</h3><input id=rpath placeholder="Remote path e.g. backups/2026" size=34>
  <label>Download to <input id=rdown placeholder="/srv/pool/incoming" size=30></label>
  <label>Upload local file <input id=rup placeholder="/srv/pool/file.iso" size=30></label>
  <div id=rlist></div><div id=rprog></div></div>`;
  const dz=$('#thisdrop');dz.ondragover=e=>{e.preventDefault();dz.style.background='#3b1d73'};
  dz.ondragleave=()=>dz.style.background='';dz.ondrop=e=>{e.preventDefault();dz.style.background='';thisPick([...e.dataTransfer.files])};
  $('#thisfile').onchange=e=>thisPick([...e.target.files]);$('#thisdir').onchange=e=>thisPick([...e.target.files])}
 if(t=='image'){const d=await api('/api/disks');DISKS=d.disks;const opts=d.disks.map(x=>`<option value="${esc(x.path)}">${esc(x.path)} ${x.badges.map(b=>'['+b+']').join(' ')} ${esc(x.model)} ${esc(x.serial)} ${esc(x.size_human)}${x.protection?' ⚠ '+esc(x.protection):''}</option>`).join('');
  m.innerHTML=`${guide('Image = safe file copy of a disk. Clone = copy straight to another disk. Restore = write an image back onto a disk. Drag a disk from the left column into a box, or pick from the list.')}${dropZone('dz-image','Image source','Disk to copy into an image file')}${dropZone('dz-clone','Clone source','Old disk — stays untouched as fallback')}${dropZone('dz-restore','Restore destination','Disk that will be overwritten — ERASE required')}<div class=card id=sec-image><h2>Image a disk (live/offline capture to file)</h2><select id=isrc>${opts}</select><input id=idest placeholder="/srv/pool/images/disk.img" size=36><button class=btn onclick="job('image')">Start image</button></div>
  <div class=card id=sec-clone><h2>Clone disk → disk (e.g. 250GB → 1TB upgrade)</h2><select id=csrc>${opts}</select> → <select id=cdest>${opts}</select>
  <input id=conf placeholder="Type ERASE"><button class=btn onclick="job('clone')">Start clone</button><p class=muted>Destination is overwritten. System/pool/mounted/same/smaller destinations are refused. USB destination is allowed when unmounted and ERASE is typed. Expand + boot repair after clone: see Help.</p></div>
  <div class=card id=sec-restore><h2>⭐ Restore from image — all disk images</h2>
  <p class=muted>Accepts IMG/raw/dd, ISO, VHD, VHDX, VMDK, VDI, QCOW/QCOW2, WIM/ESD/SWM, gzip/xz/zstd compressed, split parts, Kirra manifests. Browse local / USB / NAS / Deploy library, preview partitions and contents before restore. Source image untouched.</p>
  <input id=rlib placeholder="Library folder e.g. /srv/pool/images, /mnt/usb, Deploy share" size=44><button class=btn onclick="imgLibrary()">Browse library</button><div id=rliblist></div>
  <input id=rimg2 placeholder="Image path" size=44><button class=btn onclick="imgInspect()">Inspect / preview</button><pre id=rinfo></pre>
  <label>Destination disk <select id=rdest2>${opts}</select></label>
  <label><input type=checkbox id=rexpand checked> Expand to fill larger disk</label>
  <label><input type=checkbox id=rboot checked> Boot fix EFI/BCD/GRUB</label>
  <label><input type=checkbox id=rshrink> Shrink-if-used-fits</label>
  <input id=rconf placeholder="Type ERASE">
  <button class=btn onclick="imgPlan()">Restore plan</button><button class=btn onclick="imgRestore()">Start restore</button>
  <h3>Convert image</h3><input id=cimg placeholder="Source image" size=36><input id=cdest2 placeholder="New image path" size=36>
  <select id=cfmt><option>raw</option><option>qcow2</option><option>vhd</option><option>vhdx</option><option>vmdk</option><option>vdi</option><option>gzip</option><option>xz</option></select>
  <button class=btn onclick="imgConvert()">Convert</button><pre id=rout></pre></div><div id=jobs></div>`;pollJobs()}
 if(t=='recovery'){const d=await api('/api/disks');const tools=await api('/api/recovery/tools');
  const opts=d.disks.flatMap(x=>[`<option value="${esc(x.path)}">${esc(x.path)} ${x.badges.map(b=>'['+b+']').join(' ')} ${esc(x.model)} ${esc(x.serial)} ${esc(x.size_human)}</option>`,
   ...x.partitions.map(pp=>`<option value="${esc(pp.path)}">${esc(pp.path)} partition ${esc(pp.size_human)} ${esc(pp.fstype||'RAW/no filesystem')}</option>`)]).join('');
  m.innerHTML=`${guide('Rescue deleted/formatted/lost files read-only. Image a failing disk first; recover onto a different disk.')}${dropZone('dz-recover','Recover source','Disk/partition to rescue files from — read-only')}<div class=card id=sec-recovery><h2>⭐ Data Recovery — main settings</h2>
  <p class=muted>Data rescue: deleted files, formatted/RAW volume, lost partitions, file carving by type. Source is read-only, never written. Scan state and recovered files never go to the source disk.</p>
  <p class=caution>⚠ Failing/clicking disk: image it first, recover from the image. Deleted data on a TRIM SSD may already be gone. Encrypted volumes need your own password/recovery key — no bypass.</p>
  <p class=muted>${esc(tools.message)}</p>
  <label>Source disk/partition <select id=rsrc>${opts}</select></label>
  <label>or image file <input id=rimg placeholder="/srv/pool/images/disk.img" size=34></label><br>
  <label>Mode <select id=rmode><option value=deleted>Deleted files</option><option value=formatted>Formatted / RAW volume</option><option value=lost-partition>Lost partition search</option><option value=carving selected>File carving by type</option></select></label>
  <label>Depth <select id=rdepth><option value=quick>Quick scan</option><option value=deep selected>Deep scan</option></select></label>
  <label>Types <input id=rtypes value="jpg,png,gif,bmp,webp,pdf,zip,gz,7z,rar,mp4,mp3,wav,sqlite" size=44></label><br>
  <label>Recover to (different disk) <input id=rdest placeholder="/srv/pool/recovered" size=34></label>
  <button class=btn onclick="startScan()">Start scan</button>
  <span class=muted>Submenu: ⭐ Data Recovery · Scan · Results · Lost partitions · Sessions</span>
  <div id=rscan></div><div id=rresults></div></div>`;listScans()}
 if(t=='preinstall'){const c=await api('/api/preinstall');PRECAT=c;const d=c.device;
  const remotes=(c.remotes||[]).map(r=>`<option value="${esc(r.name)}">${esc(r.name)} (${esc(r.category)} · ${esc(r.label)})</option>`).join('');
  const tools=c.iso?c.iso.tools:{tools:[],message:''};
  m.innerHTML=`${guide('Before Windows installs: device → name → brand agent → ⭐ Debloat → Privacy/AI → Optimize → Customize → Region → Accounts/OOBE → Intune → Apps/WinGet → Drivers → Branding → Windows ISO browse/export → Create bootable custom ISO → summary. Left submenu jumps to each section.')}
  <div class=card id=sec-pre><h2>⭐ Pre-Install Checklist — main settings</h2>
  <p class=muted>Boot flow before installing Windows. Checklist + hash CSV go to the Deploy host inventory. <b id=p-custom-summary>Summary: …</b></p>
  <h3>1. Device</h3><input id=pm oninput="preName()" onblur="preName()" value="${esc(d.manufacturer)}" placeholder=Manufacturer><input id=pmo oninput="preName()" onblur="preName()" value="${esc(d.model)}" placeholder=Model>
  <input id=ps oninput="preName()" onblur="preName()" value="${esc(d.serial)}" placeholder=Serial><p class=muted>TPM ${d.tpm===null?'unknown':d.tpm} · MAC ${(d.macs||[]).join(', ')||'—'} · ${esc(d.source)} ${esc(d.error||'')}</p>
  <h3>2. Computer name</h3><p class=muted>${c.naming_guide.map(esc).join('<br>')}</p>
  <select id=pf onchange="preName()" onblur="preName()">${c.naming_formats.map(f=>`<option value=${f.id}>${esc(f.label)}</option>`).join('')}</select>
  <input id=pp placeholder="Custom prefix" oninput="preName()" onblur="preName()" onchange="preName()"><input id=pmn placeholder="Manual name" oninput="preName()" onblur="preName()" onchange="preName()"> <b>Preview: <span id=pname>${esc(d.computer_name)}</span></b> <small id=pvalid></small>
  <h3>3. Brand support agent</h3><label><input type=checkbox id=pa checked> Install at first boot</label><p class=muted id=pagent>${esc(d.agent.message)}</p></div>
  ${windowsCustomizeHtml('p',c)}
  <div class=card id=sec-pre-intune><h2>🔑 Intune / Autopilot hash — when?</h2><p class=muted>${(c.intune_timing||[]).map(esc).join('<br>')}<br>${c.intune_guide.map(esc).join('<br>')}</p><p class=muted>Steps: Connect Intune → Push hash → Waiting sync/profile → Ready → Start Windows installation → OOBE enrolment.</p><input id=pclient placeholder="Intune app (client) ID for Graph push (optional)" size=34><button class=btn onclick="preIntuneConnect()">Connect Intune (device-code)</button><button class=btn onclick="preIntunePush()">Push hash to Intune</button><pre id=pintout></pre>
  <label><input type=radio name=pint value=add> Add to Intune before OOBE</label>
  <label><input type=radio name=pint value=skip checked> Skip — continue and finish installation</label>
  <input id=pgt value=KirraDeploy placeholder="Group Tag"><input id=phash placeholder="Hardware hash (sensitive)" size=36>
  <button class=btn onclick="preHash()">Download hash CSV</button>
  <details><summary>Hash capture scripts (OOBE / WinPE OA3)</summary><pre>${esc(c.hash_scripts.oobe_powershell)}\\n\\n${esc(c.hash_scripts.winpe_oa3)}</pre></details></div>
  <div class=card id=sec-pre-iso style="border:2px solid #2ee6a8"><h2>💿 Windows ISO — Browse &amp; select</h2>
  ${guide('Select your own official Windows ISO four ways: server/NAS folder browser, this computer picker/drag-drop (the PC accessing the browser), network share, or Kirra cloud share (rclone remotes). Kirra never bundles Windows.')}
  <div class=filegrid>
   <div class=filecard><div style="font-size:30px">🗄</div><b>Server / NAS</b><br><span class=muted>Safe-root path browser on this Rescue server</span><br>
   <button class=btn onclick="isoBrowse('','iso')">📂 Browse ISO…</button></div>
   <div class=filecard><div style="font-size:30px">💻</div><b>This computer</b><br><span class=muted>Picker / drag-drop from the PC accessing the browser, uploaded with progress + checksum</span><br>
   <input type=file id=pisofile accept=".iso"></div>
   <div class=filecard><div style="font-size:30px">🌐</div><b>Network share</b><br><span class=muted>SMB/NFS/SFTP/FTP/WebDAV via rclone Connected Remotes</span><br>
   <button class=btn onclick="show('browse')">Add remote</button></div>
   <div class=filecard><div style="font-size:30px">☁️</div><b>Kirra cloud share</b><br><span class=muted>S3/Drive/OneDrive/Dropbox/Box via rclone</span><br>
   <button class=btn onclick="show('browse')">Add cloud remote</button></div></div>
  <div id=pisodrop style="border:2px dashed #f2b63c;border-radius:14px;padding:22px;text-align:center;margin:10px 0"><b>Drag &amp; drop Windows .iso here</b><br><span class=muted>from this computer — uploaded to this server with progress</span></div>
  <div id=pisoprog></div>
  <label>Selected Windows ISO <input id=piso placeholder="Browse and select, or upload from this computer" size=52></label>
  <button class=btn onclick="isoBrowse('','iso')">📂 Browse ISO</button><button class=btn onclick="isoInspect()">🔎 Inspect ISO</button>
  <div id=pisobrowse></div><div id=pisoinspect></div>
  <h3>Network / cloud ISO (rclone remote)</h3>
  <select id=pisoremote>${remotes||'<option value="">No remotes yet — add in Browse sources</option>'}</select>
  <input id=pisoremotepath placeholder="Remote folder e.g. isos/windows" size=30>
  <button class=btn onclick="isoRemoteBrowse()">Browse remote</button>
  <p class=muted>${esc((c.rclone||{}).message||'')}</p><div id=pisoremotelist></div></div>
  <div class=card id=sec-pre-export><h2>📤 Export destination — Browse &amp; select</h2>
  ${guide('Where the custom ISO / bundle goes: server/NAS folder (browse), this computer (browser save picker/download), or network/cloud rclone remote.')}
  <div class=filegrid>
   <label class=filecard><input type=radio name=pexpkind value=server checked> <b>🗄 Server / NAS folder</b><br><span class=muted>Browse folders on this server</span></label>
   <label class=filecard><input type=radio name=pexpkind value=this-computer> <b>💻 This computer</b><br><span class=muted>Save picker / download to the PC accessing the browser</span></label>
   <label class=filecard><input type=radio name=pexpkind value=rclone> <b>🌐 Network share</b><br><span class=muted>rclone remote upload with progress</span></label>
   <label class=filecard><input type=radio name=pexpkind value=cloud> <b>☁️ Kirra cloud share</b><br><span class=muted>rclone cloud remote upload</span></label></div>
  <label>Server export folder <input id=pexpfolder placeholder="Browse and select folder" size=44></label>
  <button class=btn onclick="isoBrowse('','export')">📂 Browse export folder…</button><br>
  <label>Remote <select id=pexpremote>${remotes||'<option value="">No remotes yet</option>'}</select></label>
  <label>Remote folder <input id=pexpremotepath placeholder="e.g. isos/custom" size=26></label>
  <label>File name <input id=pexpname value="KirraCustom-Windows.iso" size=30></label>
  <button class=btn onclick="exportPlan()">✔ Check export destination</button>
  <div id=pexpout></div></div>
  <div class=card id=sec-pre-custom-iso style="border:2px solid #f2b63c"><h2>🛡 Create bootable custom Windows ISO</h2>
  ${guide('Given your Windows ISO + this checklist: autounattend, ⭐ Debloat, Privacy/AI, Optimize, Customize, Region, Accounts, Apps, Drivers, Branding — rebuilt bootable (BIOS + UEFI) with job progress and sha256 checksum.')}
  <div class=togglegrid>${(c.iso?c.iso.custom_options:[]).map(o=>`<label class=togglecard><input type=checkbox class=pcustopt value="${o.id}" ${o.default?'checked':''}> ${esc(o.label)} <span class=muted>${esc(o.needs)}</span></label>`).join('')}</div>
  <p>${tools.tools.map(t=>`<span class="chip ${t.found?'usb':'sys'}" title="${esc(t.purpose)} — ${esc(t.install)}">${t.found?'✓':'✗'} ${esc(t.label)}</span>`).join('')}</p>
  <p class=muted>${esc(tools.message)} Honest requirements: xorriso/genisoimage (NAS/Linux) or oscdimg/Windows ADK (Windows) to rebuild; DISM/wimlib only to service install.wim itself.</p>
  <button class=btn onclick="customIsoPlan()">👁 Preview custom ISO plan</button>
  <button class=btn onclick="customIsoCreate()">🛡 Create bootable custom Windows ISO</button>
  <div id=pcustout></div><div id=jobs></div></div>
  <div class=card id=sec-pre-summary><h2>✅ Summary → Start Windows installation</h2>
  <p class=muted>${(c.boot_guide||[]).map(esc).join('<br>')}</p>
  <button class=btn onclick="preSubmit()">Save checklist + summary</button>
  <button class=btn onclick="preBundle()">Generate autounattend + boot bundle</button>
  <button class=btn onclick="downloadScript('debloat','p')">⬇ debloat.ps1</button>
  <button class=btn onclick="downloadScript('customize','p')">⬇ customize.ps1</button>
  <button class=btn onclick="saveCustomize('p')">💾 Save customisation choices</button>
  <pre id=pout></pre></div>`;
  applySavedCustomize('p');customCount();imgBind('p');drvBind('p');kappBind('p');
  const dz=$('#pisodrop');dz.ondragover=e=>{e.preventDefault();dz.style.background='#3b1d73'};
  dz.ondragleave=()=>dz.style.background='';
  dz.ondrop=e=>{e.preventDefault();dz.style.background='';isoUpload(e.dataTransfer.files)};
  $('#pisofile').onchange=e=>isoUpload(e.target.files);
  isoBrowse('','iso')}

 if(t=='oem'){const c=await api('/api/preinstall');PRECAT=c;const ov=await api('/api/oem');const d=c.device;
  const tools=c.iso?c.iso.tools:{tools:[],message:''};
  m.innerHTML=`${guide('🏭 OEM Builder — build your own custom OEM Windows ISO here in KirraRescue (portable EXE admin, no login; or installed/NAS). Same customisation parity as KirraDeploy OEM Builder. KirraDeploy itself stays installed on a PC/server/NAS: it stores images and deploys them (Image Library/PXE) — build here, then add the ISO to KirraDeploy to deploy many machines.')}
  <div class=card id=sec-oem><h2>⭐ OEM Builder — profile</h2>
  <p class=muted>${esc(ov.deploy_note||'')} ${esc(ov.never_bundled||'')}</p>
  <label>Profile name <input id=oprofile value="My OEM build" size=28></label>
  <button class=btn onclick="oemProfileSave()">💾 Save profile</button>
  <select id=oprofiles>${(ov.profiles||[]).map(x=>`<option value="${esc(x.id)}">${esc(x.name)}${x.edition?' · '+esc(x.edition):''}</option>`).join('')||'<option value="">No saved profiles yet</option>'}</select>
  <button class=btn onclick="oemProfileLoad()">📂 Load</button><button class=btn onclick="oemProfileDelete()">🗑 Delete</button>
  <p class=muted>Profiles store choices only — never password, hardware hash, token or product key.</p>
  <h3>Device / naming</h3><input id=om value="${esc(d.manufacturer)}" placeholder=Manufacturer><input id=omo value="${esc(d.model)}" placeholder=Model><input id=os value="${esc(d.serial)}" placeholder=Serial>
  <select id=of>${c.naming_formats.map(f=>`<option value=${f.id}>${esc(f.label)}</option>`).join('')}</select>
  <input id=op placeholder="Custom prefix"><input id=omn placeholder="Manual name">
  <label><input type=checkbox id=oa checked> Brand support agent at first boot</label>
  <label>Intune <select id=ointsel><option value=skip>Skip</option><option value=add>Add hash before OOBE</option></select></label>
  <input type=hidden id=ogt value=KirraDeploy><input type=hidden id=ohash value=""></div>
  <div class=card id=sec-oem-iso style="border:2px solid #2ee6a8"><h2>💿 Windows ISO + edition</h2>
  ${guide('Your own official Windows ISO: browse server/NAS, drag-drop/pick from this computer, or type a path on this PC (portable). Inspect shows Windows/boot markers; edition name (e.g. Windows 11 Pro) goes into autounattend InstallFrom — leave blank to choose at Setup.')}
  <div id=oisodrop style="border:2px dashed #f2b63c;border-radius:14px;padding:20px;text-align:center"><b>Drag &amp; drop Windows .iso here</b><br><input type=file id=oisofile accept=".iso"></div>
  <div id=oisoprog></div>
  <label>Selected Windows ISO <input id=oiso placeholder="Browse / drag-drop / type path" size=52></label>
  <label>Edition <input id=oedition placeholder="e.g. Windows 11 Pro (optional)" size=26></label>
  <button class=btn onclick="oemIsoBrowse('')">📂 Browse ISO…</button><button class=btn onclick="oemIsoInspect()">🔎 Inspect ISO</button>
  <div id=oisobrowse></div><div id=oisoinspect></div></div>
  ${windowsCustomizeHtml('o',c)}
  <div class=card id=sec-oem-export><h2>📤 Export destination</h2>
  ${guide('Server/NAS folder, this computer (browser save picker/download), or network/cloud rclone remote. Existing file is never silently overwritten.')}
  <label><input type=radio name=oexpkind value=server checked> 🗄 Server / NAS / this PC folder</label>
  <label><input type=radio name=oexpkind value=this-computer> 💻 This computer</label>
  <label><input type=radio name=oexpkind value=rclone> 🌐 Network/cloud remote</label><br>
  <label>Folder <input id=oexpfolder placeholder="Browse or type folder" size=42></label>
  <button class=btn onclick="oemIsoBrowse('','export')">📂 Browse folder…</button>
  <label>Remote <input id=oexpremote placeholder="rclone remote name" size=18></label>
  <label>Remote folder <input id=oexpremotepath placeholder="isos/custom" size=20></label>
  <label>File name <input id=oexpname value="KirraOEM-Windows.iso" size=28></label></div>
  <div class=card id=sec-oem-build style="border:2px solid #f2b63c"><h2>🏭 Build OEM ISO</h2>
  ${guide('Preview plan first: source, destination, stages, tools, warnings. Build runs as a job with progress/log/sha256; source ISO is never modified.')}
  <div class=togglegrid>${(c.iso?c.iso.custom_options:[]).map(o=>`<label class=togglecard><input type=checkbox class=ocustopt value="${o.id}" ${o.default?'checked':''}> ${esc(o.label)} <span class=muted>${esc(o.needs)}</span></label>`).join('')}</div>
  <p>${tools.tools.map(x=>`<span class="chip ${x.found?'usb':'sys'}" title="${esc(x.purpose)} — ${esc(x.install)}">${x.found?'✓':'✗'} ${esc(x.label)}</span>`).join('')}</p>
  <p class=muted>${esc(tools.message)}</p>
  <button class=btn onclick="oemPlan()">👁 Preview OEM build plan</button>
  <button class=btn onclick="oemCreate()">🏭 Build OEM ISO</button>
  <button class=btn onclick="downloadScript('debloat','o')">⬇ debloat.ps1</button>
  <button class=btn onclick="downloadScript('customize','o')">⬇ customize.ps1</button>
  <div id=ocustout></div><div id=jobs></div></div>
  <div class=card id=sec-oem-outputs><h2>💿 Built OEM images</h2>
  ${(ov.outputs||[]).length?ov.outputs.map(x=>`<p>💿 <b>${esc(x.name)}</b> <span class=chip>${esc(x.size_human)}</span> <span class=muted>${esc(x.path)}</span> ${x.download?`<button class=btn data-url="${esc(x.download)}" data-name="${esc(x.name)}" onclick="saveToThisComputer(this.dataset.url,this.dataset.name)">💾 Save to this computer</button>`:''}</p>`).join(''):'<p class=muted>No built OEM ISO yet — build one above, then add it to KirraDeploy Image Library (installed server) to deploy.</p>'}
  </div>`;
  applySavedCustomize('o');customCount();imgBind('o');drvBind('o');kappBind('o');
  const dz=$('#oisodrop');dz.ondragover=e=>{e.preventDefault()};dz.ondrop=e=>{e.preventDefault();oemIsoUpload(e.dataTransfer.files)};
  $('#oisofile').onchange=e=>oemIsoUpload(e.target.files)}
 if(t=='windows'){const cap=await api('/api/windows/capabilities');const d=await api('/api/disks');const c=await api('/api/preinstall');PRECAT=c;
  const opts=d.disks.map(x=>`<option value="${esc(x.path)}" data-num="${x.number??''}">${esc(x.path)} ${x.badges.map(b=>'['+b+']').join(' ')} ${esc(x.model)} ${esc(x.serial)} ${esc(x.size_human)}${x.protection?' ⚠ '+esc(x.protection):''}</option>`).join('');
  m.innerHTML=`${guide('Windows native tools preview first. Destructive actions need ERASE; ZFS/Btrfs/GRUB work goes via NAS or boot ISO. Windows customisation submenus below mirror Pre-Install — save choices there, or download debloat/customize scripts.')}
  <div class=card id=sec-windows><h2>⭐ Windows Tools — main settings</h2>
  <p>${cap.windows?('Running on Windows'+(cap.admin?' as admin — raw disk access available.':' — NOT admin: raw disk/image/clone/recovery need elevation (tray: Start local service admin, accept prompt).')):'Not running on Windows — plans below preview only; native execution happens in the Windows app (tray + browser + local service).'}</p>
  <p class=muted>Native: ${cap.native.map(esc).join(' · ')}</p>
  <h3>Live image / clone (VSS)</h3><select id=wsrc>${opts}</select><button class=btn onclick="vssPlan()">Show VSS + expand/boot-fix plan</button><pre id=wout></pre>
  <h3>Partition studio (preview first, destructive needs ERASE)</h3>
  <select id=wact><option>create</option><option>delete</option><option>format</option><option>label</option><option>letter</option><option>resize</option><option>convert</option><option>initialize</option><option>move</option></select>
  <input id=wdisk type=number placeholder="Disk #" style="width:80px"><input id=wpart type=number placeholder="Part #" style="width:80px">
  <input id=wletter placeholder="Letter" style="width:70px"><input id=wlabel placeholder="Label">
  <select id=wfs><option>NTFS</option><option>exFAT</option><option>FAT32</option><option>ReFS</option></select>
  <input id=wsize type=number placeholder="Size bytes"><input id=wconf placeholder="Type ERASE if destructive">
  <button class=btn onclick="partPlan()">Preview partition plan</button>
  <h3>Benchmark / TRIM / Secure wipe</h3><select id=wbsrc>${opts}</select>
  <button class=btn onclick="winJob('benchmark')">Benchmark (read-only)</button>
  <input id=wtrim placeholder="Letter" style="width:70px"><button class=btn onclick="trimVol()">TRIM SSD</button>
  <input id=wwipe placeholder="Type ERASE"><button class=btn onclick="winJob('wipe')">Secure wipe disk</button>
  <p class=caution>⚠ Wipe destroys all data on the selected disk. System/mounted disks are refused. SSD overwrite limits are stated on the certificate.</p>
  <h3>Via NAS / boot ISO only</h3>${cap.nas_or_boot_iso_only.map(x=>`<p>• <b>${esc(x.feature)}</b> — ${esc(x.where)}</p>`).join('')}
  </div>
  <div class=card id=sec-win-customize><h2>🪟 Windows customisation — OEM / Pre-Install submenus</h2>
  ${guide('Same sections as Pre-Install: ⭐ Debloat, Privacy/AI, Optimize, Customize Theme/Taskbar/Start/Explorer/Wallpaper-Lock-Logon, Region/Locale, Accounts/OOBE, Apps/WinGet, Drivers, Branding. Recommended ticks, live summary counts. Applied via autounattend.xml + first-boot.ps1 and the custom ISO build.')}
  <button class=btn onclick="saveCustomize('w')">💾 Save choices for Pre-Install</button>
  <button class=btn onclick="downloadScript('debloat','w')">⬇ debloat.ps1</button>
  <button class=btn onclick="downloadScript('customize','w')">⬇ customize.ps1</button>
  <button class=btn onclick="show('preinstall')">💿 Open Pre-Install ISO browse / custom ISO</button></div>
  ${windowsCustomizeHtml('w',c)}`;
  applySavedCustomize('w');customCount();imgBind('w');drvBind('w');kappBind('w')}
 if(t=='bootusb'){const d=await api('/api/disks');const cap=await api('/api/bootusb/capabilities');
  const usb=d.disks.filter(x=>x.usb||x.removable);
  const kb=(d.kirraboot||[]).map(k=>`<p class=good>🛡 ${esc(k.message)}</p>`).join('');
  const steps=`<div class=steps>${['1 🔌 Detect USB','2 👆 Select USB','3 🛡 Create KirraBoot','4 💿 Add ISO','5 ▶ Boot menu'].map((x,i)=>`<div class="step ${i==0?'on':''}"><b>${x.split(' ')[0]}</b><br>${x.slice(2)}</div>`).join('')}</div>`;
  m.innerHTML=`${guide('Five steps: detect USB, select it, create KirraBoot, drag ISOs into the ISO folder, boot and pick.')}<div class=card id=sec-boot><h2>⭐ Boot USB wizard — KirraBoot drag-and-drop multiboot</h2>${steps}
  <p><b>Create it once, then just drag &amp; drop .iso files into the ISO folder</b> on the KIRRA_ISOS drive — no app needed after creation. One USB holds many ISOs, space is shared, boot menu scans the ISO folder at boot.</p>
  <p class=muted>${esc(cap.layout)} · ${esc(cap.tools.message)}</p>
  <p class=caution>⚠ ${esc(cap.secure_boot.message)}</p>${kb}
  <h3 id=boot-step1>Step 1 — Detect USB</h3>
  <p class=muted>Auto-refresh on: plug in a USB stick/HDD and it appears as a card. <button class=btn onclick="show('bootusb')">↻ Rescan USB</button></p>
  ${usb.length?diskTable(usb):'<p class=caution>No USB/removable disk detected yet. Plug in a USB stick/HDD, wait a few seconds, press Rescan.</p>'}
  <h3 id=boot-step2>Step 2 — Select USB</h3>${dropZone('dz-boot','Boot USB','Drag a USB disk card here, or tick it below')}
  ${usb.length?`<div class=filegrid>${usb.map((x,i)=>`<label class=filecard style="cursor:pointer"><input type=radio name=bsel value="${esc(x.path)}" data-serial="${esc(x.serial)}" data-model="${esc(x.model)}" ${i==0?'checked':''} onchange="bootSelect()"> <span style="font-size:30px">🔌</span><br><b>${esc(x.model)}</b><br><span class=muted>Serial: ${esc(x.serial)}</span><br><span class=chip>${esc(x.size_human)}</span><span class=chip>${esc(x.path)}</span>${x.protection?`<br><span class=caution>⚠ ${esc(x.protection)}</span>`:''}</label>`).join('')}</div>`
  :'<p class=caution>👆 No USB selected yet — plug in a USB stick/HDD in Step 1, then tick its card here. Steps 3–5 stay visible below so you can see the full flow.</p>'}
  <input type=hidden id=bdisk value="${usb.length?esc(usb[0].path):''}">
  <h3 id=boot-step3>Step 3 — Create KirraBoot boot disk</h3>
  <div class=card style="background:#1e0d40"><p id=bselected>${usb.length?`✅ Selected USB: <b>${esc(usb[0].model)}</b> · Serial <b>${esc(usb[0].serial)}</b> · ${esc(usb[0].size_human)} · ${esc(usb[0].path)}`:'⏳ Waiting for USB selection in Step 2 — Create unlocks once a USB card is ticked.'}</p>
  <p class=muted>🧭 Guide: this erases the WHOLE selected USB and creates 512MB boot partition + KIRRA_ISOS drive with <b>/ISO</b> folder + README. Internal/system/pool disks are refused. Type <b>ERASE</b> and the disk serial exactly, Preview first if unsure, then Create. Progress bar shows in task bar + jobs below; verified after create: partitions + /ISO folder + README + boot files.</p>
  <input id=bconf placeholder="Type ERASE" ${usb.length?'':'disabled'}><input id=bserial placeholder="Type disk serial" ${usb.length?'':'disabled'}>
  <button class=btn onclick="bootPlan()" ${usb.length?'':'disabled'}>Preview layout</button>
  <button class=btn onclick="bootCreate()" ${usb.length?'':'disabled'}>🛡 Create KirraBoot USB</button>
  <div class=bar><i id=bcreatebar style="width:0%"></i><span id=bcreatespan>${usb.length?'Ready to create':'Waiting for USB'}</span></div>
  <div id=jobs></div></div>
  <h3 id=boot-step4>Step 4 — Add ISO</h3>
  <p class=muted>Sources: drag &amp; drop from this computer, ISO path on logged-in device/NAS, or Browse sources (network share / Kirra cloud share) then copy here. <button class=btn onclick="show('browse')">📂 Browse sources</button></p>
  <input id=broot placeholder="KIRRA_ISOS mount e.g. /mnt/usb or T:\\" size=36>
  <button class=btn onclick="bootIsos()">List ISOs</button>
  <button class=btn onclick="bootSync()">Sync menu (keeps ISOs)</button>
  <div id=bdrop style="border:2px dashed #f2b63c;border-radius:14px;padding:26px;text-align:center;margin:10px 0">
    <b>Drag &amp; drop .iso files here</b><br><span class=muted>copied into the ISO folder with progress + checksum — or drag them in Explorer/Finder, same folder</span><br>
    <input type=file id=bfile accept=".iso" multiple></div>
  <div class=bar><i id=bupbar style="width:0%"></i><span id=bupspan></span></div><p id=bupmsg class=muted></p>
  <input id=biso placeholder="…or ISO path from local/NAS library" size=36>
  <button class=btn onclick="bootAdd()">Add ISO</button>
  <div id=blist2></div>
  <h3 id=boot-step5>Step 5 — Boot menu preview</h3>
  <div id=bmenu><p class=muted>List ISOs above — boot menu entries preview here exactly as the USB will show them.</p></div>
  <pre id=bout></pre></div>`;
  const dz=$('#bdrop');
  dz.ondragover=e=>{e.preventDefault();dz.style.background='#3b1d73'};
  dz.ondragleave=()=>dz.style.background='';
  dz.ondrop=e=>{e.preventDefault();dz.style.background='';bootUpload(e.dataTransfer.files)};
  $('#bfile').onchange=e=>bootUpload(e.target.files);
  bootIsos();pollJobs()}

 if(t=='storage'){const d=await api('/api/storage');DISKS=d.disks;renderRail();
  const poolCards=d.storage.pools.map(pl=>`<div class=diskcard><div class=diskhead><div class=diskicon>🗄</div>
   <div style="flex:1"><b>${esc(pl.name)}</b> <span class=chip>${esc(pl.kind.toUpperCase())}</span>
   <span class="chip ${pl.health=='ONLINE'||pl.health=='online'?'usb':'sys'}">${esc(pl.health||'')}</span><br>
   <span class=muted>${pl.size?('Size '+esc(pl.size)+' · used '+esc(pl.alloc||pl.used||'')+' · free '+esc(pl.free||'')):('Used '+esc(pl.used||'—'))}</span>
   ${(pl.devices||[]).map(x=>`<br><span class=muted>• ${esc(x.path)} ${esc(x.size)}</span>`).join('')}</div></div>
   ${pl.free&&pl.size?progBar(50,'pool capacity'):''}
   <button class=btn onclick="storePlan('scrub',{pool:'${esc(pl.name)}',pool_kind:'${esc(pl.kind)}'})">🧹 Scrub (check + repair)</button>
   <button class=btn onclick="storePlan('snapshot',{target:'${esc(pl.name)}',name:'manual'})">📸 Snapshot</button></div>`).join('')
   ||'<p class=muted>No ZFS/Btrfs pool found on this host yet. Create one below — or this is a rescue boot: import happens read-only first from Disks.</p>';
  m.innerHTML=`<div class=card id=sec-pools><h2>⭐ Storage pools — full KirraNAS storage, in Rescue</h2>
  ${guide('A pool combines disks into safe storage. Mirror keeps a copy on two disks; RAIDZ survives a disk failure. Datasets are folder-like spaces, shares let other computers in, snapshots are frozen photos you can roll back to.')}
  <div class=gauges><div class=gauge><div class=big>🗄 ${d.storage.pools.length}</div>pool(s)</div>
  <div class=gauge><div class=big>📂 ${d.storage.datasets.length}</div>dataset(s)/volume(s)</div>
  <div class=gauge><div class=big>📸 ${d.storage.snapshots.length}</div>snapshot(s)</div>
  <div class=gauge><div class=big>🌐 ${d.storage.shares.length}</div>share(s)</div></div>
  <div class=grid>${poolCards}</div>
  ${d.storage.guide.map(x=>`<p class=muted>• ${esc(x)}</p>`).join('')}</div>
  <div class=card id=sec-pool-new><h2>Create a pool (guided)</h2>
  ${guide('Tick blank spare disks (or drag a disk card into the box). System/pool/mounted disks are refused automatically. Creating a pool erases the chosen disks — you will type ERASE + serial before anything runs.')}
  ${dropZone('dz-pool','Pool disk','Drag spare disks here to add them')}
  <div>${d.disks.map(x=>`<label class=listrow><input type=checkbox class=poolpick value="${esc(x.path)}">
   <span>${x.usb?'🔌':'💽'}</span><span style="flex:1"><b>${esc(x.model||x.path)}</b><br>
   <span class=muted>Serial ${esc(x.serial||'—')} · ${esc(x.size_human)} · ${esc(x.interface||'')}</span>
   ${x.protection?`<br><span class=caution>⚠ ${esc(x.protection)}</span>`:''}</span></label>`).join('')}</div>
  <input id=poolname placeholder="Pool name e.g. family-pool">
  <select id=poolkind><option value=zfs>ZFS</option><option value=btrfs>Btrfs</option></select>
  <select id=poolprof><option value=mirror>Mirror (2 disks, safest simple)</option>
  <option value=raidz>RAIDZ/RAID5 (3+ disks)</option><option value=raidz2>RAIDZ2 (4+ disks)</option>
  <option value=single>Single disk (no protection)</option></select>
  <button class=btn onclick="storePlan('create-pool',{name:$('#poolname').value,pool_kind:$('#poolkind').value,profile:$('#poolprof').value,disks:[...document.querySelectorAll('.poolpick:checked')].map(x=>x.value)})">👁 Preview pool plan</button>
  <h3>Add / replace a disk</h3>
  <input id=addpool placeholder="Pool name"><input id=adddisk placeholder="New spare disk /dev/sdX">
  <input id=olddisk placeholder="Failed disk (replace only)">
  <button class=btn onclick="storePlan('add-disk',{pool:$('#addpool').value,disk:$('#adddisk').value})">Preview add disk</button>
  <button class=btn onclick="storePlan('replace-disk',{pool:$('#addpool').value,disk:$('#adddisk').value,old_disk:$('#olddisk').value})">Preview replace disk</button>
  <div id=storeplan></div></div>
  <div class=card id=sec-datasets><h2>Datasets, volumes & shares</h2>
  <div class=filegrid>${d.storage.datasets.map(x=>`<div class=filecard>📂 <b>${esc(x.name)}</b><br>
   <span class=muted>used ${esc(x.used)} · free ${esc(x.avail)}</span><br>
   <button class=btn onclick="storePlan('snapshot',{target:'${esc(x.name)}',name:'manual'})">📸 Snapshot</button></div>`).join('')||'<p class=muted>No datasets yet.</p>'}</div>
  <input id=dsname placeholder="Dataset name e.g. photos"><input id=dspool placeholder="Pool">
  <input id=dsquota placeholder="Quota e.g. 500G (optional)">
  <button class=btn onclick="storePlan('create-dataset',{name:$('#dsname').value,pool:$('#dspool').value,quota:$('#dsquota').value})">Preview dataset</button>
  <input id=subname placeholder="Btrfs subvolume name"><input id=submount value="/srv/pool">
  <button class=btn onclick="storePlan('create-subvolume',{name:$('#subname').value,mount:$('#submount').value})">Preview subvolume</button>
  <h3>Shares (SMB / NFS)</h3>
  <div>${d.storage.shares.map(x=>`<span class=chip>${esc(x.kind)}: ${esc(x.name)}</span>`).join('')||'<span class=muted>No shares yet.</span>'}</div>
  <input id=shname placeholder="Share name e.g. Family"><input id=shfolder placeholder="/srv/pool/family" size=30>
  <select id=shkind><option>SMB</option><option>NFS</option></select>
  <button class=btn onclick="storePlan('create-share',{name:$('#shname').value,folder:$('#shfolder').value,share_kind:$('#shkind').value})">Preview share</button>
  <h3>Filesystem manager</h3>
  <input id=fsckpath placeholder="/dev/sda1"><select id=fsckfs><option>ext4</option><option>xfs</option><option>btrfs</option><option>vfat</option><option>exfat</option></select>
  <button class=btn onclick="storePlan('filesystem-check',{path:$('#fsckpath').value,fstype:$('#fsckfs').value})">Read-only check</button></div>
  <div class=card id=sec-snaps><h2>Snapshots</h2>
  <div class=filegrid>${d.storage.snapshots.map(x=>`<div class=filecard>📸 <b>${esc(x.name)}</b><br>
   <span class=muted>used ${esc(x.used)}</span><br>
   <button class=btn onclick="storePlan('rollback',{target:'${esc(x.name)}'})">↩ Roll back…</button></div>`).join('')||'<p class=muted>No snapshots yet — take one before big changes.</p>'}</div></div>
  <div class=card id=sec-queue><h2>Plan queue — review, undo, then apply</h2>
  ${guide('Nothing in the queue has run yet. Remove = undo. Apply runs one plan with a progress bar and log; erasing plans ask for ERASE + serial.')}
  <div id=queuelist>${(d.queue||[]).map(q=>`<div class=card><b>#${q.id} ${esc(q.title)}</b>
   <span class=chip>${esc(q.state)}</span>${q.destructive?'<span class="chip sys">erases data</span>':''}
   ${(q.warnings||[]).map(x=>`<p class=caution>${esc(x)}</p>`).join('')}
   <button class=btn onclick="queueAct('remove',${q.id})">↩ Remove (undo)</button>
   <button class=btn onclick="queueApply(${q.id})">▶ Apply</button></div>`).join('')||'<p class=muted>Queue empty — preview a plan above and add it.</p>'}</div>
  <button class=btn onclick="queueAct('clear',0)">Clear queue</button></div>`}
async function storePlan(action,params){const d=await api('/api/storage/plan','POST',{action,params});
 const el=$('#storeplan');if(el)el.innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:planHtml(d);
 if(d.error)kirraAlert(d.error)}


 if(t=='postinstall'){const c=await api('/api/postinstall');const pre=await api('/api/preinstall');PRECAT=pre;
  m.innerHTML=`${guide('Portable on any PC, no install: debloat/customise/Essential Eight/KirraSecure/KirraWatch on the Windows already running, uninstall apps, Intune hash/enrol. Restore point first, preview, then Apply (UAC once).')}
  <div class=card id=sec-post><h2>⭐ Post-Install — portable, any PC</h2>
  <p class=muted>${esc(c.portable||'')} Config/data beside the portable folder in data\\.</p>
  <p class=muted>${(c.guide||[]).map(esc).join('<br>')}</p>
  <label><input type=checkbox id=postrestore checked> Create restore point first (recommended)</label></div>
  <div id=sec-post-apply>${windowsCustomizeHtml('post',pre)}</div>
  <div class=card id=sec-post-install><h2>⬇ Install allowed apps + patch</h2>
  <p class=muted>Tick allowed apps to install (winget, silent). KirraWatch policy push uses this same allowed list — only ticked apps install, nothing else.</p>
  <div class=gauges>${(c.allowed_apps||[]).map((x,i)=>`<label class=gauge style="text-align:left"><input type=checkbox class=postinstallapp value=${i} ${x.default?'checked':''}> <b>${esc(x.name)}</b><br><small>${esc(x.category)} · ${esc(x.id)}</small></label>`).join('')}</div>
  </div>
  <div class=card id=sec-post-patch><h2>🩹 Patch applications — winget upgrade</h2>
  <p class=muted id=postpatchnote>Checking for app updates (winget upgrade)…</p>
  <input id=postpatchq placeholder="Search updates…" oninput="postPatchFilter()">
  <button class=btn onclick="postPatchAll(true)">Select all</button>
  <button class=btn onclick="postPatchAll(false)">Select none</button>
  <div id=postpatchlist class=gauges></div>
  <label><input type=checkbox id=postpatch> Patch ALL apps now (winget upgrade --all, ignores pick list)</label><br>
  <label><input type=checkbox id=postsched> Schedule automatic patching</label>
  <select id=postschedfreq><option value=weekly>Weekly</option><option value=daily>Daily</option></select>
  <select id=postschedday>${['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map(d=>`<option ${d=='Sunday'?'selected':''}>${d}</option>`).join('')}</select>
  <input type=time id=postschedtime value="03:00">
  <p class=muted>Report: patched / failed-or-current counts in progress log + logs\\patch-report.json/.txt beside the folder; KirraWatch policy push reports the same back.</p></div>
  <div class=card id=sec-post-uninstall><h2>🗑 Uninstall applications</h2>
  <p class=muted id=postappsnote>Detecting installed apps (registry + Store/Appx + winget)…</p>
  <input id=postappq placeholder="Search apps…" oninput="postAppFilter()"> <select id=postappcat onchange="postAppFilter()"><option value="">All categories</option>${(c.categories||[]).map(x=>`<option value=${x.id}>${esc(x.label)}</option>`).join('')}</select>
  <div id=postapps class=gauges></div></div>
  <div class=card id=sec-post-intune><h2>🔑 Intune — enrol this PC / Autopilot hash</h2>
  <p class=muted>${(c.intune_guide||[]).map(esc).join('<br>')}</p>
  <label><input type=radio name=postint value=skip checked> Skip</label>
  <label><input type=radio name=postint value=hash> Capture hardware hash CSV (Autopilot)</label>
  <label><input type=radio name=postint value=enrol> Enrol now (Company Portal + Settings)</label>
  <input id=postgt value=KirraDeploy placeholder="Group Tag"></div>
  <div class=card id=sec-post-watch><h2>📡 KirraWatch agent action / policy push</h2>
  <p class=muted>${esc(c.kirrawatch||'')} Tick KirraWatch + KirraSecure above (optional, ticked by default). Server pushes the same policy; agent reports progress/log.</p></div>
  <div class=card id=sec-post-run><h2>▶ Preview / Apply</h2>
  <button class=btn onclick="postPlan()">👁 Preview plan</button>
  <button class=btn onclick="postScript()">⬇ Download post-install.ps1</button>
  <button class=btn onclick="postApply()">▶ Apply on this PC (admin)</button>
  <div id=postprog></div><pre id=postout></pre></div>`;
  POSTALLOWED=c.allowed_apps||[];const d=await api('/api/postinstall/apps');POSTAPPS=d.apps||[];const pd=await api('/api/postinstall/patchable');POSTPATCH=pd.apps||[];const pn=$('#postpatchnote');if(pn)pn.textContent=pd.note||'';postPatchFilter();
  $('#postappsnote').textContent=d.note||'';postAppFilter();imgBind('post')}
 if(t=='logs'){const d=await api('/api/logs');const bad=d.logs.filter(l=>l.result=='error').length;$('#act').textContent=bad||'';
  const acts={};d.logs.forEach(l=>acts[l.action]=(acts[l.action]||0)+1);
  m.innerHTML=`${guide('Plain-English journal: what happened, what was actioned, by whom, result. Red bars are errors.')}<div class=card id=sec-logs><h2>⭐ Log Viewer — what happened, what was actioned</h2>
  <div class=gauges><div class=gauge><div class=big>${d.logs.length}</div>events</div>
  <div class=gauge><div class="big ${bad?'bad':'good'}">${bad}</div>errors</div>
  <div class=gauge><div class=big>${Object.keys(acts).length}</div>action types</div></div>
  <div class=logchart title="Recent events, red = error">${d.logs.slice(-40).map(l=>`<div class="${l.result=='error'?'err':''}" style="height:${30+((l.action.length*7)%40)}px" title="${esc(l.time)} ${esc(l.action)} ${esc(l.result)}"></div>`).join('')}</div>
  <div>${Object.entries(acts).map(([k,v])=>`<span class=chip>${esc(k)}: ${v}</span>`).join('')}</div>
  ${progBar(d.logs.length?100-bad/d.logs.length*100:100,'healthy events')}<input id=logq placeholder="Filter logs…" oninput="logFilter(this.value)">
  <table id=logtable><tr><th>Time</th><th>Action</th><th>By</th><th>Result</th><th>Detail</th></tr>${d.logs.map(l=>`<tr><td>${esc(l.time)}</td><td>${esc(l.action)}</td><td>${esc(l.actor)}</td><td class="${l.result=='error'?'bad':'good'}">${esc(l.result)}</td><td>${esc(l.detail)}</td></tr>`).join('')}</table></div>`}
 if(t=='integrations')m.innerHTML=`${guide('From KirraNAS everything auto-connects with SSO. Standalone, use the agent token panel below — each Kirra app mints its own token.')}<div class=card id=sec-int><h2>⭐ Integrations — main settings</h2><p>Installed from KirraNAS: auto-connects to <b>This KirraNAS</b> with SSO, no key to paste. Standalone: own login + agent token below.</p>
  <h3>🔑 Agent token panel</h3>
  <label>Agent URL <input id=agenturl readonly size=36 value="${location.origin}"></label>
  <p class=muted>Use the existing token if agents already connect — do not generate a new one unless replacing it. Existing token is stored hashed and cannot be shown again. ⚠ Generating a NEW token stops already-installed agents/SSO using the old token immediately.</p>
  <button class=btn onclick="token()">Generate NEW token</button>
  <span id=tok></span> <button class=btn onclick="tokCopy()">Copy</button><button class=btn onclick="tokHide()">Hide</button>
  <span class=muted id=tokstatus></span>
  <h3>Desktop app - tray icon opens KirraRescue in your browser</h3><div id=dl>Loading downloads...</div>
  <p class=muted>Windows Setup EXE / MSI / Portable ZIP (unzip, Start-KirraRescue.cmd, no install/registry, data beside folder) and Linux .deb. Tray menu: Open, Status, Connect to KirraNAS/Rescue server, Start/Stop local service, Help-About, Exit. Installed from KirraNAS it auto-connects with SSO; standalone uses Rescue own login.</p></div>`;loadDl();
 if(t=='agent')m.innerHTML=`${guide('Agent is optional: host does snapshot/backup. Agent adds in-OS status, freeze and patching.')}<div class=card id=sec-agent><h2>⭐ Agent Actions — main settings</h2><p>Optional OS agent (KirraWatch agent roles) reports status and can freeze apps for consistent backup. Host snapshot/backup works without an agent. Patching + ⭐ Post-Install policy push (debloat/customise/Essential Eight/Intune/uninstall) via KirraWatch agent actions: server sends kind=kirra-postinstall policy, agent runs it, reports progress/log. Real test pending.</p></div>`;
 if(t=='help')m.innerHTML=`${guide('Start at Dashboard, follow the left submenu of each page. Beginner guides explain every tab; Advanced mode (top) shows expert tools.')}<div class=card id=sec-help><h2>⭐ Help</h2><p>1. Check Disks & Health. 2. Image the failing disk first. 3. Browse/extract from the image. 4. Clone to a larger disk, expand, boot-check; source stays as fallback.</p>
  <h3>Help → About</h3><p>KirraRescue v__VER__ · port 8772<br>
  <a style="color:#2ee6a8" href="https://github.com/KirraSyncAU/KirraRescue">Repo</a> ·
  <a style="color:#2ee6a8" href="https://github.com/KirraSyncAU">KirraSyncAU</a> ·
  <a style="color:#2ee6a8" href="https://github.com/KirraSyncAU/KirraRescue/releases">Releases / updates</a> ·
  <a style="color:#2ee6a8" href="https://github.com/KirraSyncAU/KirraRescue/blob/main/CHANGELOG.md">Changelog</a> ·
  <a style="color:#2ee6a8" href="https://github.com/KirraSyncAU/KirraRescue/issues">Report an issue</a><br>
  Concept, founder and project management: <b>Rasel Mahmud</b>. Developers: Ashi and Arizrah. MIT. KirraSyncAU@gmail.com</p>
  <h3>How-to guide (with screenshots)</h3><p><a style="color:#2ee6a8" href="https://github.com/KirraSyncAU/KirraRescue/blob/main/docs/HELP.md">docs/HELP.md — every feature, step by step</a></p><p>${TABS.map(x=>`<button class=btn onclick="show('${x[0]}')">${x[1]}</button>`).join(' ')}</p>
  <button class=btn onclick="copySysInfo()">Copy system info (no secrets)</button></div>`;
 if(t=='settings'){const d=await api('/api/settings');m.innerHTML=`${guide('ACL controls which KirraNAS users may open Rescue via SSO. Empty allow list means all signed-in users.')}<div class=card id=sec-set><h2>⭐ Settings — main settings</h2>
  <p>ACL allow (comma users, empty = all signed-in): <input id=allow value="${esc(d.acl.allow.join(','))}"></p>
  <p>ACL deny: <input id=deny value="${esc(d.acl.deny.join(','))}"></p><button class=btn onclick="saveAcl()">Save ACL</button>
  <p><label><input type=checkbox id=portlock ${d.portable_lock?'checked':''} onchange="portLock(this.checked)"> 🔒 Portable lock — require login even in portable mode (default off: portable opens straight in, local-only 127.0.0.1; installed/NAS always login/SSO)</label></p><p class=muted>Data: /srv/kirra-apps/kirrarescue · Update/uninstall from KirraNAS App Store (keep/remove data choice).</p></div>
  <div class=card id=sec-account><h2>🔑 Account security — password recovery & 2FA</h2>
  <p>Recovery codes left: <b>${d.recovery_codes_left}</b> · 2FA: <b>${d.totp_enabled?'ON':'off'}</b></p>
  <p class=guide>🧭 Forgot-password rescue: recovery/backup code → 2FA code → KirraNAS admin SSO reset → physical console/SSH reset or one-use reset file on USB/share. No backdoor/default password. See Help → Account recovery.</p>
  <input id=curpw type=password placeholder="Current password"><input id=newpw type=password placeholder="New password (change only)">
  <button class=btn onclick="acctAction('change-password')">Change password</button>
  <button class=btn onclick="acctAction('regen-codes')">Regenerate recovery codes</button>
  <button class=btn onclick="acctAction('totp-start')">Set up 2FA (authenticator)</button>
  <input id=totpcode placeholder="2FA code to confirm / disable" inputmode=numeric>
  <button class=btn onclick="acctAction('totp-confirm')">Confirm 2FA</button>
  <button class=btn onclick="acctAction('totp-disable')">Disable 2FA</button></div>`}
}
function sig(ds){return ds.map(d=>d.path+'|'+d.serial+'|'+d.size_bytes).join(',')}
function logFilter(q){q=q.toLowerCase();document.querySelectorAll('#logtable tr').forEach((r,i)=>{if(i)r.style.display=r.textContent.toLowerCase().includes(q)?'':'none'})}
function toast(msg){const t=document.createElement('div');t.textContent=msg;
 t.style.cssText='position:fixed;right:16px;top:16px;background:#2ee6a8;color:#160a2e;padding:12px 16px;border-radius:12px;font-weight:700;z-index:9';
 document.body.appendChild(t);setTimeout(()=>t.remove(),6000)}
let SCANID='';
async function startScan(){const src=$('#rimg').value.trim()||$('#rsrc').value;
 const d=await api('/api/recovery/scan','POST',{source:src,mode:$('#rmode').value,depth:$('#rdepth').value,
 types:$('#rtypes').value.split(',').map(x=>x.trim()).filter(Boolean),dest:$('#rdest').value.trim()});
 if(d.error)return kirraAlert(d.error);SCANID=d.id;pollScan()}
async function listScans(){const d=await api('/api/recovery/scans');const el=$('#rscan');if(!el)return;
 if(d.scans.length&&!SCANID)SCANID=d.scans[d.scans.length-1].id;
 if(SCANID)pollScan()}
async function scanAct(a){const d=await api('/api/recovery/'+a,'POST',{id:SCANID});if(d.error)kirraAlert(d.error);pollScan()}
async function pollScan(){if(cur!='recovery'||!SCANID)return;const d=await api('/api/recovery/scan?id='+SCANID+'&q='+encodeURIComponent(($('#rq')||{}).value||''));
 const el=$('#rscan');if(!el)return;
 el.innerHTML=`<p><b>${esc(d.status)}</b> ${esc(d.mode)}/${esc(d.depth)} ${esc(d.source)} — ${d.progress}% · ${Math.round(d.speed_bps/1e6*10)/10} MB/s · ETA ${d.eta_seconds==null?'—':d.eta_seconds+'s'} · found ${d.found_count} ${esc(JSON.stringify(d.by_type))}</p>
 ${progBar(d.progress,Math.round(d.speed_bps/1e6*10)/10+' MB/s · ETA '+(d.eta_seconds==null?'—':d.eta_seconds+'s'))}
 <div>${Object.entries(d.by_type||{}).map(([k,v])=>`<span class=chip>${esc(k)}: ${v}</span>`).join('')}</div>
 <button class=btn onclick="scanAct('pause')">Pause</button><button class=btn onclick="scanAct('resume')">Resume</button><button class=btn onclick="scanAct('stop')">Stop</button>
 <a style="color:#2ee6a8" href="/api/recovery/export?id=${SCANID}">Export scan session</a>
 <p class=muted>${esc(d.note||'')}</p>
 ${d.partitions.length?'<h3>Lost partition candidates (no table write in v1 — backup first, typed confirmation required later)</h3><table><tr><th>Offset</th><th>Type</th><th>Preview</th><th>State</th><th></th></tr>'+d.partitions.map((pp,i)=>`<tr><td>${esc(pp.offset_human)}</td><td>${esc(pp.fstype)}</td><td>${esc(pp.preview)}</td><td>${esc(pp.state)}</td><td><button class=btn onclick="partState(${i},'reserved')">Reserve</button><button class=btn onclick="partState(${i},'ignored')">Ignore</button></td></tr>`).join('')+'</table>':''}`;
 $('#rresults').innerHTML=`<h3>Results (live)</h3><input id=rq placeholder="filter name/type" oninput="pollScan()">
 <button class=btn onclick="recoverSel()">Recover selected</button><button class=btn onclick="recoverSel(1)">Recover all</button>
 <table><tr><th></th><th>File</th><th>Type</th><th>Size</th><th>Confidence</th><th>SHA-256</th><th>Preview</th></tr>
 ${(d.found||[]).map(x=>`<tr><td><input type=checkbox class=rsel value="${x.id}"></td><td>${esc(x.name)}</td><td>${esc(x.category)}/${esc(x.ext)}</td><td>${x.size}</td><td>${esc(x.confidence)}</td><td class=muted>${esc(x.sha256.slice(0,12))}…</td><td><a style="color:#2ee6a8" target=_blank href="/api/recovery/preview?id=${SCANID}&file=${x.id}">Preview</a></td></tr>`).join('')}</table>`;
 if(d.status=='running')setTimeout(pollScan,1500)}
async function partState(i,st){await api('/api/recovery/partition-state','POST',{id:SCANID,index:i,state:st});pollScan()}
async function recoverSel(all){const ids=all?null:[...document.querySelectorAll('.rsel:checked')].map(x=>+x.value);
 const d=await api('/api/recovery/recover','POST',{id:SCANID,ids,dest:$('#rdest').value.trim()});
 kirraAlert(d.error||('Recovered '+d.recovered+' file(s). Report: kirrarescue-recovery-report.txt in destination'));pollScan()}
let POLLING=false;async function pollDisks(){if(POLLING||document.hidden||(cur!='disks'&&cur!='dashboard'))return;POLLING=true;try{await pollDisksInner()}finally{POLLING=false}}
async function pollDisksInner(){
 const d=await api('/api/disks?expert='+(EXPERT?1:0));if(d.error||!d.disks)return;
 (d.added||[]).forEach(x=>toast((x.usb?'USB disk detected: ':'Disk detected: ')+x.model+' '+x.serial+' '+x.size_human));
 (d.removed||[]).forEach(x=>toast('Disk removed: '+x.model+' '+x.serial));
 (d.kirraboot||[]).forEach(k=>toast(k.message));
 if(sig(d.disks)!=DISKSIG&&cur=='disks'){DISKS=d.disks;DISKSIG=sig(d.disks);const el=$('#dtable');if(el)el.innerHTML=diskTable(d.disks)}}
setInterval(pollDisks,5000);
const PCOL=['#2ee6a8','#f2b63c','#7cc7ff','#ff9de2','#b8f26d','#ffa26d','#c9b8f5','#6de2e2'];
function partBar(d){const tot=d.size_bytes||d.partitions.reduce((a,p)=>a+(p.size_bytes||0),0)||1;
 const segs=d.partitions.map((p,i)=>{const w=Math.max(1,(p.size_bytes||0)/tot*100);
  return `<button title="Click: ${esc(p.path)} ${esc(p.size_human)} ${esc(p.fstype||'no filesystem')}${p.mountpoints.length?' mounted '+esc(p.mountpoints.join(',')):''}" style="width:${w}%;background:${PCOL[i%PCOL.length]}" onclick="event.stopPropagation();partMenu('${esc(d.path)}','${esc(p.path)}')">${w>9?esc(p.fstype||p.path):''}</button>`}).join('');
 const used=Math.min(100,Math.round(d.partitions.reduce((a,p)=>a+(p.size_bytes||0),0)/tot*100));
 return {bar:`<div class=partbar>${segs||'<div style="width:100%;background:#4a2a8a;color:#fff">No partitions</div>'}</div>`,used}}
function diskTable(ds){if(!ds.length)return '<p class=muted>No disks detected on this host yet. Attach a disk (internal or USB) and press Rescan.</p>';
 return `<div class=grid id=sec-disks-grid>${ds.map(d=>{const pb=partBar(d);
  const icon=d.usb?'🔌':(String(d.media).includes('SSD')||String(d.interface).includes('NVMe')?'⚡':'💽');
  return `<div class=diskcard draggable=true data-disk="${esc(d.path)}" ondragstart="dragDisk(event,'${esc(d.path)}')" onclick="selectDisk('${esc(d.path)}')" title="Click for actions · drag to a target box"><div class=diskhead><div class=diskicon>${icon}</div>
  <div style="flex:1;min-width:0"><b>${esc(d.model||'Unknown model')}</b><br>
  <span class=muted>Serial: ${esc(d.serial||'no serial reported')}</span><br>
  <span class=muted>${esc(d.path)} · ${esc(d.interface||'—')} · ${esc(d.media)}</span></div>
  <div class=donut style="background:conic-gradient(#2ee6a8 ${pb.used}%,#1b0f33 0)"><b>${esc(d.size_human)}</b></div></div>
  <div>${d.badges.map(b=>`<span class="chip ${b=='USB'||b=='Removable'?'usb':b=='System'?'sys':b=='Pool'?'pool':''}">${esc(b)}</span>`).join('')}
  <span class=chip>${esc(d.media)}</span><span class=chip>${esc(d.size_human)}</span></div>
  ${d.protection?`<p class=caution>⚠ ${esc(d.protection)}</p>`:''}
  ${pb.bar}<div class=muted>Partitions use ${pb.used}% of the disk — click a colour segment for expand/resize/format options.</div><div class=legend>${d.partitions.map((p,i)=>`<i style="background:${PCOL[i%PCOL.length]}"></i>${esc(p.path)} ${esc(p.size_human)} ${esc(p.fstype||'no filesystem')}${p.label?' · '+esc(p.label):''}${p.mountpoints.length?' → '+esc(p.mountpoints.join(',')):''}`).join('')||'No partitions'}</div>
  <p><span class="smart-${esc(d.name)}"><button class=btn onclick="smart('${esc(d.name)}',this)">♥ Check SMART health</button></span>
  <button class=btn onclick="surface('${esc(d.path)}')">Surface scan</button>
  ${d.partitions.filter(p=>p.mountpoints.length).map(p=>`<button class=btn data-m="${esc(p.mountpoints[0])}" onclick="browseMount(this.dataset.m)">📁 Browse ${esc(p.mountpoints[0])}</button>`).join('')}</p>
  </div>`}).join('')}</div>`}
async function surface(path){const d=await api('/api/job','POST',{kind:'surface',source:path});kirraAlert(d.error||'Read-only surface scan started — see Image & Clone jobs / Log Viewer')}

let PRECAT=null,ISOBROWSEMODE='iso',ISOCURPATH='';
function tickHtml(prefix,group,item){return `<label class=togglecard><input type=checkbox class="${prefix}tick-${group}" data-rec="${item.recommended?1:0}" value="${esc(item.id)}" ${item.recommended?'checked':''} onchange="customCount()"> ${esc(item.name)} ${item.recommended?'<span class=chip>recommended</span>':''}</label>`}
function pickBtns(){return `<p><button class=btn onclick="customPick(this,'recommended')">⭐ Recommended</button> <button class=btn onclick="customPick(this,'all')">All</button> <button class=btn onclick="customPick(this,'none')">None</button> <span class=chip data-count>0 selected</span></p>`}
function customPick(btn,mode){const card=btn.closest('.card');card.querySelectorAll('input[type=checkbox][data-rec]').forEach(x=>{x.checked=mode=='all'||(mode=='recommended'&&x.dataset.rec=='1')});customCount()}
function customCount(){document.querySelectorAll('[data-count]').forEach(sp=>{const card=sp.closest('.card');if(card)sp.textContent=card.querySelectorAll('input[type=checkbox][data-rec]:checked').length+' selected'});
 const p=document.querySelector('#p-custom-summary');if(p){const d=debloatSelection('p'),c=customizeSelection('p');
  const im=imgState();const imgTxt=im.same_image&&im.slots.wallpaper&&im.slots.wallpaper.set?'same wallpaper+lock image':['wallpaper','lockscreen'].map(k=>k+' '+((im.slots[k]||{}).set?'✓':'—')).join(', ');
  p.textContent='Summary: Debloat '+(d.enabled?(d.apps.length+d.capabilities.length)+' apps/capabilities, '+d.privacy.length+' privacy/AI, '+d.services.length+' services':'OFF')+' · Customise '+Object.values(c).filter(Array.isArray).reduce((a,x)=>a+x.length,0)+' settings · Region '+c.locale+' / '+c.timezone+' · 🖼 '+imgTxt}}
function groupTicks(prefix,c,gid){const g=c.debloat.groups.find(x=>x.id==gid);return g?'<div class=togglegrid>'+g.items.map(i=>tickHtml(prefix,gid,i)).join('')+'</div>':''}
function sectionTicks(prefix,c,sid){const s=c.customize.sections.find(x=>x.id==sid);return s?'<div class=togglegrid>'+s.items.map(i=>tickHtml(prefix,sid,i)).join('')+'</div>':''}
function windowsCustomizeHtml(prefix,c){const P=prefix=='p'?'pre':prefix=='o'?'oem':'win';
 return `<div class=card id=sec-${P}-debloat style="border:2px solid #f2b63c"><h2>⭐ Debloat — remove built-in apps &amp; capabilities</h2>
 ${guide('Prominent step: recommended removals are ticked. Untick anything you use — removed apps can be reinstalled from Microsoft Store. Applied at first boot (autounattend first-logon runs first-boot.ps1 including debloat; debloat.ps1 ships in bundle/custom ISO).')}
 <label><input type=checkbox id=${prefix}deb-on checked onchange="customCount()"> <b>Debloat ON</b> (untick = Windows installs as-is)</label>${pickBtns()}
 <div class=grid><div class=diskcard><h3>Built-in apps to remove</h3>${groupTicks(prefix,c,'apps')}</div>
 <div class=diskcard><h3>Windows capabilities to remove</h3>${groupTicks(prefix,c,'capabilities')}</div></div></div>
 <div class=card id=sec-${P}-privacy><h2>🔒 Privacy / AI</h2>${guide('Copilot, Recall, advertising ID, telemetry, widgets, web search and consumer suggestions — recommended privacy ticks on.')}${pickBtns()}${groupTicks(prefix,c,'privacy')}</div>
 <div class=card id=sec-${P}-optimize><h2>⚡ Optimize — Performance / Power / Update</h2>${guide('Services to disable/set manual, power plan, USB suspend, Windows Update deferral and Delivery Optimization.')}${pickBtns()}
 <div class=grid><div class=diskcard><h3>Services</h3>${groupTicks(prefix,c,'services')}</div>
 <div class=diskcard><h3>Performance / Power / Update</h3>${sectionTicks(prefix,c,'optimize')}</div></div></div>
 <div class=card id=sec-${P}-appearance><h2>🎨 Customize — Theme / Taskbar / Start / Explorer / Wallpaper-Lock-Logon</h2>${guide('Theme, taskbar, Start, Explorer, wallpaper, lock screen and logon settings. Wallpaper + lock/logon images: browse/drag-drop in the visual slots below — validated, centre-cropped/resized to 1920x1080 JPG (also PNG), stored in KirraPreInstall/assets, OEM backgrounds + lock registry policy at first boot.')}${pickBtns()}${sectionTicks(prefix,c,'appearance')}${imageSlotsHtml(prefix,c)}</div>
 <div class=card id=sec-${P}-region><h2>🌏 Region / Locale</h2>${guide('Locale, timezone and keyboard go into autounattend.xml; format ticks apply at first boot.')}
 <label>Locale <select id=${prefix}locale>${c.customize.locales.map(x=>`<option ${x=='en-AU'?'selected':''}>${x}</option>`).join('')}</select></label>
 <label>Timezone <select id=${prefix}timezone>${c.customize.timezones.map(x=>`<option>${esc(x)}</option>`).join('')}</select></label>
 <label>Keyboard <select id=${prefix}keyboard>${c.customize.locales.map(x=>`<option ${x=='en-AU'?'selected':''}>${x}</option>`).join('')}</select></label>${pickBtns()}${sectionTicks(prefix,c,'region')}</div>
 <div class=card id=sec-${P}-accounts><h2>👤 Accounts / OOBE — local admin</h2><div class=guide>🧭 <b>Local admin password — where/when:</b> set username + temporary password HERE, before Windows installs. Sign in with it at <b>first login</b>; <b>must change at first login is ON by default</b>, so Windows asks for a new password then. Password is <b>never stored</b> in the profile, log or share — it only goes into autounattend.xml at Generate/Build time, so keep that USB/ISO private and clear the field after. Leave blank = OOBE asks / no password set.</div>
 <label>Local admin username <input id=${prefix}localacct placeholder="e.g. kirraadmin" autocomplete=username></label>
 <label>Temporary password <input id=${prefix}localpw type=password autocomplete=new-password placeholder="masked — set here, before install"></label>
 <label>Confirm password <input id=${prefix}localpw2 type=password autocomplete=new-password placeholder="repeat password"></label>
 <button class=btn type=button onclick="genAdminPw('${prefix}localpw','${prefix}localpw2')">🎲 Generate temporary password</button>
 <button class=btn type=button onclick="toggleAdminPw('${prefix}localpw','${prefix}localpw2')">👁 Show / hide</button>
 <label class=chip><input type=checkbox id=${prefix}mustchange checked> <b>Must change password at first login</b> (default ON)</label>
 ${pickBtns()}${sectionTicks(prefix,c,'accounts')}</div>
 <div class=card id=sec-${P}-apps><h2>📦 Apps / WinGet — first-boot apps</h2>${guide('Installed at first boot via winget with progress/log/retry. Offline at first boot = logged and skipped, never blocks setup.')}
 ${c.packs.map(pk=>`<label><input type=checkbox class=${prefix}pack value=${pk.id}> ${esc(pk.label)} pack</label> `).join('')}
 <div class=togglegrid>${c.apps.map(a=>`<label class=togglecard><input type=checkbox class=${prefix}app value="${a.id}" ${a.default?'checked':''}> ${esc(a.name)} <span class=muted>${a.id}</span></label>`).join('')}</div>${kirraAppsHtml(prefix,c)}</div>
 <div class=card id=sec-${P}-drivers><h2>🧩 Drivers — collect, drag-drop, automate</h2>${guide('Collect drivers from the brand website for the exact model/serial (HP/Dell/Lenovo/Acer/ASUS/MSI/Surface/Samsung links below), prefer the full driver pack CAB/ZIP/MSI. Drag-drop folder/zip, browse server/NAS or this computer, or fetch network/rclone. Expected .inf + .sys + .cat per device, plus .exe/.msi/.cab installers. After installation: first-boot pnputil + installers, Windows Update drivers, brand support agent + winget, missing-driver report. ISO DISM injection commands ship in the bundle; without DISM/wimlib drivers are folder + pnputil, stated plainly. Vendor drivers are never bundled.')}
 ${pickBtns()}${sectionTicks(prefix,c,'drivers')}${driversHtml(prefix,c)}</div>
 <div class=card id=sec-${P}-branding><h2>🏷 Branding</h2>${guide('OEM info lands in autounattend.xml specialize pass and Settings; KirraBranding files ship in bundle/custom ISO.')}
 <label>OEM manufacturer <input id=${prefix}oemname value="KirraSyncAU"></label>
 <label>OEM model <input id=${prefix}oemmodel placeholder="optional"></label>
 <label>Support URL <input id=${prefix}oemurl value="https://github.com/KirraSyncAU" size=38></label>
 <label>Support email <input id=${prefix}oememail value="KirraSyncAU@gmail.com"></label>
 <label>Support phone <input id=${prefix}oemphone placeholder="optional"></label>
 <div class=dropzone ondragover="event.preventDefault()" ondrop="event.preventDefault();imgUpload('${prefix}','oemlogo',event.dataTransfer.files[0])"><b>OEM logo</b> — drag &amp; drop or browse any image, auto square 256×256 BMP<br><input type=file accept="image/*" onchange="imgUpload('${prefix}','oemlogo',this.files[0])">${(imgState().oemlogo||{}).set?'<br>✓ oem-logo.bmp stored':''}</div>${pickBtns()}${sectionTicks(prefix,c,'branding')}</div>
 <div class=card id=sec-${P}-essential8 style="border:2px solid #2ee6a8"><h2>🛡 Essential Eight — suggest + apply ML1/ML2/ML3</h2>${essential8Html(prefix,c)}</div>
 <div class=card id=sec-${P}-kirrasecure style="border:2px solid #f2b63c"><h2>🧱 KirraSecure Firewall — Windows Firewall + DNS filtering / ad blocker</h2>${kirraSecureHtml(prefix,c)}</div>`}
function tickVals(prefix,group){return [...document.querySelectorAll('.'+prefix+'tick-'+group+':checked')].map(x=>x.value)}
function debloatSelection(prefix){const on=document.querySelector('#'+prefix+'deb-on');
 return {enabled:on?on.checked:true,apps:tickVals(prefix,'apps'),capabilities:tickVals(prefix,'capabilities'),
 privacy:tickVals(prefix,'privacy'),services:tickVals(prefix,'services')}}
function customizeSelection(prefix){const v=id=>{const e=document.querySelector('#'+prefix+id);return e?e.value:''};
 return {optimize:tickVals(prefix,'optimize'),appearance:tickVals(prefix,'appearance'),
 region:tickVals(prefix,'region'),accounts:tickVals(prefix,'accounts'),
 drivers:tickVals(prefix,'drivers'),branding:tickVals(prefix,'branding'),
 locale:v('locale')||'en-AU',timezone:v('timezone'),keyboard:v('keyboard'),
 local_account:v('localacct'),must_change_first_login:(()=>{const e=document.querySelector('#'+prefix+'mustchange');return e?e.checked:true})(),oem_manufacturer:v('oemname'),
 oem_model:v('oemmodel'),oem_support_url:v('oemurl'),oem_support_email:v('oememail'),oem_support_phone:v('oemphone'),screensaver:screensaverSelection(prefix)}}
function saveCustomize(prefix){localStorage.setItem('kirraCustomize',JSON.stringify({debloat:debloatSelection(prefix),customize:customizeSelection(prefix)}));toast('Customisation choices saved for Pre-Install')}
function applySavedCustomize(prefix){try{const s=JSON.parse(localStorage.getItem('kirraCustomize')||'null');if(!s)return;
 const setTicks=(group,vals)=>document.querySelectorAll('.'+prefix+'tick-'+group).forEach(x=>x.checked=(vals||[]).includes(x.value));
 ['apps','capabilities','privacy','services'].forEach(g=>setTicks(g,s.debloat[g]));
 const on=document.querySelector('#'+prefix+'deb-on');if(on)on.checked=s.debloat.enabled!==false;
 ['optimize','appearance','region','accounts','drivers','branding'].forEach(g=>setTicks(g,s.customize[g]));
 const setV=(id,val)=>{const e=document.querySelector('#'+prefix+id);if(e&&val)e.value=val};
 setV('locale',s.customize.locale);setV('timezone',s.customize.timezone);setV('keyboard',s.customize.keyboard);
 setV('localacct',s.customize.local_account);setV('oemname',s.customize.oem_manufacturer);
 setV('oemmodel',s.customize.oem_model);setV('oemurl',s.customize.oem_support_url);setV('oememail',s.customize.oem_support_email);setV('oemphone',s.customize.oem_support_phone)}catch(e){}}
async function downloadScript(kind,prefix){const body=kind=='debloat'?{action:'debloat-script',debloat:debloatSelection(prefix)}:{action:'customize-script',customize:customizeSelection(prefix)};
 const r=await api('/api/preinstall','POST',body);if(r.error)return kirraAlert(r.error);
 const a=document.createElement('a');a.href='data:text/plain;charset=utf-8,'+encodeURIComponent(r.script);
 a.download=kind+'.ps1';a.click();toast(kind+'.ps1 downloaded — '+(r.debloat?r.debloat.summary:r.customize.summary))}

let PREIMAGES=null;
function imgState(){return PREIMAGES||{slots:{},same_image:false,pillow:{message:''}}}
function imgRemoteOptions(c){return ((c&&c.remotes)||[]).map(r=>`<option value="${esc(r.name)}">${esc(r.name)} (${esc(r.category)} · ${esc(r.label)})</option>`).join('')}
function imageSlotsHtml(prefix,c){if(c&&c.images)PREIMAGES=c.images;const im=imgState();
 return `<div id=${prefix}img-wrap><div id=sec-${prefix=='p'?'pre':prefix=='o'?'oem':'win'}-images>
 <h3>🖼 Wallpaper / Lock / Logon images — browse &amp; drag-drop</h3>
 ${guide('Separate desktop wallpaper and lock/logon slots — or use the same image for both. Browse server/NAS, pick or drag-drop from this computer (the PC accessing the browser), or fetch a network/rclone path. Preview shows the stored image. Every image is validated (format/size) and auto centre-cropped + resized to <b>1920x1080 JPG (also PNG)</b> in <b>KirraPreInstall/assets/wallpaper.jpg</b> + <b>lockscreen.jpg</b>. Custom ISO/bundle adds OEM backgrounds <b>C:&#92;Windows&#92;Web&#92;Wallpaper&#92;Kirra</b> and <b>C:&#92;Windows&#92;System32&#92;oobe&#92;info&#92;backgrounds&#92;backgroundDefault.jpg</b>; first-boot sets the desktop wallpaper + lock-screen registry policy.')}
 <p class=muted>${esc((im.pillow||{}).message||'')}</p>
 <label class=chip><input type=checkbox id=${prefix}img-same ${im.same_image?'checked':''} onchange="imgSameToggle('${prefix}')"> <b>Use same image for wallpaper + lock/logon</b></label>
 <div class=grid>${['wallpaper','lockscreen'].map(slot=>imgSlotHtml(prefix,slot,imgRemoteOptions(c))).join('')}${screensaverHtml(prefix,c)}${userIconHtml(prefix,c)}</div></div></div>`}
function imgSlotHtml(prefix,slot,remotes){const s=(imgState().slots||{})[slot]||{};const src=s.source||{};
 const preview=s.set?`<img alt="${esc(s.label||slot)} preview 1920x1080" src="/api/preinstall/image?slot=${slot}&fmt=${s.files&&s.files.jpg?'jpg':'png'}&t=${s.updated||0}" style="width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:10px;border:1px solid var(--border)">`
 :`<div style="aspect-ratio:16/9;display:flex;align-items:center;justify-content:center;text-align:center;border:2px dashed var(--border);border-radius:10px" class=muted>🖼 No ${slot=='wallpaper'?'wallpaper':'lock/logon'} image yet<br>1920x1080 preview appears here</div>`;
 return `<div class=diskcard id=${prefix}img-${slot}><h3>${slot=='wallpaper'?'🖥 Desktop wallpaper':'🔒 Lock screen / logon'}</h3>
 <div id=${prefix}img-preview-${slot}>${preview}</div>
 <p class=muted>${s.set?`✓ Stored 1920x1080 JPG+PNG · ${esc(src.name||'image')}${src.width?' '+esc(src.width)+'x'+esc(src.height):''} · ${esc(s.origin||'')} · KirraPreInstall/assets/${slot}.jpg`:'Not set — Windows default stays.'}${(s.warnings||[]).map(w=>'<br>⚠ '+esc(w)).join('')}</p>
 <div id=${prefix}img-drop-${slot} style="border:2px dashed #f2b63c;border-radius:12px;padding:14px;text-align:center;margin:8px 0"><b>Drag &amp; drop ${slot} image here</b><br><span class=muted>from this computer — JPG/PNG/WebP/BMP/GIF, max 25 MB</span></div>
 <div id=${prefix}img-prog-${slot}></div>
 <p><button class=btn onclick="imgBrowse('${prefix}','${slot}','')">🗄 Browse server/NAS…</button>
 <label class=btn style="display:inline-block;cursor:pointer">💻 This computer…<input type=file id=${prefix}img-file-${slot} accept=".jpg,.jpeg,.png,.webp,.bmp,.gif,image/*" style="display:none"></label>
 ${s.set?`<button class=btn onclick="imgClear('${prefix}','${slot}')">✖ Clear</button>`:''}</p>
 <div id=${prefix}img-browse-${slot}></div>
 <h4>🌐 Network / rclone path</h4>
 <select id=${prefix}img-remote-${slot}>${remotes||'<option value="">No remotes yet — add in Browse sources</option>'}</select>
 <input id=${prefix}img-remotepath-${slot} placeholder="Remote folder or image path e.g. images/wallpaper.jpg" size=30>
 <button class=btn onclick="imgRemoteBrowse('${prefix}','${slot}')">Browse remote</button>
 <button class=btn onclick="imgRemotePick('${prefix}','${slot}',document.querySelector('#${prefix}img-remotepath-${slot}').value)">⬇ Fetch image</button>
 <div id=${prefix}img-remotelist-${slot}></div></div>`}
function imgBind(prefix){['wallpaper','lockscreen','screensaver','usericon'].forEach(slot=>{
 const f=document.querySelector('#'+prefix+'img-file-'+slot);
 if(f)f.onchange=e=>{if(e.target.files[0])imgUpload(prefix,slot,e.target.files[0])};
 const dz=document.querySelector('#'+prefix+'img-drop-'+slot);
 if(dz){dz.ondragover=e=>{e.preventDefault();dz.style.background='#3b1d73'};
  dz.ondragleave=()=>dz.style.background='';
  dz.ondrop=e=>{e.preventDefault();dz.style.background='';if(e.dataTransfer.files[0])imgUpload(prefix,slot,e.dataTransfer.files[0])}}})}
function imgProg(prefix,slot,pct,label){const el=document.querySelector('#'+prefix+'img-prog-'+slot);if(el)el.innerHTML=progBar(pct,label)}
function imgRefresh(prefix,status){if(status)PREIMAGES=status;const wrap=document.querySelector('#'+prefix+'img-wrap');
 if(wrap&&PRECAT){wrap.outerHTML=imageSlotsHtml(prefix,PRECAT);imgBind(prefix)}customCount()}
function imgSameVal(prefix){const e=document.querySelector('#'+prefix+'img-same');return e?e.checked:!!imgState().same_image}
function imgUpload(prefix,slot,file){const okExt=slot=='screensaver'?/\\.scr$/i:/\\.(jpg|jpeg|png|webp|bmp|gif)$/i;
 if(!okExt.test(file.name)){kirraAlert(file.name+(slot=='screensaver'?': pick a .scr screensaver file':': pick a JPG, PNG, WebP, BMP or GIF image'));return}
 if(file.size>(slot=='screensaver'?50:25)*1048576){kirraAlert(file.name+' is over '+(slot=='screensaver'?'50':'25')+' MB — export a smaller copy (1920x1080 JPG is plenty)');return}
 const xhr=new XMLHttpRequest();
 xhr.open('POST','/api/preinstall/image-upload?slot='+slot+'&name='+encodeURIComponent(file.name)+'&same='+(imgSameVal(prefix)?'1':'0'));
 xhr.upload.onprogress=e=>{if(e.lengthComputable)imgProg(prefix,slot,Math.round(e.loaded/e.total*70),'Uploading '+file.name+' from this computer…')};
 xhr.onload=()=>{let d={};try{d=JSON.parse(xhr.responseText)}catch(e){}
  if(d.error){imgProg(prefix,slot,100,'⚠ '+d.error);kirraAlert(d.error);return}
  imgProg(prefix,slot,100,'✓ Centre-cropped/resized 1920x1080 JPG+PNG stored');
  toast((slot=='wallpaper'?'Wallpaper':'Lock/logon')+' image stored 1920x1080');imgRefresh(prefix,d.images)};
 xhr.onerror=()=>{imgProg(prefix,slot,100,'⚠ Upload failed');kirraAlert('Image upload failed: '+file.name)};
 imgProg(prefix,slot,1,'Uploading '+file.name+'… then validate + centre-crop/resize 1920x1080 on server');xhr.send(file)}
async function imgBrowse(prefix,slot,path){const d=await api('/api/preinstall','POST',{action:'image-browse',path:path||''});
 const el=document.querySelector('#'+prefix+'img-browse-'+slot);if(!el)return;
 if(d.error){el.innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 el.innerHTML=`<p class=muted>Browse server / NAS for ${slot} image: <b>${esc(d.path||'safe roots')}</b>
 ${d.parent?`<button class=btn data-path="${esc(d.parent)}" onclick="imgBrowse('${prefix}','${slot}',this.dataset.path)">⬆ Parent</button>`:''}</p>
 <div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'🖼'}</div><b>${esc(i.name)}</b><br>
 <span class=muted>${i.dir?'folder':esc(i.size_human)+' · '+esc(i.modified||'')}</span><br><span class=muted>${esc(i.path)}</span><br>
 ${i.dir?`<button class=btn data-path="${esc(i.path)}" onclick="imgBrowse('${prefix}','${slot}',this.dataset.path)">Open</button>`
 :`<button class=btn data-path="${esc(i.path)}" onclick="imgFromPath('${prefix}','${slot}',this.dataset.path)">✔ Use this image</button>`}</div>`).join('')||'<p class=muted>No folders/images here.</p>'}</div>`}
async function imgFromPath(prefix,slot,path){imgProg(prefix,slot,20,'Reading image from server/NAS…');
 const d=await api('/api/preinstall','POST',{action:'image-from-path',slot:slot,path:path,same:imgSameVal(prefix)});
 if(d.error){imgProg(prefix,slot,100,'⚠ '+d.error);kirraAlert(d.error);return}
 imgProg(prefix,slot,100,'✓ Centre-cropped/resized 1920x1080 JPG+PNG stored');toast('Image stored 1920x1080');imgRefresh(prefix,d.images)}
async function imgRemoteBrowse(prefix,slot){const remote=document.querySelector('#'+prefix+'img-remote-'+slot).value;
 if(!remote)return kirraAlert('Add a network/cloud remote in Browse sources first');
 const d=await api('/api/browse/remote/list','POST',{name:remote,path:document.querySelector('#'+prefix+'img-remotepath-'+slot).value||''});
 const el=document.querySelector('#'+prefix+'img-remotelist-'+slot);
 el.innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:`<div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'🖼'}</div><b>${esc(i.name)}</b><br><span class=muted>${i.dir?'folder':Math.round(i.size/1024)+' KB'}</span><br>
 ${i.dir?`<button class=btn data-rp="${esc(i.rel)}" onclick="document.querySelector('#${prefix}img-remotepath-${slot}').value=this.dataset.rp;imgRemoteBrowse('${prefix}','${slot}')">Open</button>`
 :(/\\.(jpg|jpeg|png|webp|bmp|gif)$/i.test(i.name)?`<button class=btn data-rp="${esc(i.rel)}" onclick="imgRemotePick('${prefix}','${slot}',this.dataset.rp)">⬇ Fetch + use image</button>`:'<span class=muted>not an image</span>')}</div>`).join('')}</div>`}
async function imgRemotePick(prefix,slot,rel){const remote=document.querySelector('#'+prefix+'img-remote-'+slot).value;
 if(!remote)return kirraAlert('Add a network/cloud remote in Browse sources first');
 if(!rel)return kirraAlert('Browse the remote or type the image path first');
 imgProg(prefix,slot,20,'Fetching image from '+remote+' (rclone)…');
 const d=await api('/api/preinstall','POST',{action:'image-from-remote',slot:slot,remote:remote,path:rel,same:imgSameVal(prefix)});
 if(d.error){imgProg(prefix,slot,100,'⚠ '+d.error);kirraAlert(d.error);return}
 imgProg(prefix,slot,100,'✓ Centre-cropped/resized 1920x1080 JPG+PNG stored');toast('Image stored 1920x1080');imgRefresh(prefix,d.images)}
async function imgClear(prefix,slot){const d=await api('/api/preinstall','POST',{action:'image-clear',slot:slot});
 if(d.error)return kirraAlert(d.error);toast('Image cleared');imgRefresh(prefix,d.images)}
async function imgSameToggle(prefix){const same=imgSameVal(prefix);
 const d=await api('/api/preinstall','POST',{action:'image-same',same:same});
 if(d.error)return kirraAlert(d.error);
 toast(same?'Same image for wallpaper + lock/logon':'Separate wallpaper and lock/logon images');
 imgRefresh(prefix,d.images)}
function imagesSelection(prefix){const im=imgState();const slot=k=>{const s=(im.slots||{})[k]||{};
  return {set:!!s.set,source:s.source||{},origin:s.origin||''}};
 return {same_image:imgSameVal(prefix),wallpaper:slot('wallpaper'),lockscreen:slot('lockscreen'),
 screensaver:screensaverSelection(prefix),usericon:{set:!!(im.usericon||{}).set}}}

let PREDRIVERS=null,PREKIRRA=null;
function drvState(){return PREDRIVERS||{set:false,files:[],counts:{},warnings:[],brands:[],guide:[],summary:''}}
function driversHtml(prefix,c){if(c&&c.drivers)PREDRIVERS=c.drivers;const d=drvState();
 const remotes=imgRemoteOptions(c);
 return `<div id=${prefix}drv-wrap><h3>🧩 Driver pack — drag-drop folder / zip</h3>
 ${guide((d.guide||[]).map(esc).join('<br>'))}
 <p>${(d.brands||[]).map(b=>`<a class=chip href="${esc(b.url)}" target=_blank rel=noopener title="${esc(b.tip)}">🌐 ${esc(b.name)}</a>`).join(' ')}</p>
 <div class=gauges><div class=gauge><div class=big>${d.file_count||0}</div>driver files</div>
 <div class=gauge><div class=big>${d.inf_count||0}</div>.inf drivers</div>
 <div class=gauge><div class=big>${d.installers||0}</div>.exe/.msi/.cab installers</div>
 <div class=gauge><div class=big>${esc(d.total_mb||0)} MB</div>in KirraDrivers</div></div>
 <p class=muted>${esc(d.summary||'')}${(d.warnings||[]).map(w=>'<br>⚠ '+esc(w)).join('')}</p>
 <div id=${prefix}drv-drop style="border:2px dashed #f2b63c;border-radius:14px;padding:20px;text-align:center;margin:10px 0"><b>Drag &amp; drop driver folder or .zip here</b><br><span class=muted>from this computer — .inf/.sys/.cat + .exe/.msi/.cab/.zip, upload progress below</span></div>
 <div id=${prefix}drv-prog></div>
 <p><button class=btn onclick="drvBrowse('${prefix}','')">🗄 Browse server/NAS…</button>
 <label class=btn style="display:inline-block;cursor:pointer">💻 This computer files/zip…<input type=file id=${prefix}drv-files multiple accept=".inf,.sys,.cat,.exe,.msi,.cab,.zip,.dll" style="display:none"></label>
 <label class=btn style="display:inline-block;cursor:pointer">📁 This computer folder…<input type=file id=${prefix}drv-folder webkitdirectory style="display:none"></label>
 ${d.set?`<button class=btn onclick="drvClear('${prefix}')">✖ Clear drivers</button>`:''}</p>
 <div id=${prefix}drv-browse></div>
 <h4>🌐 Network / rclone driver path</h4>
 <select id=${prefix}drv-remote>${remotes||'<option value="">No remotes yet — add in Browse sources</option>'}</select>
 <input id=${prefix}drv-remotepath placeholder="Remote driver zip/file path e.g. drivers/model-pack.zip" size=36>
 <button class=btn onclick="drvRemotePick('${prefix}')">⬇ Fetch drivers</button>
 <details><summary>Stored driver files (${d.file_count||0})</summary><pre>${(d.files||[]).map(f=>esc(f.rel)+' ('+Math.round(f.size/1024)+' KB)').join('\\n')||'None yet'}</pre></details>
 <p class=muted>Automation after installation: pnputil INF install + CAB expand + EXE/MSI installers → Windows Update driver search → brand support agent + winget updates → missing-driver report C:&#92;KirraDeploy&#92;logs&#92;missing-drivers.txt. DISM ISO injection: KirraDrivers/inject-drivers-dism.cmd in bundle.</p></div>`}
function drvBind(prefix){const dz=document.querySelector('#'+prefix+'drv-drop');
 if(dz){dz.ondragover=e=>{e.preventDefault();dz.style.background='#3b1d73'};
  dz.ondragleave=()=>dz.style.background='';
  dz.ondrop=e=>{e.preventDefault();dz.style.background='';drvUploadFiles(prefix,[...e.dataTransfer.files])}}
 const f=document.querySelector('#'+prefix+'drv-files');
 if(f)f.onchange=e=>drvUploadFiles(prefix,[...e.target.files]);
 const fo=document.querySelector('#'+prefix+'drv-folder');
 if(fo)fo.onchange=e=>drvUploadFiles(prefix,[...e.target.files])}
function drvProg(prefix,pct,label){const el=document.querySelector('#'+prefix+'drv-prog');if(el)el.innerHTML=progBar(pct,label)}
function drvRefresh(prefix,status){if(status)PREDRIVERS=status;const wrap=document.querySelector('#'+prefix+'drv-wrap');
 if(wrap&&PRECAT){wrap.outerHTML=driversHtml(prefix,PRECAT);drvBind(prefix)}customCount()}
async function drvUploadFiles(prefix,files){const ok=files.filter(f=>/\.(inf|sys|cat|exe|msi|cab|zip|dll|mui|dat|bin)$/i.test(f.name));
 if(!ok.length){kirraAlert('No driver files found — expected .inf/.sys/.cat or .exe/.msi/.cab/.zip');return}
 let done=0,last=null;
 for(const f of ok){await new Promise(res=>{const xhr=new XMLHttpRequest();
  xhr.open('POST','/api/preinstall/driver-upload?name='+encodeURIComponent(f.name)+'&rel='+encodeURIComponent(f.webkitRelativePath||f.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable)drvProg(prefix,Math.round((done+e.loaded/e.total)/ok.length*100),'Uploading drivers '+f.name+' ('+(done+1)+'/'+ok.length+')')};
  xhr.onload=()=>{try{last=JSON.parse(xhr.responseText)}catch(e){}res()};
  xhr.onerror=()=>res();xhr.send(f)});done++;
  if(last&&last.error){drvProg(prefix,100,'⚠ '+last.error);kirraAlert(last.error);return}}
 drvProg(prefix,100,'✓ Drivers stored in KirraDrivers');toast('Drivers stored — see counts/warnings');
 if(last)drvRefresh(prefix,last.drivers)}
async function drvBrowse(prefix,path){const d=await api('/api/preinstall','POST',{action:'driver-browse',path:path||''});
 const el=document.querySelector('#'+prefix+'drv-browse');if(!el)return;
 if(d.error){el.innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 el.innerHTML=`<p class=muted>Browse server / NAS for driver folder/zip: <b>${esc(d.path||'safe roots')}</b>
 ${d.parent?`<button class=btn data-path="${esc(d.parent)}" onclick="drvBrowse('${prefix}',this.dataset.path)">⬆ Parent</button>`:''}
 ${d.path?`<button class=btn data-path="${esc(d.path)}" onclick="drvFromPath('${prefix}',this.dataset.path)">✔ Use this folder</button>`:''}</p>
 <div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'🧩'}</div><b>${esc(i.name)}</b><br>
 <span class=muted>${i.dir?'folder':esc(i.size_human)}</span><br><span class=muted>${esc(i.path)}</span><br>
 ${i.dir?`<button class=btn data-path="${esc(i.path)}" onclick="drvBrowse('${prefix}',this.dataset.path)">Open</button>
 <button class=btn data-path="${esc(i.path)}" onclick="drvFromPath('${prefix}',this.dataset.path)">✔ Use folder</button>`
 :`<button class=btn data-path="${esc(i.path)}" onclick="drvFromPath('${prefix}',this.dataset.path)">✔ Use file/zip</button>`}</div>`).join('')||'<p class=muted>No folders/driver files here.</p>'}</div>`}
async function drvFromPath(prefix,path){drvProg(prefix,20,'Copying drivers from server/NAS…');
 const d=await api('/api/preinstall','POST',{action:'driver-from-path',path:path});
 if(d.error){drvProg(prefix,100,'⚠ '+d.error);kirraAlert(d.error);return}
 drvProg(prefix,100,'✓ Drivers stored in KirraDrivers');toast('Drivers stored');drvRefresh(prefix,d.drivers)}
async function drvRemotePick(prefix){const remote=document.querySelector('#'+prefix+'drv-remote').value;
 const rel=document.querySelector('#'+prefix+'drv-remotepath').value;
 if(!remote)return kirraAlert('Add a network/cloud remote in Browse sources first');
 if(!rel)return kirraAlert('Type the remote driver zip/file path first');
 drvProg(prefix,20,'Fetching drivers from '+remote+' (rclone)…');
 const d=await api('/api/preinstall','POST',{action:'driver-from-remote',remote:remote,path:rel});
 if(d.error){drvProg(prefix,100,'⚠ '+d.error);kirraAlert(d.error);return}
 drvProg(prefix,100,'✓ Drivers stored in KirraDrivers');toast('Drivers stored');drvRefresh(prefix,d.drivers)}
async function drvClear(prefix){const d=await api('/api/preinstall','POST',{action:'driver-clear'});
 if(d.error)return kirraAlert(d.error);toast('Drivers cleared');drvRefresh(prefix,d.drivers)}
function driversSelection(prefix){const d=drvState();
 return {set:!!d.set,file_count:d.file_count||0,inf_count:d.inf_count||0,total_mb:d.total_mb||0}}

function kappState(){return PREKIRRA||{apps:{},guide:[]}}
function kirraAppsHtml(prefix,c){if(c&&c.kirraapps)PREKIRRA=c.kirraapps;const k=kappState();
 const remotes=imgRemoteOptions(c);
 return `<div id=${prefix}kapp-wrap><h3>🛡 Kirra apps — optional first-boot install</h3>
 ${guide((k.guide||[]).map(esc).join('<br>'))}
 <div class=grid>${Object.values(k.apps||{}).map(a=>`<div class=diskcard>
 <label><input type=checkbox class=${prefix}kapp value="${a.id}" ${a.default?'checked':''} onchange="customCount()"> <b>${esc(a.name)}</b></label>
 <p class=muted>${esc(a.note)}<br>${a.set?`✓ Installer stored: ${esc(a.file_name)} ${esc(a.version||'')} (${Math.round(a.size/1048576*10)/10} MB, ${esc(a.origin||a.source)})`:'Default: pull latest MSI from GitHub releases'}<br>
 <a href="${esc(a.releases_url)}" target=_blank rel=noopener>GitHub ${esc(a.repo)} releases</a></p>
 <div id=${prefix}kapp-drop-${a.id} style="border:2px dashed #f2b63c;border-radius:12px;padding:12px;text-align:center"><b>Drag &amp; drop ${esc(a.name)} MSI here</b><br><span class=muted>.msi/.exe/.zip from this computer</span></div>
 <div id=${prefix}kapp-prog-${a.id}></div>
 <p><label class=btn style="display:inline-block;cursor:pointer">💻 Upload MSI…<input type=file id=${prefix}kapp-file-${a.id} accept=".msi,.exe,.zip" style="display:none"></label>
 <button class=btn onclick="kappBrowse('${prefix}','${a.id}','')">🗄 Browse server/NAS…</button>
 <button class=btn onclick="kappGithub('${prefix}','${a.id}')">⬇ Pull latest from GitHub</button>
 ${a.set?`<button class=btn onclick="kappClear('${prefix}','${a.id}')">✖ Clear</button>`:''}</p>
 <div id=${prefix}kapp-browse-${a.id}></div></div>`).join('')}</div>
 <h4>KirraWatch agent server</h4>
 <label>Server URL <input id=${prefix}kwserver placeholder="https://kirrawatch.local:9443" size=36></label>
 <label>Token <input id=${prefix}kwtoken type=password autocomplete=off placeholder="masked — build-time only, never stored"></label>
 <button class=btn type=button onclick="const e=document.querySelector('#${prefix}kwtoken');e.type=e.type=='password'?'text':'password'">👁 Show / hide</button>
 <p class=muted>Token is masked and never stored in profile/log/share — it only goes into the generated first-boot script at Generate/Build time. Keep that USB/ISO private, clear the field after. First-boot install progress/log: C:&#92;KirraDeploy&#92;logs&#92;kirra-apps.log.</p></div>`}
function kappBind(prefix){Object.keys(kappState().apps||{}).forEach(id=>{
 const f=document.querySelector('#'+prefix+'kapp-file-'+id);
 if(f)f.onchange=e=>{if(e.target.files[0])kappUpload(prefix,id,e.target.files[0])};
 const dz=document.querySelector('#'+prefix+'kapp-drop-'+id);
 if(dz){dz.ondragover=e=>{e.preventDefault();dz.style.background='#3b1d73'};
  dz.ondragleave=()=>dz.style.background='';
  dz.ondrop=e=>{e.preventDefault();dz.style.background='';if(e.dataTransfer.files[0])kappUpload(prefix,id,e.dataTransfer.files[0])}}})}
function kappProg(prefix,id,pct,label){const el=document.querySelector('#'+prefix+'kapp-prog-'+id);if(el)el.innerHTML=progBar(pct,label)}
function kappRefresh(prefix,status){if(status)PREKIRRA=status;
 const server=document.querySelector('#'+prefix+'kwserver');const sv=server?server.value:'';
 const wrap=document.querySelector('#'+prefix+'kapp-wrap');
 if(wrap&&PRECAT){wrap.outerHTML=kirraAppsHtml(prefix,PRECAT);kappBind(prefix);
  const s2=document.querySelector('#'+prefix+'kwserver');if(s2)s2.value=sv}customCount()}
function kappUpload(prefix,id,file){if(!/\.(msi|exe|zip)$/i.test(file.name)){kirraAlert(file.name+': expected .msi/.exe/.zip installer');return}
 const xhr=new XMLHttpRequest();
 xhr.open('POST','/api/preinstall/kirraapp-upload?app='+id+'&name='+encodeURIComponent(file.name));
 xhr.upload.onprogress=e=>{if(e.lengthComputable)kappProg(prefix,id,Math.round(e.loaded/e.total*100),'Uploading '+file.name+' from this computer…')};
 xhr.onload=()=>{let d={};try{d=JSON.parse(xhr.responseText)}catch(e){}
  if(d.error){kappProg(prefix,id,100,'⚠ '+d.error);kirraAlert(d.error);return}
  kappProg(prefix,id,100,'✓ Installer stored for first boot');toast('Kirra installer stored');kappRefresh(prefix,d.kirraapps)};
 xhr.onerror=()=>kirraAlert('Installer upload failed: '+file.name);
 kappProg(prefix,id,1,'Uploading '+file.name+'…');xhr.send(file)}
async function kappBrowse(prefix,id,path){const d=await api('/api/preinstall','POST',{action:'kirraapp-browse',path:path||''});
 const el=document.querySelector('#'+prefix+'kapp-browse-'+id);if(!el)return;
 if(d.error){el.innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 el.innerHTML=`<p class=muted>Browse server / NAS for installer: <b>${esc(d.path||'safe roots')}</b>
 ${d.parent?`<button class=btn data-path="${esc(d.parent)}" onclick="kappBrowse('${prefix}','${id}',this.dataset.path)">⬆ Parent</button>`:''}</p>
 <div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'📦'}</div><b>${esc(i.name)}</b><br>
 <span class=muted>${i.dir?'folder':esc(i.size_human)}</span><br>
 ${i.dir?`<button class=btn data-path="${esc(i.path)}" onclick="kappBrowse('${prefix}','${id}',this.dataset.path)">Open</button>`
 :`<button class=btn data-path="${esc(i.path)}" onclick="kappFromPath('${prefix}','${id}',this.dataset.path)">✔ Use installer</button>`}</div>`).join('')||'<p class=muted>No folders/installers here.</p>'}</div>`}
async function kappFromPath(prefix,id,path){kappProg(prefix,id,20,'Copying installer from server/NAS…');
 const d=await api('/api/preinstall','POST',{action:'kirraapp-from-path',app:id,path:path});
 if(d.error){kappProg(prefix,id,100,'⚠ '+d.error);kirraAlert(d.error);return}
 kappProg(prefix,id,100,'✓ Installer stored for first boot');kappRefresh(prefix,d.kirraapps)}
async function kappGithub(prefix,id){kappProg(prefix,id,5,'Pulling latest release from GitHub…');
 const d=await api('/api/preinstall','POST',{action:'kirraapp-github',app:id});
 if(d.error){kappProg(prefix,id,100,'⚠ '+d.error);kirraAlert(d.error);return}
 const iv=setInterval(async()=>{const j=await api('/api/jobs');const job=(j.jobs||[]).find(x=>x.id==d.id);
  if(!job){clearInterval(iv);return}
  kappProg(prefix,id,job.progress,'GitHub pull '+job.status+' — '+((job.log||[]).slice(-1)[0]||''));
  if(job.status!='running'){clearInterval(iv);
   if(job.status=='done'){toast('Latest Kirra installer pulled from GitHub');
    const st=await api('/api/preinstall','POST',{action:'kirraapp-status'});kappRefresh(prefix,st.kirraapps)}
   else kirraAlert('GitHub pull failed — upload the MSI instead, or first boot downloads it. See Log Viewer.')}},1500)}
async function kappClear(prefix,id){const d=await api('/api/preinstall','POST',{action:'kirraapp-clear',app:id});
 if(d.error)return kirraAlert(d.error);kappRefresh(prefix,d.kirraapps)}
function kirraTokenVal(prefix){const e=document.querySelector('#'+prefix+'kwtoken');return e?e.value:''}
function kirraAppsSelection(prefix){const server=document.querySelector('#'+prefix+'kwserver');
 return {enabled:[...document.querySelectorAll('.'+prefix+'kapp:checked')].map(x=>x.value),
 server_url:server?server.value:'',token_set:!!kirraTokenVal(prefix)}}

function screensaverHtml(prefix,c){const im=imgState();const scr=im.screensaver||{mode:'off',timeout_min:10};
 const remotes=imgRemoteOptions(c);
 return `<div class=diskcard id=${prefix}img-screensaver><h3>🌙 Screensaver — custom .scr or lock-image slideshow</h3>
 <p class=muted>${scr.set?`✓ Mode: ${esc(scr.mode)} · timeout ${esc(scr.timeout_min)} min${scr.source_name?' · '+esc(scr.source_name):''}`:'Not set — Windows default.'}</p>
 <label><input type=radio name=${prefix}scrmode value=custom-scr ${scr.mode=='custom-scr'?'checked':''}> Custom .scr screensaver</label><br>
 <label><input type=radio name=${prefix}scrmode value=lock-slideshow ${scr.mode=='lock-slideshow'?'checked':''}> Lock-screen image slideshow screensaver</label><br>
 <label><input type=radio name=${prefix}scrmode value=off ${scr.mode=='off'||!scr.mode?'checked':''}> Off</label><br>
 <label>Timeout minutes <input id=${prefix}scrtimeout type=number min=1 max=120 value="${esc(scr.timeout_min||10)}" style="width:70px"></label>
 <button class=btn onclick="scrApply('${prefix}')">✔ Apply mode + timeout</button>
 <div id=${prefix}img-drop-screensaver style="border:2px dashed #f2b63c;border-radius:12px;padding:14px;text-align:center;margin:8px 0"><b>Drag &amp; drop .scr screensaver here</b><br><span class=muted>from this computer — max 50 MB</span></div>
 <div id=${prefix}img-prog-screensaver></div>
 <p><button class=btn onclick="imgBrowse('${prefix}','screensaver','')">🗄 Browse server/NAS…</button>
 <label class=btn style="display:inline-block;cursor:pointer">💻 This computer…<input type=file id=${prefix}img-file-screensaver accept=".scr" style="display:none"></label>
 ${scr.has_scr?`<button class=btn onclick="imgClearExtra('${prefix}','screensaver')">✖ Clear .scr</button>`:''}</p>
 <div id=${prefix}img-browse-screensaver></div>
 <p class=muted>⚠ Guide limits: a .scr is a Windows <b>program</b> — only use one from a trusted source and scan it first. It installs to C:&#92;Windows&#92;System32&#92;KirraScreensaver.scr with registry timeout + secure-on-resume. Slideshow uses the lock image folder; newer Windows builds may ignore the photo screensaver (lock image still shows). Domain policy can override screensaver settings.</p></div>`}
function userIconHtml(prefix,c){const im=imgState();const icon=im.usericon||{};
 return `<div class=diskcard id=${prefix}img-usericon><h3>👤 Login user icon — account picture</h3>
 ${icon.set?`<img alt="Login user icon preview" src="/api/preinstall/image?slot=usericon&fmt=png&t=${icon.updated||0}" style="width:128px;height:128px;object-fit:cover;border-radius:50%;border:2px solid var(--accent)">`
 :`<div style="width:128px;height:128px;border-radius:50%;border:2px dashed var(--border);display:flex;align-items:center;justify-content:center" class=muted>👤 No icon</div>`}
 <p class=muted>${icon.set?`✓ Stored square PNG sizes 32–448 · ${esc((icon.source||{}).name||'image')} · ${esc(icon.origin||'')}`:'Not set — Windows default account picture.'}${(icon.warnings||[]).map(w=>'<br>⚠ '+esc(w)).join('')}</p>
 <div id=${prefix}img-drop-usericon style="border:2px dashed #f2b63c;border-radius:12px;padding:14px;text-align:center;margin:8px 0"><b>Drag &amp; drop user icon image here</b><br><span class=muted>auto centre-crop square PNG 32/40/48/64/96/128/192/256/448</span></div>
 <div id=${prefix}img-prog-usericon></div>
 <p><button class=btn onclick="imgBrowse('${prefix}','usericon','')">🗄 Browse server/NAS…</button>
 <label class=btn style="display:inline-block;cursor:pointer">💻 This computer…<input type=file id=${prefix}img-file-usericon accept=".jpg,.jpeg,.png,.webp,.bmp,.gif,image/*" style="display:none"></label>
 ${icon.set?`<button class=btn onclick="imgClearExtra('${prefix}','usericon')">✖ Clear</button>`:''}</p>
 <div id=${prefix}img-browse-usericon></div>
 <h4>🌐 Network / rclone path</h4>
 <select id=${prefix}img-remote-usericon>${imgRemoteOptions(c)||'<option value="">No remotes yet</option>'}</select>
 <input id=${prefix}img-remotepath-usericon placeholder="Remote image path" size=26>
 <button class=btn onclick="imgRemotePick('${prefix}','usericon',document.querySelector('#${prefix}img-remotepath-usericon').value)">⬇ Fetch icon</button>
 <p class=muted>Guide limits: JPG/PNG/WebP/BMP/GIF, max 25 MB, min 320x180 (square crop uses shorter side — face centred works best). Installed to account pictures folder + registry Image32–Image448 and default user/guest picture. Domain/Entra profile photo policy can override.</p></div>`}
function screensaverSelection(prefix){const m=document.querySelector('input[name='+prefix+'scrmode]:checked');
 const t=document.querySelector('#'+prefix+'scrtimeout');
 const scr=imgState().screensaver||{};
 return {mode:m?m.value:(scr.mode||'off'),timeout_min:t?parseInt(t.value||'10'):10,set:!!scr.set}}
async function scrApply(prefix){const sel=screensaverSelection(prefix);
 const d=await api('/api/preinstall','POST',{action:'screensaver-settings',mode:sel.mode,timeout_min:sel.timeout_min});
 if(d.error)return kirraAlert(d.error);toast('Screensaver '+sel.mode+' · '+sel.timeout_min+' min');imgRefresh(prefix,d.images)}
async function imgClearExtra(prefix,what){const d=await api('/api/preinstall','POST',{action:'image-clear-extra',what:what});
 if(d.error)return kirraAlert(d.error);toast('Cleared');imgRefresh(prefix,d.images)}

let PREE8=null;
function essential8Html(prefix,c){if(c&&c.essential8)PREE8=c.essential8;const e=PREE8||{controls:[],levels:[],guide:[],suggested_level:2};
 return `${guide((e.guide||[]).map(esc).join('<br>'))}
 <p><b>Suggest + apply target level:</b>
 ${[0,1,2,3].map(l=>`<button class=btn onclick="e8ApplyLevel('${prefix}',${l})">${l==0?'Off':'ML'+l}${l==e.suggested_level?' ⭐ suggested':''}</button>`).join(' ')}
 <span class=chip id=${prefix}e8-summary>Essential Eight ML${e.suggested_level} suggested</span></p>
 <input type=hidden id=${prefix}e8-level value="${e.suggested_level}">
 <div class=grid>${(e.controls||[]).map(ctrl=>`<div class=diskcard>
 <h3>${ctrl.icon} ${esc(ctrl.name)}</h3><p class=muted>${esc(ctrl.guide)}</p>
 <label>Apply <select id=${prefix}e8-${ctrl.id} onchange="e8Summary('${prefix}')">
 ${[0,1,2,3].map(l=>`<option value=${l} ${l==e.suggested_level?'selected':''}>${l==0?'Off':'ML'+l}</option>`).join('')}</select></label>
 <ul>${[1,2,3].map(l=>`<li><b>ML${l}:</b> ${esc(ctrl.levels[l]||ctrl.levels[String(l)]||'')}</li>`).join('')}</ul>
 <p class=caution>⚠ ${esc(ctrl.warning)}</p></div>`).join('')}</div>
 <p class=muted>Applied via autounattend/first-boot registry (GPO-equivalent local policy) with progress/log; summary report <b>KirraPreInstall/essential-eight-report.txt</b> ships in bundle/custom ISO. MFA enrolment, WDAC/AppLocker enforce signing, central GPO/Intune and backup restore tests remain organisation tasks — warnings on each card.</p>`}
function e8ApplyLevel(prefix,level){const h=document.querySelector('#'+prefix+'e8-level');if(h)h.value=level;
 document.querySelectorAll('[id^="'+prefix+'e8-"]').forEach(el=>{if(el.tagName=='SELECT')el.value=level});
 e8Summary(prefix);toast(level?'Essential Eight ML'+level+' applied to all 8 controls — adjust per card if needed':'Essential Eight off')}
function essential8Selection(prefix){const controls={};
 document.querySelectorAll('[id^="'+prefix+'e8-"]').forEach(el=>{
  if(el.tagName=='SELECT')controls[el.id.slice(prefix.length+3)]=parseInt(el.value)});
 const h=document.querySelector('#'+prefix+'e8-level');
 return {level:h?parseInt(h.value):2,controls:controls}}
function e8Summary(prefix){const sel=essential8Selection(prefix);
 const vals=Object.values(sel.controls);const overall=vals.length==8&&Math.min(...vals)>0?Math.min(...vals):0;
 const el=document.querySelector('#'+prefix+'e8-summary');
 if(el)el.textContent='Essential Eight target ML'+sel.level+' · overall '+(overall?'ML'+overall:'ML0 (all 8 on for a level)')+' · report in bundle'}

let PREKIRRASECURE=null;
function kirraSecureHtml(prefix,c){if(c&&c.kirrasecure)PREKIRRASECURE=c.kirrasecure;const e=PREKIRRASECURE||{categories:[],guide:[],dns_resolvers:[],schedules:['daily'],agent:{install_modes:[],how:[],status_fields:[],paths:{},update:{}}};const ag=e.agent||{};
 return `${guide((e.guide||[]).map(esc).join('<br>'))}
 <p><label class=chip style="font-size:16px"><input type=checkbox id=${prefix}ks-enabled checked onchange="customCount()"> <b>Install KirraSecure firewall agent</b> — optional, ticked by default, untick to skip</label></p>
 <p class=muted>🛡 ${esc(e.defender_note||'Microsoft Defender stays the Windows default antivirus — note only, no AV option.')} KirraWatch agent is likewise optional + ticked by default in Apps/WinGet → Kirra apps; untick either there or here.</p>
 <h3>Agent install mode + automatic filter updates</h3>
 <div class=grid>${(ag.install_modes||[]).map((m,i)=>`<div class=diskcard><label><input type=radio name=${prefix}ks-mode value="${m.id}" ${i==0?'checked':''}> <b>${esc(m.name)}</b></label><p class=muted>${esc(m.guide)}</p></div>`).join('')}</div>
 <p><label class=chip><input type=checkbox id=${prefix}ks-autoupdate checked> Auto-update filtering lists</label>
 <label>Update schedule <select id=${prefix}ks-schedule>${(e.schedules||['daily','weekly','monthly']).map(x=>`<option ${x=='daily'?'selected':''}>${x}</option>`).join('')}</select></label>
 <label>Policy source <select id=${prefix}ks-policy><option value=both>Local + KirraWatch server (local allowlist wins)</option><option value=local>Local only</option><option value=server>KirraWatch server policy</option></select></label></p>
 <div class=diskcard><h4>How KirraSecure MSI + filter updates work</h4>
 <ul>${(ag.how||[]).map(h=>`<li>${esc(h)}</li>`).join('')}</ul>
 <p class=muted>Repo/releases: <a href="${esc(ag.releases_url||'https://github.com/KirraSyncAU/KirraSecure/releases')}" target=_blank rel=noopener>GitHub ${esc(ag.repo||'KirraSyncAU/KirraSecure')} releases</a> · Service ${esc(ag.service||'KirraSecureAgent')} + tray · Data/cache ${esc((ag.paths||{}).data||'C:\\ProgramData\\KirraSecure')} · Verify: ${esc((ag.update||{}).verify||'signed manifest + SHA256')} · Rollback: ${esc((ag.update||{}).rollback||'last-good')} · Offline: ${esc((ag.update||{}).offline||'cache')}</p>
 <p><b>Status shown in tray / KirraWatch:</b> ${(ag.status_fields||[]).map(x=>`<span class=chip>${esc(x)}</span>`).join(' ')}</p></div>
 <p><label>DNS filtering resolver <select id=${prefix}ks-dns>${(e.dns_resolvers||[]).map(d=>`<option value="${d.id}">${esc(d.name)}</option>`).join('')}</select></label>
 <label>Category hours <input id=${prefix}ks-hours placeholder="09:00-17:00 (optional)" size=16></label></p>
 <h3>Content categories — DNS filtering / ad blocker</h3>
 <div class=grid>${(e.categories||[]).map(cat=>`<div class=diskcard>
 <label><input type=checkbox class=${prefix}ks-cat value="${cat.id}" ${cat.default?'checked':''} onchange="customCount()"> <b>${cat.icon} ${esc(cat.name)}</b></label>
 <p class=muted>${esc(cat.guide)}</p></div>`).join('')}</div>
 <h3>App filtering + allowlist</h3>
 <p><label>Allowlist domains (never blocked)<br><textarea id=${prefix}ks-allowlist rows=2 cols=52 placeholder="bank.example, school.edu.au, windowsupdate.microsoft.com"></textarea></label></p>
 <p><label>Block apps (one program path per line)<br><textarea id=${prefix}ks-appblock rows=2 cols=52 placeholder="C:&#92;Games&#92;game.exe"></textarea></label>
 <label>Allow apps (one program path per line)<br><textarea id=${prefix}ks-appallow rows=2 cols=52 placeholder="C:&#92;Program Files&#92;App&#92;app.exe"></textarea></label></p>
 <p><label class=chip><input type=checkbox id=${prefix}ks-ipfeeds checked> IP feeds Spamhaus DROP / FireHOL L1 / IPsum / HaGeZi → firewall block rules</label>
 <label class=chip><input type=checkbox id=${prefix}ks-report checked> Report to KirraWatch</label></p>
 <p class=muted>Guide: pilot on one PC first — categories/IP feeds can break legit sites/apps; allowlist fixes it. Remove rules: Get-NetFirewallRule -DisplayName 'KirraSecure-*'. Plan ships as <b>KirraPreInstall/kirrasecure-plan.txt</b>; report + log at first boot.</p>`}
function kirraSecureSelection(prefix){const v=id=>{const e=document.querySelector('#'+prefix+id);return e?e.value:''};
 const chk=id=>{const e=document.querySelector('#'+prefix+id);return e?e.checked:true};
 const mode=document.querySelector('input[name='+prefix+'ks-mode]:checked');
 return {enabled:chk('ks-enabled'),install_mode:mode?mode.value:'msi',auto_update:chk('ks-autoupdate'),policy_source:v('ks-policy')||'both',
 categories:[...document.querySelectorAll('.'+prefix+'ks-cat:checked')].map(x=>x.value),
 dns:v('ks-dns')||'keep',schedule:v('ks-schedule')||'daily',category_hours:v('ks-hours'),
 allowlist:v('ks-allowlist'),app_allow:v('ks-appallow'),app_block:v('ks-appblock'),
 ip_feeds:chk('ks-ipfeeds'),kirrawatch_report:chk('ks-report')}}


function genAdminPw(a,b){const cs='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$%';const r=new Uint32Array(16);crypto.getRandomValues(r);
 const pw=[...r].map(x=>cs[x%cs.length]).join('');const e1=document.getElementById(a),e2=document.getElementById(b);
 if(e1)e1.value=pw;if(e2)e2.value=pw;kirraAlert('Temporary password generated and filled in both fields (masked). Note it down for first login — it is not stored anywhere. Use Show to view it.')}
function toggleAdminPw(a,b){[a,b].forEach(id=>{const e=document.getElementById(id);if(e)e.type=e.type=='password'?'text':'password'})}
function adminPwCheck(a,b){const e1=document.getElementById(a),e2=document.getElementById(b);
 if(e1&&e1.value&&e1.value.length<8){kirraAlert('Local admin password needs 8+ characters');return false}
 if(e1&&e2&&e1.value!=e2.value){kirraAlert('Local admin password and confirm do not match');return false}return true}
function adminPwBody(prefix){prefix=prefix||'p';const g=id=>document.getElementById(prefix+id);return {local_account:g('localacct')?g('localacct').value:'',local_password:g('localpw')?g('localpw').value:'',local_password_confirm:g('localpw2')?g('localpw2').value:'',must_change_first_login:g('mustchange')?g('mustchange').checked:true}}
function checklistForm(prefix){prefix=prefix||'p';const g=id=>document.getElementById(prefix+id);const gv=(id,d)=>g(id)?g(id).value:(d||'');
 return {device:{manufacturer:gv('m'),model:gv('mo'),serial:gv('s')},
 naming_format:gv('f','brand-serial'),prefix:gv('p'),manual_name:gv('mn'),brand_agent:g('a')?g('a').checked:true,
 intune:(document.querySelector('input[name='+prefix+'int]:checked')||{}).value||'skip',group_tag:gv('gt','KirraDeploy'),hardware_hash:gv('hash'),
 apps:[...document.querySelectorAll('.'+prefix+'app:checked')].map(x=>x.value),
 packs:[...document.querySelectorAll('.'+prefix+'pack:checked')].map(x=>x.value),
 debloat:debloatSelection(prefix),customize:customizeSelection(prefix),images:imagesSelection(prefix),drivers:driversSelection(prefix),kirraapps:kirraAppsSelection(prefix),essential8:essential8Selection(prefix),kirrasecure:kirraSecureSelection(prefix)}}
async function isoBrowse(path,mode){ISOBROWSEMODE=mode||'iso';ISOCURPATH=path||'';
 const d=await api('/api/preinstall','POST',{action:'iso-browse',path:path||'',iso_only:ISOBROWSEMODE=='iso'});
 const el=$('#pisobrowse');if(!el)return;
 if(d.error){el.innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 el.innerHTML=`<p class=muted>${ISOBROWSEMODE=='iso'?'Browse server / NAS for Windows ISO':'Browse server / NAS for export folder'}: <b>${esc(d.path||'safe roots')}</b>
 ${d.parent?`<button class=btn onclick="isoBrowse('${esc(d.parent)}','${ISOBROWSEMODE}')">⬆ Parent</button>`:''}
 ${ISOBROWSEMODE=='export'&&d.path?`<button class=btn data-folder="${esc(d.path)}" onclick="isoPickFolder(this.dataset.folder)">✔ Select this folder</button>`:''}</p>
 <div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'💿'}</div><b>${esc(i.name)}</b><br>
 <span class=muted>${i.dir?'folder':esc(i.size_human)+' · '+esc(i.modified||'')}</span><br><span class=muted>${esc(i.path)}</span><br>
 ${i.dir?`<button class=btn data-path="${esc(i.path)}" onclick="isoBrowse(this.dataset.path,'${ISOBROWSEMODE}')">Open</button>
 ${ISOBROWSEMODE=='export'?`<button class=btn data-folder="${esc(i.path)}" onclick="isoPickFolder(this.dataset.folder)">✔ Select folder</button>`:''}`
 :`<button class=btn data-path="${esc(i.path)}" onclick="isoSelect(this.dataset.path)">✔ Select ISO</button>`}</div>`).join('')||'<p class=muted>No folders/ISOs here.</p>'}</div>`}
function isoPickFolder(path){$('#pexpfolder').value=path;document.querySelector('input[name=pexpkind][value=server]').checked=true;toast('Export folder: '+path);exportPlan()}
async function isoSelect(path){$('#piso').value=path;await isoInspect()}
async function isoInspect(){const path=$('#piso').value.trim();if(!path)return kirraAlert('Browse and select a Windows ISO first');
 const d=await api('/api/preinstall','POST',{action:'iso-inspect',path:path});
 $('#pisoinspect').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:
 `<div class=gauges><div class=gauge><div class=big>💿 ${esc(d.size_human)}</div>${esc(d.name)}</div>
 <div class=gauge><div class="big ${d.windows?'good':'caution'}">${d.windows?'✓ Windows':'? Windows'}</div>setup.exe + install.wim/esd</div>
 <div class=gauge><div class="big ${d.bootable_bios?'good':'caution'}">${d.bootable_bios?'✓ BIOS':'— BIOS'}</div>El Torito etfsboot</div>
 <div class=gauge><div class="big ${d.bootable_uefi?'good':'caution'}">${d.bootable_uefi?'✓ UEFI':'— UEFI'}</div>efisys / bootx64</div></div>
 <p>${Object.entries(d.markers).map(([k,v])=>`<span class="chip ${v?'usb':'sys'}">${v?'✓':'✗'} ${esc(k)}</span>`).join('')}</p>
 ${(d.warnings||[]).map(w=>`<p class=caution>⚠ ${esc(w)}</p>`).join('')}<p class=muted>${esc(d.note)} Volume: ${esc(d.volume_id||'—')}</p>`}
async function isoUpload(files){for(const f of files){if(!f.name.toLowerCase().endsWith('.iso')){kirraAlert(f.name+': only .iso files');continue}
 await new Promise(res=>{const xhr=new XMLHttpRequest();
  xhr.open('POST','/api/preinstall/iso-upload?name='+encodeURIComponent(f.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable){const pc=Math.round(e.loaded/e.total*100);
   $('#pisoprog').innerHTML=progBar(pc,'Uploading '+f.name+' from this computer')}};
  xhr.onload=()=>{let d={};try{d=JSON.parse(xhr.responseText)}catch(e){}
   if(d.error){kirraAlert(d.error)}else{$('#piso').value=d.path;$('#pisoprog').innerHTML=progBar(100,'✓ '+d.name+' sha256 '+d.sha256.slice(0,12)+'…');isoInspect()}res()};
  xhr.onerror=()=>{kirraAlert('ISO upload failed: '+f.name);res()};xhr.send(f)})}}
async function isoRemoteBrowse(){const remote=$('#pisoremote').value;if(!remote)return kirraAlert('Add a network/cloud remote in Browse sources first');
 const d=await api('/api/browse/remote/list','POST',{name:remote,path:$('#pisoremotepath').value||''});
 $('#pisoremotelist').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:`<div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'💿'}</div><b>${esc(i.name)}</b><br><span class=muted>${i.dir?'folder':Math.round(i.size/1048576)+' MB'}</span><br>
 ${i.dir?`<button class=btn data-rp="${esc(i.rel)}" onclick="$('#pisoremotepath').value=this.dataset.rp;isoRemoteBrowse()">Open</button>`
 :(/\\.iso$/i.test(i.name)?`<button class=btn data-rp="${esc(i.rel)}" onclick="isoRemotePick(this.dataset.rp)">⬇ Copy ISO to server + select</button>`:'<span class=muted>not an ISO</span>')}</div>`).join('')}</div>`}
async function isoRemotePick(rel){const remote=$('#pisoremote').value;
 const dest=((PRECAT.iso.roots[0]||{}).path||'')+'/isos';
 const d=await api('/api/browse/remote/transfer','POST',{name:remote,path:rel,dest:dest,direction:'download'});
 if(d.error)return kirraAlert(d.error);$('#pisoprog').innerHTML=progBar(1,'Copying ISO from '+remote+'…');pollJobs();
 const iv=setInterval(async()=>{const j=await api('/api/jobs');const job=j.jobs.find(x=>x.id==d.id);
  if(!job){clearInterval(iv);return}$('#pisoprog').innerHTML=progBar(job.progress,'Remote ISO copy '+job.status);
  if(job.status!='running'){clearInterval(iv);
   if(job.status=='done'){$('#piso').value=dest+'/'+rel.split('/').pop();isoInspect()}else kirraAlert('Remote ISO copy failed — see Log Viewer')}},2000)}
function exportKind(){const r=document.querySelector('input[name=pexpkind]:checked');return r?r.value:'server'}
function exportBody(){return {export_kind:exportKind(),filename:$('#pexpname').value||'KirraCustom-Windows.iso',
 server_folder:$('#pexpfolder').value,remote:$('#pexpremote').value,remote_path:$('#pexpremotepath').value}}
async function exportPlan(){const d=await api('/api/preinstall','POST',{action:'export-plan',...exportBody()});
 $('#pexpout').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:
 `<p class=good>✔ ${esc(d.label)}: <b>${esc(d.dest)}</b>${d.exists?' <span class=caution>(exists — choose a new name, never silently overwritten)</span>':''}</p>
 ${d.steps.map(s=>`<p class=muted>• ${esc(s)}</p>`).join('')}`;return d}
function customOptions(){const o={};document.querySelectorAll('.pcustopt').forEach(x=>o[x.value]=x.checked);return o}
async function customIsoPlan(){const d=await api('/api/preinstall','POST',{action:'custom-iso-plan',
 checklist:checklistForm(),windows_iso:$('#piso').value,options:customOptions(),...exportBody()});
 $('#pcustout').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:
 `<p><b>Plan:</b> ${esc(d.plan.source.name)} (${esc(d.plan.source.size_human)}) → <b>${esc(d.plan.dest)}</b></p>
 ${d.plan.stages.map(s=>progBar(s.pct,s.label)).join('')}
 <p>${d.plan.tools.tools.map(t=>`<span class="chip ${t.found?'usb':'sys'}">${t.found?'✓':'✗'} ${esc(t.label)}</span>`).join('')}</p>
 <p class=muted>${esc(d.plan.tools.message)}</p>
 ${d.plan.warnings.map(w=>`<p class=caution>⚠ ${esc(w)}</p>`).join('')}
 <p class=muted>${esc(d.plan.never_bundled)} Computer name: ${esc(d.plan.computer_name)}</p>`;return d}
async function customIsoCreate(){if(!await kirraConfirm('Create bootable custom Windows ISO from your selected ISO + checklist? Source ISO is never modified or bundled.'))return;
 if(!adminPwCheck('plocalpw','plocalpw2'))return;const d=await api('/api/preinstall','POST',{action:'custom-iso',checklist:checklistForm(),...adminPwBody(),
 windows_iso:$('#piso').value,options:customOptions(),kirrawatch_token:kirraTokenVal('p'),...exportBody()});
 if(d.error){$('#pcustout').innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 $('#pcustout').innerHTML=progBar(1,'Custom ISO job started');pollJobs();
 const iv=setInterval(async()=>{const j=await api('/api/jobs');const job=j.jobs.find(x=>x.id==d.id);
  if(!job){clearInterval(iv);return}
  $('#pcustout').innerHTML=progBar(job.progress,'Custom ISO '+job.status)+
   `<pre>${esc((job.log||[]).join('\\n'))}</pre>`+
   (job.sha256?`<p class=good>sha256: ${esc(job.sha256)}</p>`:'')+
   (job.download?`<button class=btn data-url="${esc(job.download)}" data-name="${esc($('#pexpname').value)}" onclick="saveToThisComputer(this.dataset.url,this.dataset.name)">💾 Save custom ISO to this computer…</button>`:'');
  if(job.status!='running'){clearInterval(iv);toast('Custom ISO '+job.status)}},2000)}
async function saveToThisComputer(url,name){if(window.showSaveFilePicker){try{
 const handle=await showSaveFilePicker({suggestedName:name,types:[{description:'ISO image',accept:{'application/octet-stream':['.iso']}}]});
 const resp=await fetch(url);const writable=await handle.createWritable();
 await resp.body.pipeTo(writable);toast('Saved to this computer: '+name);return}catch(e){if(e.name=='AbortError')return}}
 const a=document.createElement('a');a.href=url;a.download=name;a.click()}

function oemExportBody(){const r=document.querySelector('input[name=oexpkind]:checked');
 return {export_kind:r?r.value:'server',filename:$('#oexpname').value||'KirraOEM-Windows.iso',
 server_folder:$('#oexpfolder').value,remote:$('#oexpremote').value,remote_path:$('#oexpremotepath').value}}
function oemOptions(){const o={};document.querySelectorAll('.ocustopt').forEach(x=>o[x.value]=x.checked);return o}
function oemChecklist(){const cl=checklistForm('o');cl.intune=$('#ointsel')?$('#ointsel').value:'skip';return cl}
async function oemPlan(){const d=await api('/api/preinstall','POST',{action:'custom-iso-plan',
 checklist:oemChecklist(),windows_iso:$('#oiso').value,edition:$('#oedition').value,options:oemOptions(),...oemExportBody()});
 $('#ocustout').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:
 `<p><b>OEM plan:</b> ${esc(d.plan.source.name)} (${esc(d.plan.source.size_human)}) → <b>${esc(d.plan.dest)}</b></p>
 ${d.plan.stages.map(x=>progBar(x.pct,x.label)).join('')}
 ${d.plan.warnings.map(w=>`<p class=caution>⚠ ${esc(w)}</p>`).join('')}
 <p class=muted>${esc(d.plan.never_bundled)} Computer name: ${esc(d.plan.computer_name)}</p>`;return d}
async function oemCreate(){if(!await kirraConfirm('Build OEM ISO from your selected Windows ISO + OEM Builder choices? Source ISO is never modified or bundled.'))return;
 if(!adminPwCheck('olocalpw','olocalpw2'))return;
 const d=await api('/api/preinstall','POST',{action:'custom-iso',checklist:oemChecklist(),...adminPwBody('o'),
 windows_iso:$('#oiso').value,edition:$('#oedition').value,options:oemOptions(),kirrawatch_token:kirraTokenVal('o'),...oemExportBody()});
 if(d.error){$('#ocustout').innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 $('#ocustout').innerHTML=progBar(1,'OEM ISO build started');pollJobs();
 const iv=setInterval(async()=>{const j=await api('/api/jobs');const job=j.jobs.find(x=>x.id==d.id);
  if(!job){clearInterval(iv);return}
  $('#ocustout').innerHTML=progBar(job.progress,'OEM ISO '+job.status)+`<pre>${esc((job.log||[]).join(String.fromCharCode(10)))}</pre>`+
   (job.sha256?`<p class=good>sha256: ${esc(job.sha256)}</p>`:'')+
   (job.download?`<button class=btn data-url="${esc(job.download)}" data-name="${esc($('#oexpname').value)}" onclick="saveToThisComputer(this.dataset.url,this.dataset.name)">💾 Save OEM ISO to this computer…</button>`:'');
  if(job.status!='running'){clearInterval(iv);toast('OEM ISO '+job.status);if(job.status=='done')show('oem','sec-oem-outputs')}},2000)}
async function oemIsoBrowse(path,mode){const d=await api('/api/preinstall','POST',{action:'iso-browse',path:path||'',iso_only:mode!='export'});
 const el=$('#oisobrowse');if(d.error){el.innerHTML=`<p class=bad>${esc(d.error)}</p>`;return}
 el.innerHTML=`<p class=muted>${mode=='export'?'Browse export folder':'Browse Windows ISO'}: <b>${esc(d.path||'safe roots')}</b>
 ${d.parent?`<button class=btn data-p="${esc(d.parent)}" onclick="oemIsoBrowse(this.dataset.p,'${mode||''}')">⬆ Parent</button>`:''}
 ${mode=='export'&&d.path?`<button class=btn data-p="${esc(d.path)}" onclick="$('#oexpfolder').value=this.dataset.p;toast('Export folder selected')">✔ Select this folder</button>`:''}</p>
 <div class=filegrid>${d.items.map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':'💿'}</div><b>${esc(i.name)}</b><br>
 <span class=muted>${i.dir?'folder':esc(i.size_human)}</span><br><span class=muted>${esc(i.path)}</span><br>
 ${i.dir?`<button class=btn data-p="${esc(i.path)}" onclick="oemIsoBrowse(this.dataset.p,'${mode||''}')">Open</button>`
 :`<button class=btn data-p="${esc(i.path)}" onclick="$('#oiso').value=this.dataset.p;oemIsoInspect()">✔ Select ISO</button>`}</div>`).join('')||'<p class=muted>No folders/ISOs here.</p>'}</div>`}
async function oemIsoInspect(){const path=$('#oiso').value.trim();if(!path)return kirraAlert('Browse, drag-drop or type a Windows ISO path first');
 const d=await api('/api/preinstall','POST',{action:'iso-inspect',path:path});
 $('#oisoinspect').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:
 `<div class=gauges><div class=gauge><div class=big>💿 ${esc(d.size_human)}</div>${esc(d.name)}</div>
 <div class=gauge><div class="big ${d.windows?'good':'caution'}">${d.windows?'✓ Windows':'? Windows'}</div>setup.exe + install.wim/esd</div>
 <div class=gauge><div class="big ${d.bootable_uefi?'good':'caution'}">${d.bootable_uefi?'✓ UEFI':'— UEFI'}</div>boot</div></div>
 ${(d.warnings||[]).map(w=>`<p class=caution>⚠ ${esc(w)}</p>`).join('')}<p class=muted>${esc(d.note)}</p>`}
async function oemIsoUpload(files){for(const f of files){if(!f.name.toLowerCase().endsWith('.iso')){kirraAlert(f.name+': only .iso');continue}
 await new Promise(res=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/preinstall/iso-upload?name='+encodeURIComponent(f.name));
 xhr.upload.onprogress=e=>{if(e.lengthComputable)$('#oisoprog').innerHTML=progBar(Math.round(e.loaded/e.total*100),'Uploading '+f.name)};
 xhr.onload=()=>{let d={};try{d=JSON.parse(xhr.responseText)}catch(e){}
  if(d.error)kirraAlert(d.error);else{$('#oiso').value=d.path;$('#oisoprog').innerHTML=progBar(100,'✓ '+d.name);oemIsoInspect()}res()};
 xhr.onerror=()=>{kirraAlert('ISO upload failed');res()};xhr.send(f)})}}
async function oemProfileSave(){const d=await api('/api/oem','POST',{action:'profile-save',name:$('#oprofile').value,
 profile:{edition:$('#oedition').value,windows_iso:$('#oiso').value,checklist:oemChecklist(),options:oemOptions(),export:oemExportBody()}});
 kirraAlert(d.error||d.message);if(!d.error)show('oem')}
async function oemProfileLoad(){const id=$('#oprofiles').value;if(!id)return kirraAlert('No saved OEM profile yet');
 const d=await api('/api/oem','POST',{action:'profile-load',id:id});if(d.error)return kirraAlert(d.error);
 const p=d.profile;$('#oprofile').value=p.name||id;if(p.edition)$('#oedition').value=p.edition;
 if(p.windows_iso)$('#oiso').value=p.windows_iso;
 toast('OEM profile loaded: '+(p.name||id)+' — re-check ticks, password is never stored')}
async function oemProfileDelete(){const id=$('#oprofiles').value;if(!id)return;
 if(!await kirraConfirm('Delete OEM profile '+id+'?'))return;
 await api('/api/oem','POST',{action:'profile-delete',id:id});show('oem')}

async function preName(){const r=await api('/api/preinstall','POST',{action:'naming',device:{manufacturer:$('#pm').value,model:$('#pmo').value,serial:$('#ps').value},naming_format:$('#pf').value,prefix:$('#pp').value,manual_name:$('#pmn').value});$('#pname').textContent=r.computer_name;$('#pagent').textContent=r.agent.message;$('#pvalid').textContent=r.computer_name.length<=15?'✓ valid name ('+r.computer_name.length+'/15)':'⚠ too long'}
async function preHash(){const r=await api('/api/preinstall','POST',{action:'hash-csv',serial:$('#ps').value,hardware_hash:$('#phash').value,group_tag:$('#pgt').value});
 const a=document.createElement('a');a.href='data:text/csv;charset=utf-8,'+encodeURIComponent(r.csv);a.download='AutopilotHWID.csv';a.click()}
async function preSubmit(){const r=await api('/api/preinstall','POST',{action:'submit',checklist:checklistForm()});
 $('#pout').textContent=r.error||(r.checklist.summary.join('\\n')+'\\nSaved on this Rescue host'+(r.hash_saved?' + hash CSV (sensitive)':'')+'. Send checklist to KirraDeploy host, then start installation.')}
async function preIntuneConnect(){const r=await api('/api/preinstall','POST',{action:'intune-connect',client_id:$('#pclient').value});$('#pintout').textContent=r.error||(r.guide+'\\nPOST '+r.url)}
async function preIntunePush(){const r=await api('/api/preinstall','POST',{action:'intune-push',serial:$('#ps').value,hardware_hash:$('#phash').value,group_tag:$('#pgt').value});$('#pintout').textContent=r.error||(r.flow.message+'\\nPush: '+r.push.method+' '+r.push.url+'\\nReady when: '+r.status.ready_when)}
async function preBundle(){if(!adminPwCheck('plocalpw','plocalpw2'))return;const dest=exportKind()=='server'?$('#pexpfolder').value:'';
 const r=await api('/api/preinstall','POST',{action:dest?'export-bundle':'boot-bundle',checklist:checklistForm(),windows_iso:$('#piso').value,dest:dest,...adminPwBody(),kirrawatch_token:kirraTokenVal('p')});
 if(r.error){$('#pout').textContent=r.error;return}
 const a=document.createElement('a');a.href='data:text/xml;charset=utf-8,'+encodeURIComponent(r.bundle.files['autounattend.xml']);a.download='autounattend.xml';a.click();
 $('#pout').textContent=r.checklist.summary.join('\\n')+'\\n\\nFiles: '+Object.keys(r.bundle.files).concat(r.bundle.binary_files||[]).join(', ')+'\\n'+(r.written?'Exported: '+r.written.join(', ')+'\\n':'')+'Launch:\\n'+Object.values(r.bundle.launch).join('\\n')+'\\n'+r.bundle.offline}

let THISFILES=[],CURREMOTE='';
function thisPick(files){THISFILES=files;$('#thislist').innerHTML='<div class=filegrid>'+files.map(f=>`<div class=filecard><div style="font-size:30px">${/\.(jpg|png|gif|webp)$/i.test(f.name)?'🖼':/\.(mp4|mkv|mov)$/i.test(f.name)?'🎬':'📄'}</div><b>${esc(f.webkitRelativePath||f.name)}</b><br><span class=muted>${Math.round(f.size/1024)} KB</span>${/\.(jpg|png|gif|webp)$/i.test(f.name)?`<br><img src="${URL.createObjectURL(f)}" style="max-width:100%;border-radius:8px">`:''}</div>`).join('')+'</div>'}
async function thisFiles(){if(window.showOpenFilePicker){try{const hs=await showOpenFilePicker({multiple:true});const fs=[];for(const h of hs)fs.push(await h.getFile());thisPick(fs);return}catch(e){if(e.name=='AbortError')return}}$('#thisfile').click()}
async function thisFolder(){if(window.showDirectoryPicker){try{const dh=await showDirectoryPicker();const fs=[];async function walk(d,pre){for await(const e of d.values()){if(e.kind=='file'){const f=await e.getFile();fs.push(f)}else if(fs.length<500)await walk(e,pre+e.name+'/')}}await walk(dh,'');thisPick(fs);return}catch(e){if(e.name=='AbortError')return}}$('#thisdir').click()}
async function thisUpload(){const dest=$('#thisdest').value.trim();if(!dest)return kirraAlert('Enter destination folder on the logged-in device first');
 if(!THISFILES.length)return kirraAlert('Pick files or a folder from this computer first');
 let done=0;for(const f of THISFILES){await new Promise(res=>{const xhr=new XMLHttpRequest();
  xhr.open('POST','/api/browse/upload?dest='+encodeURIComponent(dest)+'&name='+encodeURIComponent(f.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable){const pc=Math.round((done+e.loaded/e.total)/THISFILES.length*100);
   $('#thisprog').innerHTML=progBar(pc,'Copying '+f.name)}};
  xhr.onload=()=>{let d={};try{d=JSON.parse(xhr.responseText)}catch(e){}
   $('#thisprog').innerHTML=progBar(Math.round((done+1)/THISFILES.length*100),d.error?('⚠ '+d.error):('✓ '+d.path));res()};
  xhr.onerror=()=>{kirraAlert('Copy failed: '+f.name);res()};xhr.send(f)});done++}
 toast('Copy to destination finished — see Log Viewer')}
async function remoteAdd(cat){const b=cat=='network'
 ?{name:$('#nrname').value,type:$('#nrtype').value,params:{host:$('#nrhost').value,url:$('#nrhost').value,user:$('#nruser').value,pass:$('#nrpass').value,port:$('#nrport').value}}
 :{name:$('#crname').value,type:$('#crtype').value,params:{token:$('#crtoken').value,access_key_id:$('#crkey').value,secret_access_key:$('#crsecret').value,client_secret:$('#crsecret').value,endpoint:$('#crendpoint').value,region:$('#crendpoint').value,provider:'Other'}};
 const d=await api('/api/browse/remotes','POST',b);kirraAlert(d.error||('Remote saved: '+d.remote.name+'. '+d.note));if(!d.error)show('browse')}
async function remoteTest(n){const d=await api('/api/browse/remote/test','POST',{name:n});kirraAlert(d.error||d.message)}
async function remoteDelete(n){if(!await kirraConfirm('Delete remote '+n+'? Files on the remote are not touched.'))return;
 const d=await api('/api/browse/remotes/delete','POST',{name:n});kirraAlert(d.error||('Deleted '+d.deleted));show('browse')}
async function remoteBrowse(n,path){CURREMOTE=n;$('#rpath').value=path||'';
 const d=await api('/api/browse/remote/list','POST',{name:n,path:path||''});
 $('#rlist').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:`<p class=muted>${esc(n)}:/${esc(d.path)}</p><div class=filegrid>`+
  d.items.map(i=>`<div class=filecard draggable=true ondragstart="event.dataTransfer.setData('text/kirra-file','${esc(i.rel)}')"><div style="font-size:30px">${i.dir?'📁':'📄'}</div><b>${esc(i.name)}</b><br><span class=muted>${i.dir?'folder':Math.round(i.size/1024)+' KB'}</span><br>
  ${i.dir?`<button class=btn data-rp="${esc(i.rel)}" onclick="remoteBrowse(CURREMOTE,this.dataset.rp)">Open</button>`:`<a style="color:#2ee6a8" href="/api/browse/remote/download?remote=${encodeURIComponent(n)}&path=${encodeURIComponent(i.rel)}">⬇ Download here</a>`}
  <button class=btn data-rp="${esc(i.rel)}" onclick="remoteTransfer(this.dataset.rp,'download')">Copy to device</button></div>`).join('')+'</div>'}
async function remoteTransfer(path,dir){const dest=dir=='download'?$('#rdown').value.trim():$('#rup').value.trim();
 if(!dest)return kirraAlert(dir=='download'?'Enter Download to folder first':'Enter Upload local file first');
 const d=await api('/api/browse/remote/transfer','POST',{name:CURREMOTE,path:path,dest:dest,direction:dir});
 if(d.error)return kirraAlert(d.error);$('#rprog').innerHTML=progBar(1,'Transfer started');pollJobs();
 const iv=setInterval(async()=>{const j=await api('/api/jobs');const job=j.jobs.find(x=>x.id==d.id);
  if(!job){clearInterval(iv);return}$('#rprog').innerHTML=progBar(job.progress,job.status);
  if(job.status!='running'){clearInterval(iv);toast('Remote transfer '+job.status)}},1500)}

function browseMount(m){show('browse').then(()=>{$('#root').value=m;browse()})}
async function smart(n,el){el.textContent='Checking…';const d=await api('/api/smart?name='+encodeURIComponent(n));
 const col=d.verdict=='Good'?'#2ee6a8':d.verdict=='Caution'?'#f2b63c':'#ff6b6b';
 el.outerHTML=`<span class=chip style="border-color:${col};color:${col}">♥ SMART: ${esc(d.verdict)}</span>
 ${d.temperature!=null?`<span class=chip>🌡 ${d.temperature}°C</span>`:''}
 ${d.power_on_hours!=null?`<span class=chip>⏱ ${d.power_on_hours} h</span>`:''}
 <br><span class=muted>${d.reasons.map(esc).join('<br>')}</span>`}
async function browse(){const d=await api('/api/browse','POST',{root:$('#root').value,rel:$('#rel').value});
 $('#blist').innerHTML=d.error?`<p class=bad>${esc(d.error)}</p>`:`<div class=filegrid>${(d.items||[]).map(i=>`<div class=filecard><div style="font-size:30px">${i.dir?'📁':/\.(jpg|png|gif|webp)$/i.test(i.name)?'🖼':/\.(mp4|mkv|mov)$/i.test(i.name)?'🎬':/\.(mp3|wav)$/i.test(i.name)?'🎵':/\.pdf$/i.test(i.name)?'📕':'📄'}</div><b>${esc(i.name)}</b><br><span class=muted>${i.dir?'folder':Math.round(i.size/1024)+' KB'}</span><br>${i.dir?`<button class=btn data-rel="${esc(i.rel)}" onclick="$('#rel').value=this.dataset.rel;browse()">Open</button>`:`<a style="color:#2ee6a8" href="/api/extract?root=${encodeURIComponent($('#root').value)}&rel=${encodeURIComponent(i.rel)}">⬇ Extract</a>`}</div>`).join('')}</div>`}
async function job(kind){const b=kind=='image'?{kind,source:$('#isrc').value,dest:$('#idest').value}:{kind,source:$('#csrc').value,dest:$('#cdest').value,confirm:$('#conf').value};
 const d=await api('/api/job','POST',b);kirraAlert(d.error||('Job started: '+d.id));pollJobs()}

async function imgLibrary(){const root=$('#rlib').value.trim();const d=await api('/api/image/library','POST',{roots:root?[root]:null});
 $('#rliblist').innerHTML='<div class=filegrid>'+((d.images||[]).map(i=>`<div class=filecard><div style="font-size:30px">💾</div><b>${esc(i.name)}</b><br><span class=chip>${esc(i.format)}${i.compression?'+'+esc(i.compression):''}</span><span class=chip>${esc(i.size_human)}</span><br><span class=muted>${esc(i.path)}</span><br><button class=btn data-img="${esc(i.path)}">Select + inspect</button></div>`).join('')||'<p class=muted>No images found in library folders</p>')+'</div>';
 document.querySelectorAll('[data-img]').forEach(b=>b.onclick=()=>{$('#rimg2').value=b.dataset.img;imgInspect()})}
async function imgInspect(){const d=await api('/api/image/browse','POST',{path:$('#rimg2').value});
 $('#rinfo').textContent=d.error||JSON.stringify(d,null,1)}
function imgBody(){return {path:$('#rimg2').value,dest:$('#rdest2').value,confirm:$('#rconf').value,expand:$('#rexpand').checked,boot_fix:$('#rboot').checked,shrink_ack:$('#rshrink').checked}}
async function imgPlan(){const d=await api('/api/image/restore-plan','POST',imgBody());$('#rout').textContent=d.error||JSON.stringify(d,null,1)}
async function imgRestore(){if(!await kirraConfirm('Restore image to selected disk? Destination will be overwritten.'))return;
 const d=await api('/api/image/restore','POST',imgBody());kirraAlert(d.error||('Restore started: '+d.id));pollJobs()}
async function imgConvert(){const d=await api('/api/image/convert','POST',{source:$('#cimg').value||$('#rimg2').value,dest:$('#cdest2').value,format:$('#cfmt').value});
 $('#rout').textContent=d.error||JSON.stringify(d,null,1)}
let JOBPREV={};
function jobSpeed(j){const now=Date.now(),prev=JOBPREV[j.id];JOBPREV[j.id]={t:now,p:j.progress||0};
 if(!prev||j.status!='running')return '';
 const dp=(j.progress||0)-prev.p,dt=(now-prev.t)/1000;
 if(dp<=0||dt<=0)return 'working…';
 const rate=dp/dt;return rate.toFixed(1)+'%/s · ETA '+Math.max(0,Math.round((100-(j.progress||0))/rate))+'s'}

let POSTAPPS=[],POSTALLOWED=[],POSTPATCH=[];
function postAppFilter(){const q=($('#postappq')||{}).value||'',cat=($('#postappcat')||{}).value||'';
 const el=$('#postapps');if(!el)return;
 el.innerHTML=POSTAPPS.filter(a=>(!cat||a.category==cat)&&a.name.toLowerCase().includes(q.toLowerCase()))
 .map((a,i)=>`<label class=gauge style="text-align:left"><input type=checkbox class=postuninstall value="${POSTAPPS.indexOf(a)}" ${a.protected?'disabled':''}> <b>${esc(a.name)}</b><br><small>${esc(a.category)} · ${esc(a.source)} ${esc(a.version||'')} ${a.protected?'· 🛡 protected':''}</small></label>`).join('')||'<p class=muted>No apps detected here — run portable on the Windows PC.</p>'}
function postPatchFilter(){const q=($('#postpatchq')||{}).value||'';const el=$('#postpatchlist');if(!el)return;
 el.innerHTML=POSTPATCH.filter(a=>a.name.toLowerCase().includes(q.toLowerCase()))
 .map(a=>`<label class=gauge style="text-align:left"><input type=checkbox class=postpatchpick value="${POSTPATCH.indexOf(a)}" checked> <b>${esc(a.name)}</b><br><small>${esc(a.version)} → ${esc(a.available)} · ${esc(a.category)} · ${esc(a.id)}</small></label>`).join('')||'<p class=muted>No app updates listed here — run portable on the Windows PC, or tick Patch ALL.</p>'}
function postPatchAll(on){document.querySelectorAll('.postpatchpick').forEach(e=>e.checked=on)}
function postBody(){return {restore_point:$('#postrestore').checked,debloat:debloatSelection('post'),
 customize:customizeSelection('post'),essential8:essential8Selection('post'),
 kirrasecure:kirraSecureSelection('post'),kirraapps:kirraAppsSelection('post'),
 install:[...document.querySelectorAll('.postinstallapp:checked')].map(e=>POSTALLOWED[+e.value]),patch_apps:$('#postpatch').checked,patch_pick:[...document.querySelectorAll('.postpatchpick:checked')].map(e=>POSTPATCH[+e.value]),patch_schedule:{enabled:$('#postsched').checked,frequency:$('#postschedfreq').value,day:$('#postschedday').value,time:$('#postschedtime').value},
 uninstall:[...document.querySelectorAll('.postuninstall:checked')].map(e=>POSTAPPS[+e.value]),
 intune:document.querySelector('input[name=postint]:checked').value,group_tag:$('#postgt').value}}
async function postPlan(){const d=await api('/api/postinstall','POST',{action:'plan',...postBody()});
 $('#postout').textContent=d.error||d.policy.summary+'\\n\\n'+d.policy.steps.join('\\n')}
async function postScript(){const d=await api('/api/postinstall','POST',{action:'script',...postBody()});
 if(d.error)return kirraAlert(d.error);const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([d.script],{type:'text/plain'}));a.download='post-install.ps1';a.click()}
async function postApply(){if(!await kirraConfirm('Apply Post-Install on THIS PC? Restore point first if ticked. Admin/UAC may prompt.'))return;
 const d=await api('/api/postinstall','POST',{action:'apply',...postBody()});
 if(d.error)return kirraAlert(d.error);
 const iv=setInterval(async()=>{const j=await api('/api/jobs');const job=(j.jobs||[]).find(x=>x.id==d.id);
  if(!job){clearInterval(iv);return}$('#postprog').innerHTML=progBar(job.progress,'Post-Install '+job.status);
  $('#postout').textContent=(job.log||[]).join('\\n');if(job.status!='running')clearInterval(iv)},1500)}
async function pollJobs(){const d=await api('/api/jobs');const el=$('#jobs');
 if(el)el.innerHTML=d.jobs.map(j=>`<div class=card><b>${esc(j.kind)}</b> ${esc(j.source)} → ${esc(j.dest)} — <b class="${j.status=='error'?'bad':j.status=='done'?'good':'caution'}">${esc(j.status)}</b>
 ${progBar(j.progress,j.status=='running'?jobSpeed(j):j.status)}
 <details><summary class=muted>Job log</summary><pre>${esc((j.log||[]).join('\\n'))}</pre></details></div>`).join('')||'<div class=card muted>No jobs yet — image, clone, restore and surface scans show live progress here and in the bottom task bar.</div>';
 const run=d.jobs.find(j=>j.status=='running');
 $('#pill').textContent=run?`⏳ ${run.kind} ${Math.round(run.progress||0)}%`:'Ready';
 const tp=$('#taskprog'),tj=$('#taskjob');
 if(run){tp.style.display='';tp.querySelector('i').style.width=(run.progress||0)+'%';
  tp.querySelector('span').textContent=Math.round(run.progress||0)+'%';
  tj.textContent=`⏳ ${run.kind}: ${run.source} → ${run.dest}`}
 else{tp.style.display='none';tj.textContent=d.jobs.length?('Last job: '+d.jobs[d.jobs.length-1].kind+' '+d.jobs[d.jobs.length-1].status):'No jobs'}
 if(run)setTimeout(pollJobs,2000)}
setInterval(()=>{if(document.querySelector('#who').textContent)pollJobs()},5000);
async function vssPlan(){const d=await api('/api/windows/vss-plan','POST',{source:$('#wsrc').value});$('#wout').textContent=JSON.stringify(d,null,1)}
async function partPlan(){const d=await api('/api/windows/partition-plan','POST',{action:$('#wact').value,confirm:$('#wconf').value,params:{disk_number:+$('#wdisk').value,partition_number:+$('#wpart').value,drive_letter:$('#wletter').value,label:$('#wlabel').value,filesystem:$('#wfs').value,size_bytes:+$('#wsize').value}});$('#wout').textContent=JSON.stringify(d,null,1)}
async function trimVol(){const d=await api('/api/windows/trim','POST',{drive_letter:$('#wtrim').value});$('#wout').textContent=JSON.stringify(d,null,1)}
async function winJob(kind){const d=await api('/api/windows/'+kind,'POST',{source:$('#wbsrc').value,confirm:$('#wwipe').value});kirraAlert(d.error||('Job started: '+d.id))}
function bootSelect(){const r=document.querySelector('input[name=bsel]:checked');if(!r)return;$('#bdisk').value=r.value;const el=$('#bselected');if(el)el.innerHTML='✅ Selected USB: <b>'+esc(r.dataset.model)+'</b> · Serial <b>'+esc(r.dataset.serial)+'</b> · '+esc(r.value)+' — now Step 3: type ERASE + serial, then Create.';['bconf','bserial'].forEach(id=>{const x=document.getElementById(id);if(x)x.disabled=false});document.querySelectorAll('#boot-step3 + div button').forEach(b=>b.disabled=false);toast('USB selected: '+r.value)}
async function bootPlan(){const d=await api('/api/bootusb/plan','POST',{path:$('#bdisk').value,confirm:$('#bconf').value,serial:$('#bserial').value});$('#bout').textContent=JSON.stringify(d,null,1)}
async function bootCreate(){if(!await kirraConfirm('Create KirraBoot USB? The WHOLE selected USB disk will be erased.'))return;
 const d=await api('/api/bootusb/create','POST',{path:$('#bdisk').value,confirm:$('#bconf').value,serial:$('#bserial').value});
 if(d.error)return kirraAlert(d.error);toast('KirraBoot create started — watch progress');pollJobs()}
async function bootIsos(){const root=$('#broot');if(!root||!root.value.trim())return;
 const d=await api('/api/bootusb/isos','POST',{root:root.value});
 if(d.error){$('#blist2').innerHTML=esc(d.error);return}
 $('#blist2').innerHTML=`<p class=muted>${d.kirraboot?'🛡 KirraBoot USB':'Folder'} · ISO folder: ${esc(d.iso_folder)} · <b>${esc(d.free.free_human)} free</b> of ${esc(d.free.total_human)}</p>
  ${d.free.total_bytes?progBar(100-d.free.free_bytes/d.free.total_bytes*100,'USB used'):''}<div class=filegrid>`+
  (d.isos.map(i=>`<div class=filecard><div style="font-size:30px">💿</div><b>${esc(i.rel)}</b><br><span class=chip>${esc(i.size_human)}</span><span class=chip>${esc(i.kind)}</span>${i.persistence?'<span class=chip>persistence: '+esc(i.persistence.name)+'</span>':''}<br>
   <button class=btn data-del="${esc(i.rel)}">Delete</button>
   <button class=btn data-persist="${esc(i.rel)}">+ Persistence 4GB</button></div>`).join('')+'</div>'||'<p class=muted>No ISOs yet — drag .iso files into the ISO folder</p>');
 const bm=$('#bmenu');if(bm)bm.innerHTML='<div class=card style="background:#160a2e"><b>🛡 KirraBoot menu</b>'+(d.isos.length?d.isos.map(i=>`<p>▶ ${esc(i.rel)} <span class=chip>${esc(i.size_human)}</span>${i.persistence?'<span class=chip>persistence</span>':''}</p>`).join(''):'<p class=muted>No ISOs yet — add one in Step 4</p>')+'<p class=muted>↻ Reboot · ⏻ Shutdown</p></div>';
 document.querySelectorAll('[data-del]').forEach(b=>b.onclick=()=>bootDel(b.dataset.del));
 document.querySelectorAll('[data-persist]').forEach(b=>b.onclick=()=>bootPersist(b.dataset.persist))}
async function bootUpload(files){const root=$('#broot').value.trim();
 if(!root)return kirraAlert('Enter the KIRRA_ISOS mount first (e.g. /mnt/usb or T:\\), then drop ISOs');
 for(const f of files){if(!f.name.toLowerCase().endsWith('.iso')){kirraAlert(f.name+': only .iso files');continue}
  await new Promise(res=>{const xhr=new XMLHttpRequest();
   xhr.open('POST','/api/bootusb/upload?root='+encodeURIComponent(root)+'&name='+encodeURIComponent(f.name));
   xhr.upload.onprogress=e=>{if(e.lengthComputable){const pc=Math.round(e.loaded/e.total*100);
     $('#bupbar').style.width=pc+'%';$('#bupmsg').textContent='Copying '+f.name+' — '+pc+'%'}};
   xhr.onload=()=>{let d={};try{d=JSON.parse(xhr.responseText)}catch(e){}
     $('#bupmsg').textContent=d.error?('⚠ '+f.name+': '+d.error):('✓ '+d.rel+' copied, sha256 '+d.sha256.slice(0,12)+'…');
     if(d.error)kirraAlert(d.error);res()};
   xhr.onerror=()=>{kirraAlert('Upload failed: '+f.name);res()};
   xhr.send(f)})}
 bootIsos()}
async function bootAdd(){const d=await api('/api/bootusb/add','POST',{root:$('#broot').value,source:$('#biso').value});kirraAlert(d.error||('Added '+d.rel+' sha256 '+d.sha256.slice(0,12)+'…'));bootIsos()}
async function bootDel(n){if(!await kirraConfirm('Delete '+n+' from boot USB?'))return;const d=await api('/api/bootusb/delete','POST',{root:$('#broot').value,name:n});kirraAlert(d.error||('Deleted '+d.deleted));bootIsos()}
async function bootPersist(n){const d=await api('/api/bootusb/persistence','POST',{root:$('#broot').value,iso:n,size_mb:4096});kirraAlert(d.error||(d.sidecar+' — '+d.note));bootIsos()}
async function bootSync(){const d=await api('/api/bootusb/sync','POST',{root:$('#broot').value});$('#bout').textContent=d.error||d.message;bootIsos()}
async function loadDl(){const d=await api('/api/downloads');const el=$('#dl');if(el)el.innerHTML=d.downloads.map(x=>x.file?`<p>${esc(x.label)}: <a style="color:#2ee6a8" href="/downloads/${encodeURIComponent(x.file)}">${esc(x.file)}</a> (${Math.round(x.size/1024)} KB)</p>`:`<p>${esc(x.label)}: <span class=muted>build pending</span></p>`).join('')}
async function token(){if(!await kirraConfirm('Generate NEW token? Old token stops immediately.'))return;const d=await api('/api/token','POST',{});$('#tok').textContent=d.token;$('#tokstatus').textContent='shown once, auto-hides in 60s';setTimeout(tokHide,60000)}
function tokHide(){const e=$('#tok');if(e)e.textContent='';const st=$('#tokstatus');if(st)st.textContent='hidden'}
async function tokCopy(){const v=$('#tok').textContent;if(!v)return toast('No token shown — generate first');await navigator.clipboard.writeText(v);toast('Token copied')}
async function portLock(v){const d=await api('/api/portable-lock','POST',{lock:v});kirraAlert(d.error||(v?'Portable lock ON — login required next open (create admin if first time)':'Portable lock off — portable opens with no login, local-only'))}
async function saveAcl(){const d=await api('/api/settings','POST',{allow:$('#allow').value,deny:$('#deny').value});kirraAlert(d.error||'ACL saved')}
tabs();$('#diskrail').innerHTML='<h3>💽 Detected HDD / disks</h3><p class=muted>⏳ Detecting disks…</p>';$('#main').innerHTML=skeleton('KirraRescue');
(async()=>{const me=await api('/api/me');if(me.error){$('#main').innerHTML=loadErr('dashboard',me);return}if(!me.user){$('#main').innerHTML=`<div class=card><h2>${me.setup?'Create admin account':'Sign in'}</h2>
 <input id=u placeholder="Username" autocomplete=username><input id=p type=password placeholder="Password" autocomplete=${me.setup?'new-password':'current-password'}>
 ${me.setup?'<input id=p2 type=password placeholder="Confirm password" autocomplete=new-password>':'<input id=otp placeholder="2FA code (only if enabled)" inputmode=numeric>'}
 <button class=btn onclick="login(${me.setup})">${me.setup?'Create + sign in':'Sign in'}</button>
 ${me.setup?'<p class=guide>After creating, you get 10 recovery codes shown ONCE - save them. Forgot-password rescue. No backdoor, no default password.</p>':`<p><button class=btn onclick="document.getElementById('forgot').style.display='block'">Forgot password?</button></p><div id=forgot style="display:none"><h3>Reset password</h3><p class=muted>Recovery/backup code, 2FA code, or one-use reset file token from USB/share (console-created, 15 min). KirraNAS admin can also reset via SSO. Nothing set up + no physical access = no reset, by design.</p><input id=fu placeholder="Username"><input id=fcode placeholder="Recovery code / 2FA code / reset token"><label class=chip><input type=checkbox id=ffile> Reset file on USB/share (KIRRA-ADMIN-RESET.txt)</label><input id=fnew type=password placeholder="New password (8+)"><input id=fnew2 type=password placeholder="Confirm new password"><button class=btn onclick="forgotPw()">Reset password</button></div>`}
 <p class=muted>Or open from KirraNAS Installed Apps - Continue with KirraNAS (SSO).</p>${essential8Card()}</div>`;tabs();return}
 $('#who').textContent=me.user;const _hr=hashRoute();show(_hr[0],_hr[1]);
 api('/api/preinstall').then(c=>{if(c&&c.boot_mode&&cur=='dashboard'&&!location.hash)show('preinstall')}).catch(()=>{})})();
async function login(setup){if(setup&&$('#p').value!=$('#p2').value)return kirraAlert('Passwords do not match');const d=await api(setup?'/api/setup':'/api/login','POST',{user:$('#u').value,password:$('#p').value,otp:$('#otp')?$('#otp').value:''});if(d.error)kirraAlert(d.error);else{if(d.recovery_codes)await kirraAlert('SAVE THESE RECOVERY CODES NOW — shown once, each works once:\\n\\n'+d.recovery_codes.join('\\n'));location.reload()}}
async function forgotPw(){if($('#fnew').value!=$('#fnew2').value)return kirraAlert('New passwords do not match');const d=await api('/api/forgot-password','POST',{user:$('#fu').value,code:$('#fcode').value,reset_file:$('#ffile').checked,new_password:$('#fnew').value});await kirraAlert(d.error||'Password reset — sign in with the new password'+(d.recovery_codes?'\\n\\nNEW recovery codes (save, shown once):\\n'+d.recovery_codes.join('\\n'):''));if(!d.error)location.reload()}
async function acctAction(act){const d=await api('/api/account','POST',{action:act,password:$('#curpw')?$('#curpw').value:'',new_password:$('#newpw')?$('#newpw').value:'',otp:$('#totpcode')?$('#totpcode').value:''});if(d.error)return kirraAlert(d.error);let m=d.message||'Done';if(d.recovery_codes)m+='\\n\\nRecovery codes — save now, shown once:\\n'+d.recovery_codes.join('\\n');if(d.totp_uri)m+='\\n\\nAdd to authenticator app:\\n'+d.totp_uri+'\\nSecret: '+d.totp_secret+'\\nThen enter a code below and press Confirm 2FA.';await kirraAlert(m);if(act=='totp-confirm'||act=='change-password')location.reload()}
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_body(self, code, body, ctype="application/json", headers=None):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def json(self, obj, code=200, headers=None): self.send_body(code, json.dumps(obj), headers=headers)
    def body(self):
        try: return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except Exception: return {}
    def user(self):
        if portable_no_login() and _loopback(self.client_address[0]):
            return "portable"
        tok = ""
        for part in (self.headers.get("Cookie") or "").split(";"):
            if part.strip().startswith("kr_session="): tok = part.strip()[11:]
        return SESSIONS.get(tok)
    def acl_ok(self, user):
        acl = load_cfg().get("acl", {})
        if user in acl.get("deny", []): return False
        return not acl.get("allow") or user in acl["allow"]
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path in ("/health", "/api/health"): return self.json({"ok": True, "app": "KirraRescue", "version": VERSION, "portable": PORTABLE, "no_login": portable_no_login()})
        if u.path in ("/icon.png", "/favicon.ico"):
            for p in [pathlib.Path(__file__).parent / "assets/icon.png", pathlib.Path(__file__).parent / "icon.png"]:
                if p.exists(): return self.send_body(200, p.read_bytes(), "image/png")
            return self.send_body(404, b"", "image/png")
        if u.path in ("/", "/index.html", "/index", "/home"):
            return self.send_body(200, PAGE.replace("__VER__", VERSION), "text/html; charset=utf-8")
        if u.path == "/sso":
            cfg = load_cfg(); user = q.get("user", [""])[0]; tok = q.get("token", [""])[0]
            if cfg.get("token_hash") and hmac.compare_digest(hashlib.sha256(tok.encode()).hexdigest(), cfg["token_hash"]) and self.acl_ok(user):
                sid = secrets.token_hex(16); SESSIONS[sid] = user
                journal("SSO sign-in", "via KirraNAS", user)
                return self.send_body(302, b"", headers={"Location": "/", "Set-Cookie": f"kr_session={sid}; HttpOnly; Path=/; SameSite=Lax"})
            return self.json({"error": "SSO refused (bad token or ACL)"}, 403)
        user = self.user()
        if u.path == "/api/me":
            return self.json({"user": user, "setup": (not portable_no_login()) and not load_cfg().get("users"), "portable": PORTABLE, "no_login": portable_no_login(), "portable_lock": portable_lock()})
        if not user: return self.json({"error": "Sign in first"}, 401)
        if u.path == "/api/disks":
            expert = q.get("expert", ["0"])[0] == "1"
            disks = list_disks(expert, force=q.get("fresh", ["0"])[0] == "1")
            events = check_hotplug([d for d in disks if not d.get("virtual")])
            return self.json({"disks": disks, "added": events["added"], "removed": events["removed"]})
        if u.path == "/api/dashboard":
            return self.json({"disks": list_disks(), "jobs": list(JOBS.values()), "nas_url": load_cfg().get("nas_url", "")})
        if u.path == "/api/storage":
            if not _store: return self.json({"error": "storage module missing"}, 500)
            return self.json({"disks": list_disks(), "storage": _store.discover(),
                              "queue": PLAN_QUEUE.list() if PLAN_QUEUE else []})
        if u.path == "/api/smart": return self.json(smart_verdict(q.get("name", [""])[0]))
        if u.path == "/api/logs": return self.json({"logs": read_journal()})
        if u.path == "/api/browse/sources":
            if not _bsrc: return self.json({"error": "browse sources module missing"}, 500)
            return self.json({"disks": list_disks(), "remotes": _bsrc.list_remotes(DATA),
                              "rclone": _bsrc.status(DATA)})
        if u.path == "/api/browse/remote/download":
            if not _bsrc: return self.json({"error": "browse sources module missing"}, 500)
            name, path = q.get("remote", [""])[0], q.get("path", [""])[0]
            err = _bsrc._known(DATA, name) or _bsrc.validate_remote_path(path)
            if err: return self.json({"error": err}, 400)
            r, errd = _bsrc._run(DATA, ["cat", name + ":" + path.strip("/")], timeout=300)
            if errd: return self.json(errd, 400)
            journal("Remote download", name + ":" + path, user)
            return self.send_body(200, r.stdout.encode() if isinstance(r.stdout, str) else r.stdout,
                                  "application/octet-stream",
                                  {"Content-Disposition": f'attachment; filename="{quote(pathlib.PurePosixPath(path).name)}"'})
        if u.path == "/api/jobs": return self.json({"jobs": list(JOBS.values())})
        if u.path == "/api/settings":
            _c = load_cfg(); _r = _c.get("users", {}).get(user, {})
            return self.json({"acl": _c.get("acl", {"allow": [], "deny": []}),
                              "recovery_codes_left": _acct.recovery_codes_left(_r) if _acct else 0,
                              "totp_enabled": bool(_r.get("totp_secret")), "portable": PORTABLE, "no_login": portable_no_login(), "portable_lock": portable_lock()})
        if u.path == "/api/downloads": return self.json({"downloads": download_list()})
        if u.path == "/api/postinstall":
            if not _post: return self.json({"error": "postinstall module missing"}, 500)
            return self.json(_post.catalogue())
        if u.path == "/api/postinstall/apps":
            if not _post: return self.json({"error": "postinstall module missing"}, 500)
            return self.json(_post.installed_apps())
        if u.path == "/api/postinstall/patchable":
            if not _post: return self.json({"error": "postinstall module missing"}, 500)
            return self.json(_post.patchable_apps())
        if u.path == "/api/oem":
            if not _oem: return self.json({"error": "OEM Builder module missing"}, 500)
            return self.json(_oem.overview(DATA, _wiso.tool_status() if _wiso else {}))
        if u.path == "/api/preinstall":
            if not _pre: return self.json({"error": "preinstall module missing"}, 500)
            cat = _pre.catalogue(); cat["device"] = _pre.detect_device()
            if _wiso:
                cat["iso"] = {"roots": _wiso.safe_roots(DATA),
                              "tools": _wiso.tool_status(),
                              "custom_options": _wiso.CUSTOM_OPTIONS,
                              "export_kinds": list(_wiso.EXPORT_KINDS)}
            if _bsrc:
                cat["remotes"] = _bsrc.list_remotes(DATA)
                cat["rclone"] = _bsrc.status(DATA)
            if _portable:
                cat["portable"] = _portable.manifest(VERSION)
            if _pimg:
                cat["images"] = _pimg.slot_status(DATA)
            if _pdrv:
                cat["drivers"] = _pdrv.status(DATA)
            if _kapp:
                cat["kirraapps"] = _kapp.status(DATA)
            if _e8:
                cat["essential8"] = _e8.catalogue()
            if _ks:
                cat["kirrasecure"] = _ks.catalogue()
            return self.json(cat)
        if u.path == "/api/preinstall/image":
            if not _pimg: return self.json({"error": "image module missing"}, 500)
            f = _pimg.slot_file(DATA, q.get("slot", [""])[0], q.get("fmt", ["jpg"])[0])
            if not f: return self.json({"error": "No image stored in that slot yet"}, 404)
            return self.send_body(200, f.read_bytes(),
                                  "image/jpeg" if f.suffix == ".jpg" else "image/bmp" if f.suffix == ".bmp" else "image/png",
                                  {"Cache-Control": "no-store"})
        if u.path == "/api/preinstall/download":
            name = pathlib.Path(q.get("file", [""])[0]).name
            f = DATA / "exports" / name
            if name and f.exists():
                journal("Export download to this computer", name, user)
                return self.send_body(200, f.read_bytes(), "application/octet-stream",
                                       {"Content-Disposition": f'attachment; filename="{quote(name)}"'})
            return self.json({"error": "Export file not found - build it first"}, 404)
        if u.path == "/api/bootusb/capabilities":
            return self.json(_boot.capabilities() if _boot else {"error": "boot module missing"})
        if u.path == "/api/windows/capabilities":
            return self.json(_win.capabilities() if _win else {"windows": False, "native": [], "nas_or_boot_iso_only": []})
        if u.path.startswith("/downloads/"):
            name = pathlib.Path(u.path).name
            f = DOWNLOADS / name
            if f.exists() and f.parent == DOWNLOADS:
                return self.send_body(200, f.read_bytes(), "application/octet-stream",
                                       {"Content-Disposition": f'attachment; filename="{quote(name)}"'})
            return self.json({"error": "Build pending - file not built yet"}, 404)
        if u.path == "/api/recovery/tools":
            return self.json(_recovery.tool_status() if _recovery else {"error": "recovery module missing"})
        if u.path == "/api/recovery/scans":
            ids = {x.stem for x in (DATA / "scans").glob("*.json")} if (DATA / "scans").exists() else set()
            return self.json({"scans": [get_scan(i).to_dict() for i in sorted(ids | set(SCANS)) if get_scan(i)]})
        if u.path == "/api/recovery/scan":
            scan = get_scan(q.get("id", [""])[0])
            if not scan: return self.json({"error": "Scan session not found"}, 404)
            d = scan.to_dict(); needle = q.get("q", [""])[0].lower()
            d["found"] = [x for x in scan.found if needle in (x["name"] + x["ext"] + x["category"]).lower()][:1000]
            return self.json(d)
        if u.path == "/api/recovery/export":
            scan = get_scan(q.get("id", [""])[0])
            if not scan: return self.json({"error": "Scan session not found"}, 404)
            journal("Recovery scan session exported", scan.source, user)
            return self.send_body(200, json.dumps(scan.export(), indent=1),
                                  headers={"Content-Disposition": f'attachment; filename="kirrarescue-scan-{scan.id}.json"'})
        if u.path == "/api/recovery/preview":
            scan = get_scan(q.get("id", [""])[0])
            if not scan: return self.json({"error": "Scan session not found"}, 404)
            try:
                item, data = scan.preview(q.get("file", ["0"])[0])
            except Exception as e: return self.json({"error": str(e)}, 400)
            ctype = {"jpg": "image/jpeg", "png": "image/png", "gif": "image/gif",
                     "bmp": "image/bmp", "webp": "image/webp", "pdf": "application/pdf"}.get(item["ext"], "application/octet-stream")
            return self.send_body(200, data, ctype,
                                   {"Content-Disposition": f'inline; filename="{item["name"]}"'})
        if u.path == "/api/extract":
            try:
                root, rel = q.get("root", [""])[0], q.get("rel", [""])[0]
                info = safe_browse(root, rel)
                if not info.get("file"): return self.json({"error": "Not a file"}, 400)
                p = pathlib.Path(info["path"]); journal("Extract", str(p), user)
                return self.send_body(200, p.read_bytes(), "application/octet-stream",
                                       {"Content-Disposition": f'attachment; filename="{quote(p.name)}"'})
            except Exception as e: return self.json({"error": str(e)}, 400)
        return self.json({"error": "Not found"}, 404)
    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/bootusb/upload":
            user = self.user()
            if not user: return self.json({"error": "Sign in first"}, 401)
            if not _boot: return self.json({"error": "boot module missing"}, 500)
            q = parse_qs(u.query)
            try:
                length = int(self.headers.get("Content-Length", 0))
                r = _boot.save_uploaded_iso(q.get("root", [""])[0],
                                            q.get("name", [""])[0],
                                            self.rfile, length)
                # regenerate saved menu so the dropped ISO is listed at once
                try: _boot.update_boot_files(q.get("root", [""])[0], q.get("root", [""])[0])
                except Exception: pass
                journal("Boot USB ISO dropped in", r["rel"] + " " + r["sha256"][:12], user)
                return self.json(r)
            except Exception as e:
                journal("Boot USB upload error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
        if u.path == "/api/preinstall/iso-upload":
            user = self.user()
            if not user: return self.json({"error": "Sign in first"}, 401)
            if not (_bsrc and _wiso): return self.json({"error": "ISO module missing"}, 500)
            q = parse_qs(u.query)
            try:
                name = q.get("name", [""])[0]
                if not name.lower().endswith(".iso"):
                    return self.json({"error": "Only .iso files (your official Windows ISO)"}, 400)
                dest = q.get("dest", [""])[0] or str(DATA / "isos")
                folder = _wiso.resolve_under_roots(dest, _wiso.safe_roots(DATA),
                                                   must_exist=False)
                r = _bsrc.save_upload(str(folder), name, self.rfile,
                                      int(self.headers.get("Content-Length", 0)))
                if r.get("error"): return self.json(r, 400)
                r["inspect"] = _wiso.inspect_iso(r["path"])
                journal("Windows ISO uploaded from this computer",
                        r["path"] + " " + r["sha256"][:12], user)
                return self.json(r)
            except Exception as e:
                journal("Windows ISO upload error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
        if u.path == "/api/preinstall/image-upload":
            user = self.user()
            if not user: return self.json({"error": "Sign in first"}, 401)
            if not _pimg: return self.json({"error": "image module missing"}, 500)
            q = parse_qs(u.query)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length > max(_pimg.MAX_INPUT_BYTES, _pimg.MAX_SCR_BYTES):
                    return self.json({"error": "File is over the size limit (image 25 MB, .scr 50 MB)"}, 400)
                if q.get("slot", [""])[0] == "screensaver" and length > _pimg.MAX_SCR_BYTES:
                    return self.json({"error": "Screensaver .scr is over 50 MB"}, 400)
                data = self.rfile.read(length)
                slot = q.get("slot", ["wallpaper"])[0]
                if slot == "screensaver":
                    status = _pimg.save_screensaver(
                        DATA, data, q.get("name", ["screensaver.scr"])[0],
                        origin="this computer",
                        timeout_min=int(q.get("timeout", ["10"])[0] or 10))
                    journal("Pre-install screensaver .scr",
                            q.get("name", [""])[0], user)
                    return self.json({"ok": True, "images": status})
                if slot == "oemlogo":
                    processed=_pimg.process_oem_logo(data,q.get("name",[""])[0])
                    status=_pimg.save_oem_logo(DATA,processed,origin="this computer")
                    journal("Pre-install OEM logo",processed["source"]["name"]+" -> 256x256 BMP",user)
                    return self.json({"ok":True,"images":status,"processed":{"engine":processed["engine"],"source":processed["source"],"warnings":processed["warnings"]}})
                if slot == "usericon":
                    processed = _pimg.process_user_icon(data, q.get("name", [""])[0])
                    status = _pimg.save_user_icon(DATA, processed,
                                                  origin="this computer")
                    journal("Pre-install login user icon",
                            processed["source"]["name"] + " -> square PNG 32-448", user)
                    return self.json({"ok": True, "images": status,
                                      "processed": {"engine": processed["engine"],
                                                    "source": processed["source"],
                                                    "warnings": processed["warnings"]}})
                processed = _pimg.process_image(data, q.get("name", [""])[0])
                status = _pimg.save_slot(DATA, slot, processed,
                                         origin="this computer",
                                         same=q.get("same", ["0"])[0] == "1")
                journal("Pre-install " + slot + " image",
                        processed["source"]["name"] + " -> 1920x1080 JPG+PNG ("
                        + processed["engine"] + ")", user)
                return self.json({"ok": True, "images": status,
                                  "processed": {k: processed[k] for k in
                                                ("engine", "width", "height",
                                                 "source", "warnings")}})
            except Exception as e:
                journal("Pre-install image upload error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
        if u.path in ("/api/preinstall/driver-upload",
                      "/api/preinstall/kirraapp-upload"):
            user = self.user()
            if not user: return self.json({"error": "Sign in first"}, 401)
            q = parse_qs(u.query)
            try:
                length = int(self.headers.get("Content-Length", 0))
                cap = (_pdrv.MAX_FILE_BYTES if _pdrv else 0)
                if length > cap:
                    return self.json({"error": "File is over 500 MB"}, 400)
                data = self.rfile.read(length)
                name = q.get("name", [""])[0]
                if u.path.endswith("driver-upload"):
                    if not _pdrv: return self.json({"error": "drivers module missing"}, 500)
                    r = _pdrv.add_driver_bytes(DATA, name, data,
                                               origin="this computer",
                                               rel=q.get("rel", [""])[0] or None)
                    journal("Pre-install drivers uploaded",
                            name + " (" + str(len(r["added"])) + " files)", user)
                    return self.json(r)
                if not _kapp: return self.json({"error": "Kirra apps module missing"}, 500)
                app_id = q.get("app", [""])[0]
                status = _kapp.save_installer(DATA, app_id, name, data,
                                              origin="this computer")
                journal("Kirra app installer uploaded", app_id + " " + name, user)
                return self.json({"ok": True, "kirraapps": status})
            except Exception as e:
                journal("Pre-install upload error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
        if u.path == "/api/browse/upload":
            user = self.user()
            if not user: return self.json({"error": "Sign in first"}, 401)
            if not _bsrc: return self.json({"error": "browse sources module missing"}, 500)
            q = parse_qs(u.query)
            try:
                r = _bsrc.save_upload(q.get("dest", [""])[0], q.get("name", [""])[0],
                                      self.rfile, int(self.headers.get("Content-Length", 0)))
                if r.get("error"): return self.json(r, 400)
                journal("This-computer copy in", r["path"] + " " + r["sha256"][:12], user)
                return self.json(r)
            except Exception as e:
                journal("This-computer copy error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
        b = self.body(); cfg = load_cfg()
        if u.path == "/api/setup":
            if cfg.get("users"): return self.json({"error": "Admin already exists"}, 400)
            if len(b.get("password", "")) < 8: return self.json({"error": "Password needs 8+ characters"}, 400)
            if not b.get("user"): return self.json({"error": "Username required"}, 400)
            rec = {"pw": hash_pw(b["password"]), "admin": True}
            codes = _acct.generate_recovery_codes(rec) if _acct else []
            cfg.setdefault("users", {})[b["user"]] = rec; save_cfg(cfg)
            journal("Admin created + recovery codes issued", b["user"], b["user"])
            sid = secrets.token_hex(16); SESSIONS[sid] = b["user"]
            return self.json({"ok": True, "recovery_codes": codes},
                             headers={"Set-Cookie": f"kr_session={sid}; HttpOnly; Path=/; SameSite=Lax"})
        if u.path == "/api/login":
            rec = cfg.get("users", {}).get(b.get("user", ""))
            if rec and _acct and _acct.lockout_left(rec):
                journal("Sign-in locked out", b.get("user", ""), b.get("user", ""), "error")
                return self.json({"error": f"Too many failures — locked, try again in {_acct.lockout_left(rec)//60+1} min, or use Forgot password"}, 429)
            ok = bool(rec) and check_pw(b.get("password", ""), rec.get("pw", ""))
            if ok and rec.get("totp_secret"):
                otp = b.get("otp", "")
                ok = _acct.verify_totp(rec["totp_secret"], otp) or _acct.consume_recovery_code(rec, otp)
                if not ok:
                    _acct.record_failure(rec); save_cfg(cfg)
                    journal("Sign-in 2FA failed", b.get("user", ""), b.get("user", ""), "error")
                    return self.json({"error": "Password OK but 2FA/backup code wrong or missing"}, 401)
            if not ok:
                if rec and _acct: _acct.record_failure(rec); save_cfg(cfg)
                journal("Sign-in failed", b.get("user", ""), b.get("user", ""), "error")
                return self.json({"error": "Wrong username or password"}, 401)
            if not self.acl_ok(b["user"]): return self.json({"error": "Blocked by KirraRescue ACL"}, 403)
            if _acct: _acct.record_success(rec)
            save_cfg(cfg)
            sid = secrets.token_hex(16); SESSIONS[sid] = b["user"]; journal("Sign-in", "", b["user"])
            return self.json({"ok": True, "must_change": bool(rec.get("must_change"))},
                             headers={"Set-Cookie": f"kr_session={sid}; HttpOnly; Path=/; SameSite=Lax"})
        if u.path == "/api/forgot-password":
            # Recovery code / TOTP / physical reset token or file. No backdoor.
            user_name = b.get("user", ""); rec = cfg.get("users", {}).get(user_name)
            if len(b.get("new_password", "")) < 8:
                return self.json({"error": "New password needs 8+ characters"}, 400)
            if not rec or not _acct:
                journal("Password reset refused (unknown user)", user_name, user_name, "error")
                return self.json({"error": "Reset refused — check username and code"}, 401)
            if _acct.lockout_left(rec):
                return self.json({"error": f"Locked after failures — wait {_acct.lockout_left(rec)//60+1} min"}, 429)
            code = b.get("code", ""); method = ""
            if b.get("reset_file"):
                token, where = _acct.find_reset_file(
                    ["/media", "/mnt", str(DATA / "reset-inbox"),
                     os.environ.get("KIRRA_RESET_DIR", "")])
                if token and _acct.consume_reset_token(cfg, user_name, token):
                    method = "reset file " + where
            if not method and code and _acct.consume_reset_token(cfg, user_name, code):
                method = "physical reset token"
            if not method and code and _acct.consume_recovery_code(rec, code):
                method = "recovery/backup code"
            if not method and code and rec.get("totp_secret") and _acct.verify_totp(rec["totp_secret"], code):
                method = "2FA authenticator"
            if not method:
                _acct.record_failure(rec); save_cfg(cfg)
                journal("Password reset failed", user_name, user_name, "error")
                return self.json({"error": "Reset refused — code wrong/expired/used. "
                                  "Options: recovery code, 2FA, KirraNAS admin SSO reset, "
                                  "or physical console reset (see Help)."}, 401)
            rec["pw"] = hash_pw(b["new_password"]); rec.pop("must_change", None)
            _acct.record_success(rec)
            codes = _acct.generate_recovery_codes(rec)  # old codes dead after reset
            save_cfg(cfg); SESSIONS.clear()
            journal("Password reset via " + method, user_name, user_name)
            return self.json({"ok": True, "method": method, "recovery_codes": codes})
        if u.path == "/api/admin-reset-sso":
            # KirraNAS admin resets app user: integration token proves NAS admin.
            tok = self.headers.get("X-Kirra-Token", "") or b.get("token", "")
            if not (cfg.get("token_hash") and tok and hmac.compare_digest(
                    hashlib.sha256(tok.encode()).hexdigest(), cfg["token_hash"])):
                journal("SSO admin reset refused", b.get("user", ""), "kirranas-admin", "error")
                return self.json({"error": "Bad KirraNAS integration token"}, 403)
            rec = cfg.get("users", {}).get(b.get("user", ""))
            if not rec: return self.json({"error": "Unknown app user"}, 404)
            temp = secrets.token_urlsafe(12)
            rec["pw"] = hash_pw(temp); rec["must_change"] = True
            if _acct: _acct.record_success(rec)
            save_cfg(cfg); SESSIONS.clear()
            journal("Password reset by KirraNAS admin (SSO)", b["user"], "kirranas-admin")
            return self.json({"ok": True, "temporary_password": temp,
                              "note": "Shown once to NAS admin; user must change at login"})
        user = self.user()
        if not user: return self.json({"error": "Sign in first"}, 401)
        if u.path == "/api/logout": return self.json({"ok": True}, headers={"Set-Cookie": "kr_session=; Max-Age=0; Path=/"})
        if u.path == "/api/portable-lock":
            if not PORTABLE: return self.json({"error": "Installed/NAS mode always uses login/SSO — portable lock is portable-only"}, 400)
            cfg["portable_lock"] = bool(b.get("lock")); save_cfg(cfg)
            journal("Portable lock " + ("ON" if cfg["portable_lock"] else "off"), "", user)
            return self.json({"ok": True, "portable": True, "portable_lock": cfg["portable_lock"], "no_login": portable_no_login()})
        if u.path == "/api/account":
            rec = cfg.get("users", {}).get(user, {})
            if not _acct or not check_pw(b.get("password", ""), rec.get("pw", "")):
                journal("Account security refused (bad current password)", user, user, "error")
                return self.json({"error": "Current password wrong"}, 401)
            act = b.get("action")
            if act == "change-password":
                if len(b.get("new_password", "")) < 8:
                    return self.json({"error": "New password needs 8+ characters"}, 400)
                rec["pw"] = hash_pw(b["new_password"]); rec.pop("must_change", None)
                save_cfg(cfg); journal("Password changed", user, user)
                return self.json({"ok": True, "message": "Password changed"})
            if act == "regen-codes":
                codes = _acct.generate_recovery_codes(rec); save_cfg(cfg)
                journal("Recovery codes regenerated", user, user)
                return self.json({"ok": True, "recovery_codes": codes,
                                  "message": "Old recovery codes are now dead"})
            if act == "totp-start":
                rec["totp_pending"] = _acct.new_totp_secret(); save_cfg(cfg)
                return self.json({"ok": True, "totp_secret": rec["totp_pending"],
                                  "totp_uri": _acct.totp_uri(rec["totp_pending"], user, "KirraRescue")})
            if act == "totp-confirm":
                if not _acct.verify_totp(rec.get("totp_pending", ""), b.get("otp", "")):
                    return self.json({"error": "2FA code wrong — check authenticator time"}, 401)
                rec["totp_secret"] = rec.pop("totp_pending"); save_cfg(cfg)
                journal("2FA enabled", user, user)
                return self.json({"ok": True, "message": "2FA ON — backup codes still work if phone lost"})
            if act == "totp-disable":
                if rec.get("totp_secret") and not (_acct.verify_totp(rec["totp_secret"], b.get("otp", ""))
                        or _acct.consume_recovery_code(rec, b.get("otp", ""))):
                    return self.json({"error": "Enter a valid 2FA or backup code to disable 2FA"}, 401)
                rec.pop("totp_secret", None); rec.pop("totp_pending", None); save_cfg(cfg)
                journal("2FA disabled", user, user)
                return self.json({"ok": True, "message": "2FA off"})
            return self.json({"error": "Unknown account action"}, 400)
        if u.path == "/api/postinstall":
            if not _post: return self.json({"error": "postinstall module missing"}, 500)
            act = b.get("action")
            policy = _post.build_policy(b)
            if act == "plan":
                return self.json({"ok": True, "policy": policy})
            if act == "script":
                journal("Post-Install script", policy["summary"], user)
                return self.json({"ok": True, "policy": policy, "script": _post.script(policy)})
            if act == "apply":
                if os.name != "nt":
                    return self.json({"error": "Apply runs on the Windows PC (portable mode). "
                                               "Here on NAS/LXC use Preview / Download script."}, 400)
                script_path = DATA / "post-install.ps1"
                script_path.write_text(_post.script(policy))
                jid = secrets.token_hex(4)
                job = {"id": jid, "kind": "postinstall", "status": "running",
                       "progress": 0, "log": ["Post-Install starting: " + policy["summary"]]}
                JOBS[jid] = job
                def _run_post():
                    try:
                        proc = subprocess.Popen(
                            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                             "-File", str(script_path)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                        for line in proc.stdout:
                            line = line.rstrip()
                            if line.startswith("KIRRA-PROGRESS"):
                                try: job["progress"] = int(line.split()[1])
                                except Exception: pass
                            job["log"] = (job["log"] + [line])[-80:]
                        proc.wait()
                        job["status"] = "done" if proc.returncode == 0 else "error"
                        job["progress"] = 100 if proc.returncode == 0 else job["progress"]
                    except Exception as e:
                        job["status"] = "error"; job["log"].append(str(e))
                    journal("Post-Install apply", policy["summary"], user, job["status"])
                threading.Thread(target=_run_post, daemon=True).start()
                return self.json({"ok": True, "id": jid, "policy": policy})
            return self.json({"error": "unknown postinstall action"}, 400)
        if u.path == "/api/oem":
            if not _oem: return self.json({"error": "OEM Builder module missing"}, 500)
            act = b.get("action")
            if act == "profile-save":
                r = _oem.save_profile(DATA, b.get("name", ""), b.get("profile") or {})
                journal("OEM profile saved", r["name"], user); return self.json(r)
            if act == "profile-load":
                return self.json(_oem.load_profile(DATA, b.get("id", "")))
            if act == "profile-delete":
                r = _oem.delete_profile(DATA, b.get("id", ""))
                journal("OEM profile deleted", r["deleted"], user); return self.json(r)
            return self.json(_oem.overview(DATA, _wiso.tool_status() if _wiso else {}))
        if u.path == "/api/preinstall":
            if not _pre: return self.json({"error": "preinstall module missing"}, 500)
            try:
                act = b.get("action")
                if act == "naming":
                    dev = b.get("device") or {}
                    return self.json({"ok": True, "computer_name": _pre.computer_name(dev, b.get("naming_format","brand-serial"), b.get("prefix",""), b.get("manual_name","")),
                                      "agent": _pre.brand_agent(_pre.brand_short(dev.get("manufacturer")))})
                if act == "hash-csv":
                    return self.json({"ok": True, "csv": _pre.hash_csv(b.get("serial",""), b.get("product_id",""), b.get("hardware_hash",""), b.get("group_tag",""))})
                if act == "submit":
                    form = dict(b.get("checklist") or {}); hw = form.pop("hardware_hash", "")
                    cl = _pre.build_checklist(form)
                    (DATA / "preinstall-checklist.json").write_text(json.dumps(cl, indent=2))
                    hash_saved = False
                    if hw and cl["device"]["serial"]:
                        hd = DATA / "intune-hashes"; hd.mkdir(parents=True, exist_ok=True)
                        (hd / (cl["device"]["serial"] + ".csv")).write_text(_pre.hash_csv(cl["device"]["serial"], "", hw, cl["intune"]["group_tag"]))
                        hash_saved = True
                    journal("Pre-install checklist", cl["computer_name"] + " intune=" + cl["intune"]["choice"], user)
                    return self.json({"ok": True, "checklist": cl, "hash_saved": hash_saved,
                                      "first_boot_script": _pre.first_boot_script(cl)})
                if act == "intune-flow":
                    return self.json({"ok": True, **_pre.intune_flow_state(b.get("choice","skip"), b.get("connected",False), b.get("pushed",False), b.get("synced",False), b.get("profile_assigned",False))})
                if act == "intune-connect":
                    return self.json(_pre.graph_device_code_request(b.get("tenant","common"), b.get("client_id","")))
                if act == "intune-push":
                    return self.json({"ok": True, "push": _pre.graph_push_hash_payload(b.get("serial",""), b.get("hardware_hash",""), b.get("group_tag","KirraDeploy")), "status": _pre.graph_status_request(b.get("serial","")), "flow": _pre.intune_flow_state("add", True, True)})
                if act in ("image-status", "image-browse", "image-from-path",
                           "image-from-remote", "image-clear", "image-same",
                           "screensaver-settings", "image-clear-extra"):
                    if not _pimg: return self.json({"error": "image module missing"}, 500)
                    if act == "image-status":
                        return self.json({"ok": True, "images": _pimg.slot_status(DATA)})
                    if act == "image-clear":
                        status = _pimg.clear_slot(DATA, b.get("slot", ""))
                        journal("Pre-install image cleared", b.get("slot", ""), user)
                        return self.json({"ok": True, "images": status})
                    if act == "screensaver-settings":
                        status = _pimg.set_screensaver_settings(
                            DATA, b.get("mode", "off"), b.get("timeout_min", 10))
                        journal("Pre-install screensaver",
                                b.get("mode", "") + " " + str(b.get("timeout_min", 10)) + "min", user)
                        return self.json({"ok": True, "images": status})
                    if act == "image-clear-extra":
                        status = _pimg.clear_extra(DATA, b.get("what", ""))
                        journal("Pre-install image cleared", b.get("what", ""), user)
                        return self.json({"ok": True, "images": status})
                    if act == "image-same":
                        status = _pimg.set_same_image(DATA, bool(b.get("same")))
                        journal("Pre-install images same-image",
                                "on" if b.get("same") else "off", user)
                        return self.json({"ok": True, "images": status})
                    if not _wiso: return self.json({"error": "windows ISO module missing"}, 500)
                    roots = _wiso.safe_roots(DATA)
                    if act == "image-browse":
                        r = _wiso.browse_path(b.get("path", ""), roots, iso_only=False)
                        r["items"] = [i for i in r["items"] if i["dir"] or
                                      i["name"].lower().endswith(_pimg.ACCEPT_EXTS + (".scr",))]
                        return self.json(r)
                    slot = b.get("slot", "wallpaper")
                    same = bool(b.get("same"))
                    if act == "image-from-path":
                        target = _wiso.resolve_under_roots(b.get("path", ""), roots)
                        if not target.is_file():
                            return self.json({"error": "Pick an image file, not a folder"}, 400)
                        if target.stat().st_size > _pimg.MAX_INPUT_BYTES:
                            return self.json({"error": "Image is over 25 MB - export a smaller copy"}, 400)
                        if slot == "screensaver":
                            status = _pimg.save_screensaver(
                                DATA, target.read_bytes(), target.name,
                                origin="server/NAS")
                            journal("Pre-install screensaver .scr", target.name, user)
                            return self.json({"ok": True, "images": status})
                        if slot == "usericon":
                            processed = _pimg.process_user_icon(
                                target.read_bytes(), target.name)
                            status = _pimg.save_user_icon(DATA, processed,
                                                          origin="server/NAS")
                            journal("Pre-install login user icon", target.name, user)
                            return self.json({"ok": True, "images": status})
                        processed = _pimg.process_image(target.read_bytes(), target.name)
                        status = _pimg.save_slot(DATA, slot, processed,
                                                 origin="server/NAS", same=same)
                    else:  # image-from-remote (network / rclone path)
                        if not _bsrc: return self.json({"error": "browse sources module missing"}, 500)
                        remote, rel = b.get("remote", ""), b.get("path", "")
                        if not rel.lower().endswith(_pimg.ACCEPT_EXTS + (".scr",)):
                            return self.json({"error": "Pick a JPG/PNG/WebP/BMP/GIF image (or .scr) on the remote"}, 400)
                        incoming = DATA / "preinstall-assets" / "incoming"
                        incoming.mkdir(parents=True, exist_ok=True)
                        tmp = incoming / (slot + "-" + pathlib.PurePosixPath(rel).name)
                        tr = _bsrc.transfer(DATA, remote, rel, str(tmp), "download")
                        if tr.get("error"): return self.json(tr, 400)
                        try:
                            raw = tmp.read_bytes()
                        finally:
                            tmp.unlink(missing_ok=True)
                        if slot == "screensaver":
                            status = _pimg.save_screensaver(
                                DATA, raw, pathlib.PurePosixPath(rel).name,
                                origin="network/rclone " + remote)
                            journal("Pre-install screensaver .scr", rel, user)
                            return self.json({"ok": True, "images": status})
                        if slot == "usericon":
                            processed = _pimg.process_user_icon(
                                raw, pathlib.PurePosixPath(rel).name)
                            status = _pimg.save_user_icon(
                                DATA, processed, origin="network/rclone " + remote)
                            journal("Pre-install login user icon", rel, user)
                            return self.json({"ok": True, "images": status})
                        processed = _pimg.process_image(
                            raw, pathlib.PurePosixPath(rel).name)
                        status = _pimg.save_slot(DATA, slot, processed,
                                                 origin="network/rclone " + remote,
                                                 same=same)
                    journal("Pre-install " + slot + " image",
                            processed["source"]["name"] + " -> 1920x1080 JPG+PNG ("
                            + processed["engine"] + ")", user)
                    return self.json({"ok": True, "images": status,
                                      "processed": {k: processed[k] for k in
                                                    ("engine", "width", "height",
                                                     "source", "warnings")}})
                if act in ("driver-status", "driver-browse", "driver-from-path",
                           "driver-from-remote", "driver-clear",
                           "kirraapp-status", "kirraapp-browse",
                           "kirraapp-from-path", "kirraapp-github",
                           "kirraapp-clear"):
                    if not (_pdrv and _kapp and _wiso):
                        return self.json({"error": "drivers/Kirra apps module missing"}, 500)
                    roots = _wiso.safe_roots(DATA)
                    if act == "driver-status":
                        return self.json({"ok": True, "drivers": _pdrv.status(DATA)})
                    if act == "kirraapp-status":
                        return self.json({"ok": True, "kirraapps": _kapp.status(DATA)})
                    if act == "driver-clear":
                        status = _pdrv.clear_drivers(DATA)
                        journal("Pre-install drivers cleared", "", user)
                        return self.json({"ok": True, "drivers": status})
                    if act == "kirraapp-clear":
                        status = _kapp.clear_installer(DATA, b.get("app", ""))
                        journal("Kirra app installer cleared", b.get("app", ""), user)
                        return self.json({"ok": True, "kirraapps": status})
                    if act == "kirraapp-github":
                        return self.json(start_kirra_github_job(b.get("app", ""), user))
                    if act in ("driver-browse", "kirraapp-browse"):
                        r = _wiso.browse_path(b.get("path", ""), roots, iso_only=False)
                        exts = _pdrv.ACCEPT_EXTS if act == "driver-browse" else _kapp.ACCEPT_EXTS
                        r["items"] = [i for i in r["items"] if i["dir"] or
                                      i["name"].lower().endswith(exts)]
                        return self.json(r)
                    if act == "driver-from-path":
                        target = _wiso.resolve_under_roots(b.get("path", ""), roots)
                        r = _pdrv.add_driver_path(DATA, target, origin="server/NAS")
                        journal("Pre-install drivers from server/NAS",
                                str(target) + " (" + str(len(r["added"])) + " files)", user)
                        return self.json(r)
                    if act == "kirraapp-from-path":
                        target = _wiso.resolve_under_roots(b.get("path", ""), roots)
                        if not target.is_file():
                            return self.json({"error": "Pick an installer file"}, 400)
                        status = _kapp.save_installer(
                            DATA, b.get("app", ""), target.name,
                            target.read_bytes(), origin="server/NAS")
                        journal("Kirra app installer from server/NAS",
                                b.get("app", "") + " " + target.name, user)
                        return self.json({"ok": True, "kirraapps": status})
                    # driver-from-remote
                    if not _bsrc: return self.json({"error": "browse sources module missing"}, 500)
                    remote, rel = b.get("remote", ""), b.get("path", "")
                    if not rel.lower().endswith(_pdrv.ACCEPT_EXTS):
                        return self.json({"error": "Pick a driver file/zip on the remote"}, 400)
                    incoming = DATA / "preinstall-drivers" / "incoming"
                    incoming.mkdir(parents=True, exist_ok=True)
                    tmp = incoming / pathlib.PurePosixPath(rel).name
                    tr = _bsrc.transfer(DATA, remote, rel, str(tmp), "download")
                    if tr.get("error"): return self.json(tr, 400)
                    try:
                        r = _pdrv.add_driver_bytes(DATA, tmp.name, tmp.read_bytes(),
                                                   origin="network/rclone " + remote)
                    finally:
                        tmp.unlink(missing_ok=True)
                    journal("Pre-install drivers from remote",
                            remote + ":" + rel, user)
                    return self.json(r)
                if act in ("boot-bundle", "export-bundle", "iso-list"):
                    form = dict(b.get("checklist") or {}); hw = form.pop("hardware_hash", "") or b.get("hardware_hash", "")
                    cl = _pre.build_checklist(form)
                    pw = b.get("local_password", "");
                    if pw and pw != b.get("local_password_confirm", pw): return self.json({"error": "Local admin password and confirm do not match"}, 400)
                    if pw and len(pw) < 8: return self.json({"error": "Local admin password needs 8+ characters"}, 400)
                    bundle = _pre.boot_bundle(cl, b.get("windows_iso", ""), b.get("iso_source", ""), hw,
                                              b.get("locale") or None, b.get("edition", ""), b.get("local_account", ""), pw, b.get("must_change_first_login", True),
                                              image_assets=_pimg.bundle_files(DATA) if _pimg else None,
                                              driver_assets=_pdrv.bundle_files(DATA) if _pdrv else None,
                                              kirra_assets=_kapp.bundle_files(DATA, cl["kirraapps"]["enabled"]) if _kapp else None,
                                              kirrawatch_token=b.get("kirrawatch_token", ""))
                    bundle_json = {k: v for k, v in bundle.items() if k != "binary_files"}
                    bundle_json["binary_files"] = sorted(bundle.get("binary_files") or {})
                    out = {"ok": True, "checklist": cl, "bundle": bundle_json,
                           "isos": _pre.find_windows_isos(b.get("iso_roots") or ["/mnt", "/media", "/srv/kirra-apps"])}
                    if act == "export-bundle":
                        dest = b.get("dest") or ""
                        if not dest: return self.json({"error": "dest USB/folder required for export"}, 400)
                        out["written"] = _pre.export_bundle(bundle, dest)
                    return self.json(out)
                if act in ("iso-browse", "iso-inspect", "export-plan",
                           "custom-iso-plan", "custom-iso", "iso-sources",
                           "debloat-script", "customize-script"):
                    if not _wiso: return self.json({"error": "windows ISO module missing"}, 500)
                    roots = _wiso.safe_roots(DATA)
                    if act == "iso-sources":
                        return self.json({"ok": True, "roots": roots,
                                          "tools": _wiso.tool_status(),
                                          "custom_options": _wiso.CUSTOM_OPTIONS,
                                          "remotes": _bsrc.list_remotes(DATA) if _bsrc else []})
                    if act == "iso-browse":
                        r = _wiso.browse_path(b.get("path", ""), roots,
                                              iso_only=bool(b.get("iso_only", True)))
                        return self.json(r)
                    if act == "iso-inspect":
                        r = _wiso.inspect_iso(b.get("path", ""), roots,
                                              compute_hash=bool(b.get("sha256")))
                        journal("Windows ISO inspected", r["path"], user)
                        return self.json(r)
                    if act == "debloat-script":
                        sel = _pre.resolve_debloat(b.get("debloat"))
                        return self.json({"ok": True, "debloat": sel,
                                          "script": _pre.debloat_script(sel)})
                    if act == "customize-script":
                        sel = _pre.resolve_customize(b.get("customize"))
                        return self.json({"ok": True, "customize": sel,
                                          "script": _pre.customize_script(sel)})
                    export = _wiso.export_plan(
                        b.get("export_kind", "server"),
                        b.get("filename", "KirraCustom-Windows.iso"),
                        b.get("server_folder", ""), b.get("remote", ""),
                        b.get("remote_path", ""), roots=roots, data_dir=DATA)
                    if act == "export-plan":
                        journal("Export destination planned", export["dest"], user)
                        return self.json(export)
                    cl, hw = checklist_from(b)
                    plan = _wiso.custom_iso_plan(b.get("windows_iso", ""), export,
                                                 b.get("options"), roots=roots,
                                                 checklist_name=cl["computer_name"])
                    if act == "custom-iso-plan":
                        journal("Custom ISO plan", plan["source"]["name"] + " -> " + plan["dest"], user)
                        return self.json({"ok": True, "plan": plan, "checklist": cl})
                    if not plan["can_build"]:
                        journal("Custom ISO refused - no rebuild tool", plan["tools"]["message"], user, "error")
                        return self.json({"error": plan["tools"]["message"], "plan": plan}, 400)
                    pw = b.get("local_password", "");
                    if pw and pw != b.get("local_password_confirm", pw): return self.json({"error": "Local admin password and confirm do not match"}, 400)
                    bundle = _pre.boot_bundle(cl, b.get("windows_iso", ""),
                                              b.get("iso_source", "custom-iso"), hw, None, b.get("edition", ""), b.get("local_account", ""), pw, b.get("must_change_first_login", True),
                                              image_assets=_pimg.bundle_files(DATA) if _pimg else None,
                                              driver_assets=_pdrv.bundle_files(DATA) if _pdrv else None,
                                              kirra_assets=_kapp.bundle_files(DATA, cl["kirraapps"]["enabled"]) if _kapp else None,
                                              kirrawatch_token=b.get("kirrawatch_token", ""))
                    return self.json(start_custom_iso_job(plan, bundle, user))
                return self.json({"error": "unknown preinstall action"}, 400)
            except Exception as e: return self.json({"error": str(e)}, 400)
        if u.path.startswith("/api/image/"):
            if not _img: return self.json({"error": "image restore module missing"}, 500)
            action = u.path.rsplit("/", 1)[1]
            try:
                if action == "library":
                    return self.json({"images": _img.list_library(b.get("roots"))})
                if action == "inspect":
                    return self.json(_img.inspect_image(b.get("path", "")))
                if action == "browse":
                    return self.json(_img.browse_image(b.get("path", "")))
                if action in ("restore-plan", "restore"):
                    disk = next((d for d in list_disks() if d["path"] == b.get("dest", "")), None)
                    if not disk: return self.json({"error": "Destination disk not detected — rescan first"}, 400)
                    plan = _img.restore_plan(b.get("path", ""), disk, b.get("confirm", ""),
                                             b.get("expand", True), b.get("boot_fix", True), b.get("shrink_ack", False))
                    if plan.get("error"):
                        journal("Image restore refused", plan["error"], user, "error")
                        return self.json(plan, 400)
                    if action == "restore-plan":
                        journal("Image restore plan", plan["steps"][0], user)
                        return self.json(plan)
                    return self.json(start_restore_job(plan, user))
                if action == "convert":
                    r = _img.convert_image(b.get("source", ""), b.get("dest", ""), b.get("format", "raw"))
                    journal("Image convert", json.dumps(r)[:300], user, "error" if r.get("error") else "ok")
                    return self.json(r, 400 if r.get("error") else 200)
            except Exception as e:
                journal("Image restore error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
            return self.json({"error": "Unknown image action"}, 404)
        if u.path == "/api/browse":
            try: return self.json(safe_browse(b.get("root", ""), b.get("rel", "")))
            except Exception as e: return self.json({"error": str(e)}, 400)
        if u.path.startswith("/api/browse/"):
            if not _bsrc: return self.json({"error": "browse sources module missing"}, 500)
            action = u.path[len("/api/browse/"):]
            try:
                if action == "remotes":
                    r = _bsrc.add_remote(DATA, b.get("name", ""), b.get("type", ""), b.get("params") or {})
                    journal("Remote added" if not r.get("error") else "Remote add refused",
                            str(b.get("name", "")) + " " + str(b.get("type", "")), user,
                            "error" if r.get("error") else "ok")
                    return self.json(r, 400 if r.get("error") else 200)
                if action == "remotes/delete":
                    r = _bsrc.delete_remote(DATA, b.get("name", ""))
                    journal("Remote deleted", str(b.get("name", "")), user,
                            "error" if r.get("error") else "ok")
                    return self.json(r, 400 if r.get("error") else 200)
                if action == "remote/test":
                    r = _bsrc.test_remote(DATA, b.get("name", ""))
                    journal("Remote test", str(b.get("name", "")), user,
                            "error" if r.get("error") else "ok")
                    return self.json(r, 400 if r.get("error") else 200)
                if action == "remote/list":
                    r = _bsrc.list_remote(DATA, b.get("name", ""), b.get("path", ""))
                    return self.json(r, 400 if r.get("error") else 200)
                if action == "remote/transfer":
                    plan = _bsrc.transfer_plan(DATA, b.get("name", ""), b.get("path", ""),
                                               b.get("dest", ""), b.get("direction", "download"))
                    if plan.get("error"):
                        journal("Remote transfer refused", plan["error"], user, "error")
                        return self.json(plan, 400)
                    return self.json(start_remote_transfer(plan, user))
            except Exception as e:
                journal("Browse source error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
            return self.json({"error": "Unknown browse action"}, 404)
        if u.path in ("/api/storage/plan", "/api/partition/plan", "/api/queue"):
            if not _store: return self.json({"error": "storage module missing"}, 500)
            b = self.body()
            if u.path == "/api/storage/plan":
                plan = _store.storage_plan(b.get("action", ""), b.get("params", {}), list_disks())
                journal("Storage plan preview", plan.get("title") or plan.get("error", ""), user,
                        "error" if plan.get("error") else "ok")
                return self.json(plan)
            if u.path == "/api/partition/plan":
                plan = _store.partition_plan(b.get("action", ""), b.get("params", {}), list_disks())
                journal("Partition plan preview", plan.get("title") or plan.get("error", ""), user,
                        "error" if plan.get("error") else "ok")
                return self.json(plan)
            act = b.get("action", "")
            if act == "add":
                item = PLAN_QUEUE.add(b.get("plan") or {})
                journal("Plan queued", (item or {}).get("title", ""), user)
                return self.json(item or {"error": "Empty plan"})
            if act == "remove":
                return self.json(PLAN_QUEUE.remove(int(b.get("id", 0))))
            if act == "clear":
                return self.json(PLAN_QUEUE.clear())
            if act == "apply":
                item = next((i for i in PLAN_QUEUE.list() if i["id"] == int(b.get("id", 0))), None)
                if not item: return self.json({"error": "Queued plan not found — preview it again."})
                expected = ""
                for dsk in list_disks():
                    if any(dsk["path"] in " ".join(c) for c in item.get("commands", [])):
                        expected = dsk.get("serial", "")
                r = _store.apply_plan(item, b.get("confirm", ""), b.get("serial", ""), expected)
                journal("Plan applied" if r.get("ok") else "Plan apply refused",
                        item.get("title", ""), user, "ok" if r.get("ok") else "error")
                if r.get("ok"): PLAN_QUEUE.remove(item["id"])
                return self.json(r)
            return self.json({"error": "Unknown queue action"})
        if u.path == "/api/job":
            kind, src, dest = b.get("kind"), b.get("source", ""), b.get("dest", "")
            if kind == "clone":
                err = validate_clone(src, dest, b.get("confirm", ""))
                if err: journal("Clone refused", err, user, "error"); return self.json({"error": err}, 400)
            elif kind in ("surface", "benchmark"):
                if src not in {d["path"] for d in list_disks()}:
                    return self.json({"error": "Disk not detected — rescan first"}, 400)
                dest = "read-only surface scan"
            elif kind == "image":
                if not src or not dest: return self.json({"error": "Choose source disk and image destination"}, 400)
                if pathlib.Path(dest).exists(): return self.json({"error": "Image file already exists — choose a new name"}, 400)
            else: return self.json({"error": "Unknown job"}, 400)
            return self.json(start_job(kind, src, dest, user))
        if u.path.startswith("/api/recovery/"):
            if not _recovery: return self.json({"error": "recovery module missing"}, 500)
            action = u.path.rsplit("/", 1)[1]
            if action == "scan":
                err = _recovery.validate_scan(b.get("source", ""), b.get("dest", ""), DATA)
                if not err and IS_WINDOWS and _win:
                    err = _win.validate_recovery_dest(b.get("source", ""), b.get("dest", ""), list_disks())
                if err: journal("Recovery scan refused", err, user, "error"); return self.json({"error": err}, 400)
                scan = _recovery.Scan(b["source"], b.get("mode", "carving"), b.get("depth", "deep"),
                                      b.get("types"), DATA, scan_source_info(b["source"]), journal)
                SCANS[scan.id] = scan; scan.start()
                return self.json(scan.to_dict())
            if action == "import":
                try:
                    tmp = DATA / "scans" / "import.json"; tmp.parent.mkdir(parents=True, exist_ok=True)
                    tmp.write_text(json.dumps(b["session"]))
                    scan = _recovery.Scan.load(tmp, DATA, journal); SCANS[scan.id] = scan; scan.save()
                    journal("Recovery scan session imported", scan.source, user)
                    return self.json(scan.to_dict())
                except Exception as e: return self.json({"error": f"Import failed: {e}"}, 400)
            scan = get_scan(b.get("id", ""))
            if not scan: return self.json({"error": "Scan session not found"}, 404)
            if action == "pause": scan.pause()
            elif action == "resume": scan.resume()
            elif action == "stop": scan.stop()
            elif action == "partition-state":
                i = int(b.get("index", -1))
                if 0 <= i < len(scan.partitions):
                    scan.partitions[i]["state"] = b.get("state", "found"); scan.save()
                    journal("Lost partition " + scan.partitions[i]["state"],
                            scan.partitions[i]["preview"], user)
            elif action == "recover":
                try:
                    report = scan.recover(b.get("dest", ""), b.get("ids"), user)
                    return self.json(report)
                except Exception as e:
                    journal("Recovery refused", str(e), user, "error")
                    return self.json({"error": str(e)}, 400)
            else: return self.json({"error": "Unknown recovery action"}, 404)
            return self.json(scan.to_dict())
        if u.path.startswith("/api/bootusb/"):
            if not _boot: return self.json({"error": "boot module missing"}, 500)
            action = u.path.rsplit("/", 1)[1]
            try:
                if action == "plan":
                    disk = next((d for d in list_disks() if d["path"] == b.get("path", "")), None)
                    err = _boot.validate_boot_target(disk, b.get("confirm", ""), b.get("serial", ""))
                    if err:
                        journal("Boot USB refused", err, user, "error")
                        return self.json({"error": err}, 400)
                    plan = _boot.layout_plan(disk)
                    journal("Boot USB layout preview", f"{disk['path']} {disk.get('model','')} {disk.get('serial','')}", user)
                    return self.json(plan)
                if action == "create":
                    disk = next((d for d in list_disks() if d["path"] == b.get("path", "")), None)
                    err = _boot.validate_boot_target(disk, b.get("confirm", ""), b.get("serial", ""))
                    if err:
                        journal("Boot USB create refused", err, user, "error")
                        return self.json({"error": err}, 400)
                    return self.json(start_boot_create(disk, b.get("confirm", ""),
                                                       b.get("serial", ""), user))
                if action == "detect":
                    return self.json({"kirraboot": _boot.detect_kirraboot(list_disks())})
                if action == "sync":
                    icon = pathlib.Path(__file__).parent / "assets/boot-icon.png"
                    r = _boot.sync_kirraboot(b.get("boot_root") or b.get("root", ""),
                                             b.get("root", ""),
                                             str(icon) if icon.exists() else None)
                    journal("KirraBoot USB synced", r["message"], user)
                    return self.json(r)
                if action == "isos":
                    root = b.get("root", "")
                    return self.json({"isos": _boot.list_isos(root),
                                      "free": _boot.free_space(root),
                                      "iso_folder": str(_boot.iso_base(root)),
                                      "kirraboot": _boot.is_kirraboot_root(root)})
                if action == "add":
                    r = _boot.add_iso(b.get("root", ""), b.get("source", ""), b.get("sha256", ""))
                    journal("Boot USB ISO added", r["name"] + " " + r["sha256"][:12], user)
                    return self.json(r)
                if action == "delete":
                    r = _boot.delete_iso(b.get("root", ""), b.get("name", ""))
                    journal("Boot USB ISO deleted", r["deleted"], user)
                    return self.json(r)
                if action == "persistence":
                    r = _boot.create_persistence(b.get("root", ""), b.get("iso", ""), int(b.get("size_mb", 4096)))
                    journal("Boot USB persistence created", r["path"], user)
                    return self.json(r)
                if action == "update":
                    icon = pathlib.Path(__file__).parent / "assets/boot-icon.png"
                    r = _boot.update_boot_files(b.get("boot_root", ""), b.get("data_root", ""),
                                                str(icon) if icon.exists() else None)
                    journal("Boot USB menu updated/repaired", f"{r['preserved_isos']} ISO(s) preserved", user)
                    return self.json(r)
            except Exception as e:
                journal("Boot USB error", str(e), user, "error")
                return self.json({"error": str(e)}, 400)
            return self.json({"error": "Unknown boot USB action"}, 404)
        if u.path.startswith("/api/windows/"):
            if not _win: return self.json({"error": "Windows engine module missing"}, 500)
            action = u.path.rsplit("/", 1)[1]
            disks = list_disks()
            if action == "partition-plan":
                plan = _win.partition_plan(b.get("action", ""), b.get("params", {}), disks, b.get("confirm", ""))
                journal("Partition plan " + b.get("action", ""), json.dumps(plan)[:300], user,
                        "error" if plan.get("error") else "ok")
                return self.json(plan, 400 if plan.get("error") else 200)
            if action == "vss-plan":
                src = next((d for d in disks if d["path"] == b.get("source", "")), {})
                vols = [pp["mountpoints"][0] for pp in src.get("partitions", []) if pp.get("mountpoints")]
                return self.json({"steps": _win.vss_plan(vols),
                                  "expand": _win.expand_plan(b.get("dest_number", 0), b.get("partition_number", 3))})
            if action == "trim":
                plan = _win.trim_plan(b.get("drive_letter", ""))
                if plan.get("error"): return self.json(plan, 400)
                if not IS_WINDOWS:
                    return self.json({**plan, "note": plan["note"] + " (plan only here - runs on Windows)"})
                rc, out, err = run(["powershell.exe", "-NoProfile", "-Command", plan["powershell"]], timeout=300)
                journal("TRIM " + b.get("drive_letter", ""), out[:200] or err[:200], user,
                        "ok" if rc == 0 else "error")
                return self.json({"ok": rc == 0, "output": (out or err)[:2000]})
            if action in ("benchmark", "wipe"):
                src = b.get("source", "")
                disk = next((d for d in disks if d["path"] == src), None)
                if not disk: return self.json({"error": "Disk not detected - rescan first"}, 400)
                if action == "wipe":
                    plan = _win.wipe_plan(disk, b.get("confirm", ""))
                    if plan.get("error"):
                        journal("Wipe refused", plan["error"], user, "error")
                        return self.json(plan, 400)
                    return self.json(start_job("wipe", src, b.get("certificate", ""), user))
                return self.json(start_job("benchmark", src, "read-only benchmark", user))
            return self.json({"error": "Unknown Windows action"}, 404)
        if u.path == "/api/token":
            tok = "krr_" + secrets.token_urlsafe(24)
            cfg["token_hash"] = hashlib.sha256(tok.encode()).hexdigest(); save_cfg(cfg)
            journal("Integration token generated", "old token revoked", user)
            return self.json({"token": tok})
        if u.path == "/api/settings":
            cfg["acl"] = {"allow": [x.strip() for x in b.get("allow", "").split(",") if x.strip()],
                          "deny": [x.strip() for x in b.get("deny", "").split(",") if x.strip()]}
            save_cfg(cfg); journal("ACL saved", json.dumps(cfg["acl"]), user)
            return self.json({"ok": True})
        return self.json({"error": "Not found"}, 404)


def get_scan(sid):
    if sid in SCANS: return SCANS[sid]
    if _recovery:
        path = DATA / "scans" / f"{sid}.json"
        if path.exists():
            SCANS[sid] = _recovery.Scan.load(path, DATA, journal)
            return SCANS[sid]
    return None

def scan_source_info(source):
    for d in list_disks():
        if d["path"] == source or any(pp["path"] == source for pp in d["partitions"]):
            return {"model": d["model"], "serial": d["serial"], "size": d["size_human"],
                    "size_bytes": d.get("size_bytes", 0),
                    "interface": d["interface"], "media": d["media"], "usb": d["usb"]}
    return {"model": "image file", "serial": "", "size": ""}

DOWNLOADS = pathlib.Path(__file__).parent / "downloads"
def download_list():
    """Only files that really exist - never fake binaries."""
    want = [("Windows Setup EXE", "KirraRescue-Setup-*.exe"),
            ("Windows MSI", "KirraRescue-*.msi"),
            ("Windows Portable ZIP (no install)", "KirraRescue-Portable-*.zip"),
            ("Linux .deb", "kirrarescue_*_all.deb")]
    out = []
    for label, pat in want:
        hits = sorted(DOWNLOADS.glob(pat)) if DOWNLOADS.exists() else []
        out.append({"label": label, "file": hits[-1].name if hits else "",
                    "size": hits[-1].stat().st_size if hits else 0,
                    "status": "ready" if hits else "build pending"})
    return out

def _cli_reset(args):
    """Physical-access proof: you are root/console/SSH on the host."""
    import getpass
    cfg = load_cfg(); cfg.setdefault("users", {})
    if args.enable_first_setup:
        cfg["users"] = {}; cfg.pop("admin_reset", None); save_cfg(cfg); SESSIONS.clear()
        journal("First-setup wizard re-enabled from console", "", "console")
        print("First-setup wizard re-enabled. Open KirraRescue and create a new admin.")
        print("Recovery codes will be shown once at setup — save them.")
        return
    user = args.reset_admin or args.create_reset_file
    if user not in cfg["users"]:
        print("Users:", ", ".join(cfg["users"]) or "(none — first setup pending)")
        raise SystemExit(f"Unknown user: {user}")
    if args.create_reset_file:
        token = _acct.create_reset_token(cfg, user); save_cfg(cfg)
        dest = pathlib.Path(args.reset_dir or ".") / _acct.RESET_FILENAME
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(token + "\n")
        journal("Reset file created from console", str(dest), "console")
        print(f"Wrote {dest} — one use, expires in {_acct.RESET_TOKEN_MINUTES} min.")
        print("Plug/share it back, open Forgot password, tick 'Reset file on USB/share'.")
        return
    pw = getpass.getpass(f"New password for {user} (8+): ")
    if len(pw) < 8 or pw != getpass.getpass("Confirm: "):
        raise SystemExit("Password too short or does not match — nothing changed")
    rec = cfg["users"][user]; rec["pw"] = hash_pw(pw); rec.pop("must_change", None)
    _acct.record_success(rec); codes = _acct.generate_recovery_codes(rec)
    save_cfg(cfg); journal("Password reset from console", user, "console")
    print("Password reset. NEW recovery codes (save now, shown once):")
    print("\n".join(codes))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--host", default=os.environ.get("KIRRARESCUE_HOST", "127.0.0.1" if PORTABLE else "0.0.0.0"))
    ap.add_argument("--portable", action="store_true", help="portable: no login, 127.0.0.1 only, data beside folder")
    ap.add_argument("--portable-lock", action="store_true", help="portable but require login")
    ap.add_argument("--reset-admin", metavar="USER",
                    help="console/SSH only: reset admin password + new recovery codes")
    ap.add_argument("--create-reset-file", metavar="USER",
                    help="console/SSH only: write one-use KIRRA-ADMIN-RESET.txt")
    ap.add_argument("--reset-dir", default=".",
                    help="USB/share folder for --create-reset-file")
    ap.add_argument("--enable-first-setup", action="store_true",
                    help="console/SSH only: clear users, re-enable first-setup wizard")
    a = ap.parse_args()
    if a.reset_admin or a.create_reset_file or a.enable_first_setup:
        return _cli_reset(a)
    if a.portable_lock: os.environ["KIRRARESCUE_PORTABLE_LOCK"] = "1"
    host = "127.0.0.1" if PORTABLE else a.host
    journal("KirraRescue started", f"v{VERSION} {host}:{a.port} portable={PORTABLE} no_login={portable_no_login()}")
    print(f"KirraRescue v{VERSION} http://{host}:{a.port}/" + (" portable, no login, local-only" if portable_no_login() else ""), flush=True)
    ThreadingHTTPServer((host, a.port), Handler).serve_forever()
if __name__ == "__main__": main()
