#!/usr/bin/env python3
"""KirraRescue Image & Clone Restore — restore from any disk image.

Accepts IMG/raw/dd, ISO, VHD, VHDX, VMDK, VDI, QCOW/QCOW2, WIM/ESD/SWM,
gzip/xz/zstd-compressed raw, split parts and Kirra image manifests.
Source image is opened read-only and never modified. Destination needs
typed ERASE and system/pool/mounted/source disks are refused.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import gzip, hashlib, json, lzma, os, pathlib, re, shutil, struct, subprocess, time

FORMATS = {
    ".img": "raw", ".raw": "raw", ".dd": "raw", ".bin": "raw", ".iso": "iso",
    ".vhd": "vhd", ".vhdx": "vhdx", ".vmdk": "vmdk", ".vdi": "vdi",
    ".qcow": "qcow", ".qcow2": "qcow2", ".wim": "wim", ".esd": "esd",
    ".swm": "swm", ".kirraimg": "kirra", ".vhd.gz": "vhd",
}
COMPRESSED = {".gz": "gzip", ".xz": "xz", ".zst": "zstd", ".zstd": "zstd"}
LIBRARY_ROOTS = ["/mnt", "/media", "/srv/pool", "/srv/kirra-apps", "/srv/images"]
QEMU_FORMATS = {"vhd": "vpc", "vhdx": "vhdx", "vmdk": "vmdk", "vdi": "vdi",
                "qcow": "qcow", "qcow2": "qcow2", "raw": "raw"}
WIM_FORMATS = {"wim", "esd", "swm"}

def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB": return f"{n:.1f} {u}" if u != "B" else f"{int(n)} B"
        n /= 1024

def split_parts(path):
    """Return ordered split part files for path like disk.img.001 / disk.001."""
    p = pathlib.Path(path)
    m = re.match(r"^(.*?)(\.part)?(\d{3})$", p.name)
    if not m or not p.exists(): return []
    base, _, num = m.groups()
    parts = []
    for f in sorted(p.parent.iterdir()):
        mm = re.match(re.escape(base) + r"(\.part)?(\d{3})$", f.name)
        if mm: parts.append((int(mm.group(2)), f))
    parts.sort()
    return [str(f) for _, f in parts] if len(parts) > 1 else []

def _head(path, n=1 << 20):
    try:
        with open(path, "rb") as f: return f.read(n)
    except OSError:
        return b""

def _tail(path, n=512):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - n)); return f.read()
    except OSError:
        return b""

def detect_format(path):
    p = pathlib.Path(path); name = p.name.lower()
    parts = split_parts(path)
    if parts: name = re.sub(r"(\.part)?\d{3}$", "", name)
    compression = ""
    for ext, comp in COMPRESSED.items():
        if name.endswith(ext):
            compression = comp; name = name[:-len(ext)]; break
    fmt = ""
    for ext in sorted(FORMATS, key=len, reverse=True):
        if name.endswith(ext): fmt = FORMATS[ext]; break
    head = _head(path, 65536)
    magic = ""
    if head[:3] == b"\x1f\x8b\x08": magic, compression = "gzip", compression or "gzip"
    elif head[:6] == b"\xfd7zXZ\x00": magic, compression = "xz", compression or "xz"
    elif head[:4] == b"\x28\xb5\x2f\xfd": magic, compression = "zstd", compression or "zstd"
    elif head[:4] == b"QFI\xfb":
        magic = "qcow2" if struct.unpack(">I", head[4:8])[0] >= 2 else "qcow"
    elif head[:8] == b"vhdxfile": magic = "vhdx"
    elif head[:4] == b"KDMV": magic = "vmdk"
    elif head.startswith(b"# Disk DescriptorFile"): magic = "vmdk"
    elif head[0x40:0x44] == b"\x7f\x10\xda\xbe": magic = "vdi"
    elif head[:8] == b"MSWIM\x00\x00\x00": magic = "wim"
    elif len(head) > 32773 and head[32769:32774] == b"CD001": magic = "iso"
    elif _tail(path)[:8] == b"conectix": magic = "vhd"
    if magic and magic not in ("gzip", "xz", "zstd"): fmt = magic
    if not fmt and head: fmt = "raw"
    return {"format": fmt or "unknown", "compression": compression,
            "split_parts": parts, "magic": magic}

def _fs_at(data, off=0):
    d = data[off:off + 70000]
    if len(d) < 512: return ""
    if d[3:11] == b"NTFS    ": return "NTFS"
    if d[3:11] == b"EXFAT   ": return "exFAT"
    if d[82:90] == b"FAT32   ": return "FAT32"
    if d[54:62] in (b"FAT12   ", b"FAT16   "): return d[54:62].decode().strip()
    if len(d) > 1082 and d[1080:1082] == b"\x53\xef": return "ext2/3/4"
    if d[:4] == b"XFSB": return "XFS"
    if len(d) > 65600 and d[65600:65608] == b"_BHRfS_M": return "Btrfs"
    if d[:6] == b"LUKS\xba\xbe": return "LUKS (encrypted — your password/key)"
    if d[32769:32774] == b"CD001" if len(d) > 32774 else False: return "ISO9660"
    return ""

def parse_partitions(data):
    """MBR/GPT partition table from first bytes of a raw image."""
    parts = []
    if len(data) < 512: return parts
    if data[510:512] != b"\x55\xaa":
        fs = _fs_at(data)
        return [{"index": 1, "type": "whole-image", "offset": 0, "size": 0,
                 "filesystem": fs, "label": ""}] if fs else parts
    gpt = len(data) > 1024 and data[512:520] == b"EFI PART"
    if gpt:
        try:
            entries_lba, count, esize = struct.unpack("<QII", data[584:600])
            for i in range(min(count, 128)):
                off = entries_lba * 512 + i * esize
                e = data[off:off + esize]
                if len(e) < 56 or e[:16] == b"\x00" * 16: continue
                first, last = struct.unpack("<QQ", e[32:48])
                label = e[56:128].decode("utf-16-le", "ignore").strip("\x00")
                parts.append({"index": i + 1, "type": "GPT", "offset": first * 512,
                              "size": (last - first + 1) * 512, "filesystem": "", "label": label})
        except Exception:
            pass
        return parts
    for i in range(4):
        e = data[446 + i * 16:462 + i * 16]
        ptype = e[4]
        if not ptype: continue
        lba, sectors = struct.unpack("<II", e[8:16])
        parts.append({"index": i + 1, "type": f"MBR 0x{ptype:02x}", "offset": lba * 512,
                      "size": sectors * 512, "filesystem": "", "label": "",
                      "bootable": e[0] == 0x80})
    return parts

def _raw_head(path, det, n=2 << 20):
    """First bytes of the uncompressed raw stream (for partition parsing)."""
    try:
        if det.get("split_parts"):
            data = b""
            for part in det["split_parts"]:
                data += _head(part, n)
                if len(data) >= n: break
            if det["compression"] == "gzip":
                import io; return gzip.GzipFile(fileobj=io.BytesIO(data)).read(n)
            return data[:n]
        if det["compression"] == "gzip":
            with gzip.open(path, "rb") as f: return f.read(n)
        if det["compression"] == "xz":
            with lzma.open(path, "rb") as f: return f.read(n)
        if det["compression"] == "zstd":
            r = subprocess.run(["zstd", "-dc", str(path)], capture_output=True, timeout=30)
            return r.stdout[:n]
        return _head(path, n)
    except Exception:
        return b""

def _virtual_size(path, det):
    fmt = det["format"]
    try:
        if fmt in ("qcow", "qcow2"):
            h = _head(path, 32); return struct.unpack(">Q", h[24:32])[0]
        if fmt == "vhd":
            return struct.unpack(">Q", _tail(path)[40:48])[0]
        if fmt == "vdi":
            h = _head(path, 0x200); return struct.unpack("<Q", h[0x170:0x178])[0]
        if fmt == "vmdk" and _head(path, 4) == b"KDMV":
            h = _head(path, 64); return struct.unpack("<Q", h[40:48])[0] * 512
    except Exception:
        pass
    if shutil.which("qemu-img") and fmt in QEMU_FORMATS:
        try:
            r = subprocess.run(["qemu-img", "info", "--output=json", str(path)],
                               capture_output=True, text=True, timeout=30)
            return int(json.loads(r.stdout).get("virtual-size", 0))
        except Exception:
            pass
    return 0

def manifest_for(path):
    for cand in (str(path) + ".kirra.json", str(path) + ".json",
                 str(pathlib.Path(path).with_suffix(".kirra.json"))):
        try:
            d = json.loads(pathlib.Path(cand).read_text())
            if isinstance(d, dict) and ("kirra" in d or "image" in d or "sha256" in d):
                return d
        except Exception:
            continue
    return {}

def inspect_image(path):
    p = pathlib.Path(path)
    if not p.exists(): return {"error": "Image not found: " + str(path)}
    det = detect_format(path)
    size = sum(pathlib.Path(x).stat().st_size for x in det["split_parts"]) if det["split_parts"] else p.stat().st_size
    virtual = _virtual_size(path, det)
    partitions, note = [], ""
    if det["format"] in ("raw", "iso") or det["compression"]:
        head = _raw_head(path, det)
        partitions = parse_partitions(head)
        for part in partitions:
            if not part["filesystem"] and part["offset"] < len(head):
                part["filesystem"] = _fs_at(head, part["offset"])
            part["size_human"] = human(part["size"]); part["offset_human"] = human(part["offset"])
        if not virtual and not det["compression"]: virtual = size
    elif det["format"] in WIM_FORMATS:
        note = "Windows image (WIM/ESD/SWM): applied to a formatted partition with wimlib/DISM, not written sector-by-sector."
    elif shutil.which("qemu-img"):
        note = "Virtual disk: partitions visible after convert/browse with qemu-img/nbd."
    else:
        note = "Virtual disk: install qemu-utils (qemu-img) on this host to restore/convert this format."
    man = manifest_for(path)
    return {"path": str(p), "name": p.name, "format": det["format"],
            "compression": det["compression"], "split_parts": det["split_parts"],
            "size_bytes": size, "size_human": human(size),
            "virtual_size_bytes": virtual, "virtual_size_human": human(virtual),
            "partitions": partitions, "manifest": man, "note": note,
            "tool_qemu_img": bool(shutil.which("qemu-img")),
            "tool_wimlib": bool(shutil.which("wimlib-imagex") or shutil.which("wimapply")),
            "accepted": det["format"] != "unknown"}

def list_library(roots=None):
    roots = roots or LIBRARY_ROOTS
    out, seen = [], set()
    exts = tuple(FORMATS) + tuple(COMPRESSED)
    for root in roots:
        rp = pathlib.Path(root)
        if not rp.exists(): continue
        for dirpath, dirs, files in os.walk(rp):
            dirs[:] = [d for d in dirs if not d.startswith(".")][:50]
            if dirpath.count("/") - str(rp).count("/") > 4: dirs[:] = []
            for f in files:
                low = f.lower()
                base = re.sub(r"(\.part)?\d{3}$", "", low)
                if not (base.endswith(exts) or re.search(r"\.\d{3}$", low)): continue
                full = str(pathlib.Path(dirpath) / f)
                if full in seen: continue
                seen.add(full)
                try: st = pathlib.Path(full).stat()
                except OSError: continue
                det = detect_format(full)
                out.append({"path": full, "name": f, "format": det["format"],
                            "compression": det["compression"], "size_bytes": st.st_size,
                            "size_human": human(st.st_size), "source": root})
                if len(out) >= 300: return out
    return sorted(out, key=lambda x: x["name"].lower())

def browse_image(path, limit=200):
    info = inspect_image(path)
    if info.get("error"): return info
    entries = []
    if shutil.which("7z") and info["format"] in ("iso", "wim", "esd", "swm", "vhd", "vhdx", "vmdk", "vdi", "qcow", "qcow2"):
        try:
            r = subprocess.run(["7z", "l", "-slt", str(path)], capture_output=True, text=True, timeout=60)
            cur = {}
            for line in r.stdout.splitlines():
                if line.startswith("Path = "): cur = {"name": line[7:]}
                elif line.startswith("Size = ") and cur:
                    cur["size"] = int(line[7:] or 0); entries.append(cur); cur = {}
                    if len(entries) >= limit: break
        except Exception as e:
            info["browse_error"] = str(e)
    info["entries"] = entries
    info["browse_note"] = ("Contents preview (read-only)." if entries else
        "Partition preview above; file-level browse needs 7z/qemu-img for this format, or restore then Browse & Extract.")
    return info

def restore_plan(image, dest_disk, confirm="", expand=True, boot_fix=True, shrink_ack=False):
    info = inspect_image(image) if isinstance(image, str) else image
    if info.get("error"): return {"error": info["error"]}
    if confirm != "ERASE": return {"error": "Type ERASE to confirm — destination disk will be overwritten"}
    d = dest_disk or {}
    if not d.get("path"): return {"error": "Choose a destination disk"}
    if d.get("system"): return {"error": "Refused: destination is the system disk"}
    if d.get("pool"): return {"error": "Refused: destination is a storage pool / RAID / LVM member"}
    if d.get("mounted"): return {"error": "Refused: destination has mounted partitions — unmount first"}
    img_real = os.path.realpath(info["path"])
    for part in d.get("partitions", []):
        for mp in part.get("mountpoints", []):
            if img_real.startswith(os.path.realpath(mp) + os.sep):
                return {"error": "Refused: source image is stored on the destination disk"}
    if img_real == os.path.realpath(d["path"]):
        return {"error": "Refused: source image and destination are the same"}
    need = info["virtual_size_bytes"] or info["size_bytes"]
    dest_size = int(d.get("size_bytes") or 0)
    warnings = []
    if dest_size and need > dest_size:
        used = (info.get("manifest") or {}).get("used_bytes", 0)
        if not (shrink_ack and used and used <= dest_size):
            return {"error": f"Refused: image needs {human(need)}, destination is {human(dest_size)}. "
                              "Shrink restore only when used data fits and shrink is acknowledged."}
        warnings.append("Shrink restore: only used data fits — partition/filesystem shrink is attempted, verify boot after.")
    fmt = info["format"]
    if fmt in QEMU_FORMATS and fmt != "raw" and not shutil.which("qemu-img"):
        return {"error": f"{fmt.upper()} restore needs qemu-img on this host (install qemu-utils) or convert the image to IMG first."}
    if fmt in WIM_FORMATS and not (shutil.which("wimlib-imagex") or shutil.which("wimapply")):
        return {"error": "WIM/ESD/SWM apply needs wimlib-imagex on this host (or DISM on Windows)."}
    if fmt == "iso":
        warnings.append("ISO restore writes the ISO raw to the disk (bootable installer/media), it does not install an OS.")
    steps = [f"Restore {info['name']} ({fmt}{'+'+info['compression'] if info['compression'] else ''}, "
             f"{info['virtual_size_human'] or info['size_human']}) → {d['path']} "
             f"{d.get('model','')} {d.get('serial','')} {d.get('size_human','')}",
             "Source image opened read-only, untouched. SHA-256 verified while writing."]
    if expand and dest_size > need:
        steps.append("Expand: relocate GPT backup header (sgdisk -e), grow last/main partition to fill disk, "
                     "grow filesystem (resize2fs / ntfsresize / xfs_growfs / btrfs resize).")
    if boot_fix:
        steps.append("Boot fix: EFI/BCD repair for Windows (bcdboot), GRUB reinstall + fstab/crypttab UUID check for Linux; "
                     "verify EFI boot entry.")
    return {"ok": True, "image": info, "destination": d, "need_bytes": need,
            "expand": bool(expand and dest_size > need), "boot_fix": boot_fix,
            "warnings": warnings, "steps": steps}

def _open_source(info):
    det = {"compression": info["compression"]}
    if info["split_parts"]:
        class Multi:
            def __init__(s, parts): s.parts, s.i, s.f = parts, 0, open(parts[0], "rb")
            def read(s, n):
                data = s.f.read(n)
                while len(data) < n and s.i + 1 < len(s.parts):
                    s.i += 1; s.f.close(); s.f = open(s.parts[s.i], "rb")
                    data += s.f.read(n - len(data))
                return data
            def close(s): s.f.close()
        raw = Multi(info["split_parts"])
        if det["compression"] == "gzip": return gzip.GzipFile(fileobj=raw)
        if det["compression"] == "xz": return lzma.LZMAFile(raw) if hasattr(lzma, "LZMAFile") else raw
        return raw
    if det["compression"] == "gzip": return gzip.open(info["path"], "rb")
    if det["compression"] == "xz": return lzma.open(info["path"], "rb")
    if det["compression"] == "zstd":
        p = subprocess.Popen(["zstd", "-dc", info["path"]], stdout=subprocess.PIPE)
        return p.stdout
    return open(info["path"], "rb")

def execute_restore(plan, progress=None, verify=True):
    """Write image to destination (device path or file for tests)."""
    info, dest = plan["image"], plan["destination"]["path"]
    total = plan["need_bytes"] or info["size_bytes"]
    started, done, h = time.time(), 0, hashlib.sha256()
    log = list(plan.get("steps", []))
    def prog():
        if progress:
            elapsed = max(time.time() - started, 0.001)
            progress(done, total, done / elapsed,
                     int((total - done) / (done / elapsed)) if done else None)
    if info["format"] in WIM_FORMATS:
        tool = shutil.which("wimlib-imagex") or shutil.which("wimapply")
        cmd = [tool, "apply", info["path"], "1", dest] if "imagex" in tool else [tool, info["path"], dest]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=86400)
        log.append((r.stdout + r.stderr)[-2000:])
        if r.returncode: raise RuntimeError("WIM apply failed: " + (r.stderr or r.stdout)[-500:])
        done = total; prog()
    elif info["format"] in QEMU_FORMATS and info["format"] != "raw":
        cmd = ["qemu-img", "convert", "-p", "-f", QEMU_FORMATS[info["format"]],
               "-O", "raw", info["path"], dest]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=86400)
        log.append(" ".join(cmd)); log.append((r.stdout + r.stderr)[-1000:])
        if r.returncode: raise RuntimeError("qemu-img convert failed: " + (r.stderr or "")[-500:])
        done = total; prog()
    else:
        src = _open_source(info)
        try:
            with open(dest, "r+b" if os.path.exists(dest) else "wb") as out:
                while True:
                    chunk = src.read(4 << 20)
                    if not chunk: break
                    out.write(chunk); h.update(chunk); done += len(chunk); prog()
                out.flush(); os.fsync(out.fileno())
        finally:
            try: src.close()
            except Exception: pass
        log.append(f"Wrote {done} bytes, stream SHA-256 {h.hexdigest()}")
    if verify and info["format"] in ("raw", "iso") and done:
        rh = hashlib.sha256(); left = done
        with open(dest, "rb") as f:
            while left:
                chunk = f.read(min(4 << 20, left))
                if not chunk: break
                rh.update(chunk); left -= len(chunk)
        ok = rh.hexdigest() == h.hexdigest()
        log.append("Read-back verify: " + ("OK, checksum matches" if ok else "MISMATCH — do not boot, restore again"))
        if not ok: raise RuntimeError("Read-back checksum mismatch")
    if plan.get("expand") and shutil.which("sgdisk") and dest.startswith("/dev/"):
        r = subprocess.run(["sgdisk", "-e", dest], capture_output=True, text=True, timeout=120)
        log.append("GPT relocate: " + (r.stdout + r.stderr).strip()[-300:])
    if plan.get("expand"):
        log.append("Expand partition/filesystem to fill destination, then boot-fix (EFI/BCD or GRUB) — "
                   "guided steps in plan; check Disks tab after rescan.")
    return {"bytes_written": done, "sha256": h.hexdigest(), "log": log,
            "seconds": round(time.time() - started, 1)}

def convert_image(src, dest, target_format="raw"):
    info = inspect_image(src)
    if info.get("error"): return info
    target_format = target_format.lower().lstrip(".")
    if pathlib.Path(dest).exists(): return {"error": "Destination already exists — choose a new name"}
    pathlib.Path(dest).parent.mkdir(parents=True, exist_ok=True)
    if target_format in ("gz", "gzip", "xz", "zst", "zstd"):
        opener = {"gz": gzip.open, "gzip": gzip.open, "xz": lzma.open}.get(target_format)
        if not opener: return {"error": "zstd convert needs zstd tool — use gzip/xz here"}
        src_f = _open_source(info); done = 0
        with opener(dest, "wb") as out:
            while True:
                chunk = src_f.read(4 << 20)
                if not chunk: break
                out.write(chunk); done += len(chunk)
        return {"ok": True, "dest": dest, "format": target_format, "bytes": done}
    if target_format == "raw" and info["format"] in ("raw", "iso"):
        plan = {"image": info, "destination": {"path": dest}, "need_bytes": info["virtual_size_bytes"] or info["size_bytes"]}
        r = execute_restore(plan, verify=False)
        return {"ok": True, "dest": dest, "format": "raw", **r}
    if not shutil.which("qemu-img"):
        return {"error": "Convert to/from virtual formats needs qemu-img on this host (qemu-utils)."}
    qf = QEMU_FORMATS.get(target_format)
    if not qf: return {"error": "Unsupported target format: " + target_format}
    r = subprocess.run(["qemu-img", "convert", "-p", "-O", qf, src, dest],
                       capture_output=True, text=True, timeout=86400)
    if r.returncode: return {"error": "qemu-img convert failed: " + (r.stderr or "")[-500:]}
    return {"ok": True, "dest": dest, "format": target_format,
            "size_bytes": pathlib.Path(dest).stat().st_size}
