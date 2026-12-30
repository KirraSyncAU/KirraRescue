#!/usr/bin/env python3
"""KirraRescue data recovery scan — clean-room signature carver + lost
partition search. Source is always opened read-only; scan state and
recovered files are never written to the source disk.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import hashlib, json, os, pathlib, secrets, shutil, struct, subprocess, threading, time

# type -> (category, header, footer or None, max_bytes)
SIGNATURES = {
    "jpg": ("photo", b"\xff\xd8\xff", b"\xff\xd9", 64 << 20),
    "png": ("photo", b"\x89PNG\r\n\x1a\n", b"IEND\xaeB`\x82", 64 << 20),
    "gif": ("photo", b"GIF8", b"\x00\x3b", 32 << 20),
    "bmp": ("photo", b"BM", None, 64 << 20),
    "webp": ("photo", b"RIFF", None, 64 << 20),
    "pdf": ("document", b"%PDF-", b"%%EOF", 256 << 20),
    "zip": ("archive", b"PK\x03\x04", b"PK\x05\x06", 2 << 30),
    "gz": ("archive", b"\x1f\x8b\x08", None, 2 << 30),
    "7z": ("archive", b"7z\xbc\xaf\x27\x1c", None, 2 << 30),
    "rar": ("archive", b"Rar!\x1a\x07", None, 2 << 30),
    "mp4": ("video", b"ftyp", None, 4 << 30),
    "mp3": ("audio", b"ID3", None, 256 << 20),
    "wav": ("audio", b"RIFF", None, 2 << 30),
    "sqlite": ("document", b"SQLite format 3\x00", None, 2 << 30),
}
# mp4/wav/webp headers are not at offset 0 of the file; handled specially.
HEADER_BACK = {"mp4": 4}
CATEGORIES = {"photo", "document", "video", "audio", "archive"}
TOOLS = ["testdisk", "photorec", "foremost", "scalpel", "extundelete",
         "debugfs", "ntfsundelete", "fls", "icat", "ddrescue"]

def tool_status():
    found = {t: bool(shutil.which(t)) for t in TOOLS}
    return {"tools": found,
            "message": ("External recovery tools found: " + ", ".join(t for t, ok in found.items() if ok)
                        if any(found.values()) else
                        "No external recovery tools installed — using the built-in KirraRescue carver. "
                        "Install testdisk/photorec for extra filesystem-aware recovery."),
            "builtin_carver": True}

def _riff_size(data, off):
    if off + 8 <= len(data):
        return struct.unpack("<I", data[off + 4:off + 8])[0] + 8
    return None

def _mp4_size(f, off, total):
    """Walk top-level MP4 boxes from file start; return total length."""
    pos, end = off, off
    try:
        while pos + 8 <= total:
            f.seek(pos); hdr = f.read(16)
            if len(hdr) < 8: break
            size = struct.unpack(">I", hdr[:4])[0]
            if size == 1 and len(hdr) >= 16:
                size = struct.unpack(">Q", hdr[8:16])[0]
            elif size == 0:
                size = total - pos
            boxtype = hdr[4:8]
            if size < 8 or not all(32 <= c < 127 for c in boxtype): break
            if boxtype not in (b"ftyp", b"free", b"skip", b"mdat", b"moov", b"wide",
                               b"pnot", b"uuid", b"meta", b"mvhd", b"trak", b"udta"): break
            end = pos + size; pos = end
            if end >= total: break
    except OSError:
        pass
    return max(end - off, 0)

def _find_end(f, start, ext, total, next_header):
    """Return (length, confidence). Footer/size based where possible."""
    cat, header, footer, maxlen = SIGNATURES[ext]
    limit = min(total, start + maxlen, next_header or total)
    if ext in ("webp", "wav"):
        f.seek(start); head = f.read(16)
        n = _riff_size(head, 0)
        if n and 12 <= n <= limit - start:
            kind = head[8:12]
            if (ext == "webp" and kind == b"WEBP") or (ext == "wav" and kind == b"WAVE"):
                return n, "high"
        return 0, "low"
    if ext == "mp4":
        n = _mp4_size(f, start, limit)
        return (n, "high") if n >= 16 else (0, "low")
    if ext == "bmp":
        f.seek(start); head = f.read(14)
        if len(head) >= 6:
            n = struct.unpack("<I", head[2:6])[0]
            if 26 <= n <= limit - start: return n, "high"
        return 0, "low"
    if ext == "zip":
        # End-of-central-directory record: PK\x05\x06 + 18 bytes + comment.
        pos = start
        while pos < limit:
            f.seek(pos); chunk = f.read(min(1 << 20, limit - pos))
            if not chunk: break
            i = chunk.rfind(footer)
            if i >= 0 and pos + i + 22 <= limit:
                comment = struct.unpack("<H", chunk[i + 20:i + 22])[0] if i + 22 <= len(chunk) else 0
                return pos + i + 22 + comment - start, "high"
            if len(chunk) < (1 << 20): break
            pos += len(chunk) - 22
        return max(limit - start, 0), "medium"
    if footer:
        pos = start + len(header)
        while pos < limit:
            f.seek(pos); chunk = f.read(min(1 << 20, limit - pos))
            if not chunk: break
            i = chunk.find(footer)
            if i >= 0:
                return pos + i + len(footer) - start, "high"
            pos += max(len(chunk) - len(footer), 1)
        return max(limit - start, 0), "medium"
    return max(limit - start, 0), "medium"

def _valid_header(data, i, ext):
    if ext == "jpg": return i + 3 < len(data) and data[i + 3] in (0xE0, 0xE1, 0xE8, 0xDB, 0xEE)
    if ext == "gif": return data[i:i + 6] in (b"GIF87a", b"GIF89a")
    if ext == "bmp": return i + 14 <= len(data) and struct.unpack("<I", data[i + 10:i + 14])[0] in range(14, 4096)
    if ext in ("webp", "wav"):
        return i + 12 <= len(data) and data[i + 8:i + 12] in (b"WEBP", b"WAVE")
    if ext == "mp4":
        return i + 8 <= len(data) and data[i + 4:i + 8] in (
            b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash", b"iso5", b"iso6")
    return True

def source_size(path, size_hint=0):
    p = pathlib.Path(path)
    try:
        if p.is_file(): return p.stat().st_size
    except OSError:
        pass
    try:
        with open(path, "rb") as f:
            return f.seek(0, os.SEEK_END)
    except OSError:
        # Windows raw device (\\.\PhysicalDriveN): seek-to-end is not
        # supported; caller passes the detected disk size as hint.
        if size_hint: return int(size_hint)
        raise

def base_disk(dev):
    """sda1->sda, nvme0n1p2->nvme0n1, mmcblk0p1->mmcblk0."""
    name = pathlib.Path(dev).name
    for sep in ("nvme", "mmcblk"):
        if name.startswith(sep):
            head = name.split("p")[0]
            return head
    return name.rstrip("0123456789")

def dest_on_source_disk(source, dest, mounts=None):
    """True when dest folder lives on the same physical disk as a device
    source. Image-file sources: only refuse overwriting the image itself
    or writing into it; same-filesystem is warned by the caller."""
    src, dst = pathlib.Path(source), pathlib.Path(dest)
    try:
        if src.resolve() == dst.resolve(): return True
        if src.is_file() and dst.resolve().is_relative_to(src.resolve()): return True
    except Exception:
        pass
    if str(source).startswith("\\.\\PhysicalDrive"):
        # Windows: caller (app) checks dest drive letter vs source disk
        # number via windows_engine.validate_recovery_dest.
        return False
    if not str(source).startswith("/dev/"):
        return False
    if mounts is None:
        mounts = []
        try:
            for line in pathlib.Path("/proc/mounts").read_text().splitlines():
                parts = line.split()
                if len(parts) >= 2: mounts.append((parts[0], parts[1].replace("\\040", " ")))
        except OSError:
            pass
    dst_abs = str(dst if dst.is_absolute() else pathlib.Path.cwd() / dst)
    best = ""
    dev = ""
    for d, mnt in mounts:
        if dst_abs == mnt or dst_abs.startswith(mnt.rstrip("/") + "/"):
            if len(mnt) >= len(best): best, dev = mnt, d
    return bool(dev.startswith("/dev/")) and base_disk(dev) == base_disk(source)

def validate_scan(source, dest, data_dir):
    if not source: return "Choose a disk, partition or image file to scan"
    if not os.path.exists(source): return "Source not found — rescan disks or check the image path"
    if pathlib.Path(source).is_dir(): return "Source is a folder — choose a disk, partition or image file"
    if dest:
        if dest_on_source_disk(source, dest):
            return "Refused: destination is on the source disk — recovered files must go to a different disk"
        try:
            if pathlib.Path(dest).resolve() == pathlib.Path(data_dir).resolve():
                return "Refused: choose a recovery destination folder, not the scan-state folder"
        except Exception:
            pass
    try:
        if pathlib.Path(data_dir).resolve().is_relative_to(pathlib.Path(source).resolve()):
            return "Refused: scan state would be saved on the source"
    except Exception:
        pass
    return ""

# ---- lost partition search -------------------------------------------------
FS_SIGS = [
    ("ext2/3/4", 1080, b"\x53\xef"),          # superblock magic at +1024+56
    ("NTFS", 3, b"NTFS    "),
    ("exFAT", 3, b"EXFAT   "),
    ("FAT32", 82, b"FAT32   "),
    ("FAT16", 54, b"FAT16   "),
    ("XFS", 0, b"XFSB"),
    ("Btrfs", 65600, b"_BHRfS_M"),
    ("swap", 4086, b"SWAPSPACE2"),
    ("LUKS", 0, b"LUKS\xba\xbe"),
]

def find_lost_partitions(path, step=512, limit=None, progress=None):
    """Scan sector-aligned offsets for filesystem signatures. Read-only.
    Returns candidates with preview info; never writes a partition table."""
    total = source_size(path); limit = min(total, limit or total)
    found, seen = [], set()
    chunk_size = 4 << 20
    with open(path, "rb") as f:
        pos = 0
        while pos < limit:
            f.seek(pos); data = f.read(min(chunk_size, limit - pos))
            if not data: break
            for fstype, back, magic in FS_SIGS:
                start = 0
                while True:
                    i = data.find(magic, start)
                    if i < 0: break
                    start = i + 1
                    part_off = pos + i - back
                    if part_off < 0 or part_off % step: continue
                    if (part_off, fstype) in seen: continue
                    seen.add((part_off, fstype))
                    label = ""
                    if fstype.startswith("ext"):
                        f.seek(part_off + 1024 + 120); label = f.read(16).split(b"\x00")[0].decode("utf-8", "ignore")
                    elif fstype in ("NTFS", "exFAT", "FAT32", "FAT16"):
                        f.seek(part_off + 71 if fstype == "NTFS" else part_off + 11)
                        label = f.read(11).decode("utf-8", "ignore").strip()
                    found.append({"offset": part_off, "offset_human": f"{part_off/1e6:.1f} MB",
                                  "fstype": fstype, "label": label, "state": "found",
                                  "preview": f"{fstype} filesystem signature at sector {part_off//512}"
                                             + (f", label {label!r}" if label else "")})
            pos += len(data)
            if progress: progress(pos, limit)
    found.sort(key=lambda x: x["offset"])
    for i, p in enumerate(found):
        nxt = found[i + 1]["offset"] if i + 1 < len(found) else total
        p["size_estimate"] = max(nxt - p["offset"], 0)
    return found

def existing_partitions(path):
    """Parse MBR partition entries (GPT protective noted). Read-only."""
    out = []
    try:
        with open(path, "rb") as f:
            mbr = f.read(512)
        if len(mbr) == 512 and mbr[510:512] == b"\x55\xaa":
            for i in range(4):
                e = mbr[446 + i * 16:446 + (i + 1) * 16]
                ptype, lba, sectors = e[4], struct.unpack("<I", e[8:12])[0], struct.unpack("<I", e[12:16])[0]
                if ptype and sectors:
                    out.append({"index": i + 1, "type": hex(ptype), "offset": lba * 512,
                                "size": sectors * 512, "gpt_protective": ptype == 0xEE})
    except OSError:
        pass
    return out

# ---- scan session ----------------------------------------------------------
class Scan:
    def __init__(self, source, mode="carving", depth="deep", types=None,
                 data_dir=None, source_info=None, journal=None):
        self.id = secrets.token_hex(4)
        self.source, self.mode, self.depth = source, mode, depth
        self.types = [t for t in (types or list(SIGNATURES)) if t in SIGNATURES]
        self.data_dir = pathlib.Path(data_dir or ".kirrarescue-scans")
        self.source_info = source_info or {}
        self.journal = journal or (lambda *a, **k: None)
        self.status = "ready"; self.scanned = 0; self.total = 0
        self.found = []; self.partitions = []; self.errors = []; self.bad_areas = []
        self.started = time.time(); self.elapsed = 0
        self._pause = threading.Event(); self._pause.set()
        self._stop = False; self.thread = None
        self.note = ""

    # -- state save/load (never on source: caller validates data_dir) --
    def state_path(self): return self.data_dir / "scans" / f"{self.id}.json"
    def save(self):
        p = self.state_path(); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(include_found=True), indent=1))
        return str(p)
    @classmethod
    def load(cls, path, data_dir=None, journal=None):
        d = json.loads(pathlib.Path(path).read_text())
        s = cls(d["source"], d["mode"], d["depth"], d["types"],
                data_dir or pathlib.Path(path).parent.parent, d.get("source_info"), journal)
        s.id, s.found, s.partitions = d["id"], d.get("found", []), d.get("partitions", [])
        s.scanned, s.total, s.errors = d.get("scanned", 0), d.get("total", 0), d.get("errors", [])
        s.status = "paused" if d.get("status") in ("running", "paused") else d.get("status", "ready")
        if s.status == "paused": s._pause.clear()
        return s
    def export(self): return self.to_dict(include_found=True)

    def to_dict(self, include_found=False):
        elapsed = self.elapsed + (time.time() - self.started if self.status == "running" else 0)
        speed = self.scanned / elapsed if elapsed > 0 else 0
        d = {"id": self.id, "source": self.source, "mode": self.mode, "depth": self.depth,
             "types": self.types, "status": self.status, "scanned": self.scanned,
             "total": self.total,
             "progress": round(100 * self.scanned / self.total, 1) if self.total else 0,
             "speed_bps": round(speed), "eta_seconds": round((self.total - self.scanned) / speed) if speed else None,
             "found_count": len(self.found),
             "by_type": {t: sum(1 for x in self.found if x["ext"] == t) for t in sorted({x["ext"] for x in self.found})},
             "partitions": self.partitions, "errors": self.errors[-20:],
             "bad_areas": self.bad_areas[-20:], "source_info": self.source_info,
             "note": self.note, "tools": tool_status()}
        if include_found: d["found"] = self.found
        return d

    def pause(self):
        if self.status == "running":
            self._pause.clear(); self.status = "paused"; self.save()
            self.journal("Recovery scan paused", f"{self.source} {self.scanned}/{self.total}")
    def resume(self):
        if self.status in ("paused", "ready", "stopped"):
            self._stop = False; self._pause.set()
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()
            else:
                self.status = "running"
            self.journal("Recovery scan resumed", self.source)
    def stop(self):
        self._stop = True; self._pause.set()
        if self.status in ("running", "paused"):
            self.status = "stopped"; self.save()
            self.journal("Recovery scan stopped", f"{self.source} found {len(self.found)}")

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()
        return self

    def _deleted_listing(self):
        """Filesystem-aware deleted listing where a tool exists (ext)."""
        notes = []
        if shutil.which("debugfs"):
            try:
                r = subprocess.run(["debugfs", "-R", "lsdel", self.source],
                                   capture_output=True, text=True, timeout=60)
                lines = [l for l in r.stdout.splitlines() if l.strip() and "Inode" not in l]
                if lines:
                    notes.append(f"debugfs lists {len(lines)} deleted inode(s); carving below recovers content")
            except Exception as e:
                notes.append(f"debugfs deleted listing failed: {e}")
        if shutil.which("photorec"):
            notes.append("photorec available for filesystem-aware carving; built-in carver used for live preview")
        return notes

    def _run(self):
        self.status = "running"; self.started = time.time()
        self.journal("Recovery scan started",
                     f"{self.mode}/{self.depth} {self.source} types={','.join(self.types)}", result="running")
        try:
            self.total = source_size(self.source, (self.source_info or {}).get('size_bytes', 0))
            if self.mode == "lost-partition":
                self.partitions = find_lost_partitions(
                    self.source, progress=lambda p, t: setattr(self, "scanned", p))
                self.scanned = self.total
            else:
                if self.mode in ("deleted", "formatted", "raw"):
                    self.note = " ".join(self._deleted_listing()) or \
                        "No filesystem deleted-listing tool for this volume — signature carving used (works on formatted/RAW)."
                self._carve()
            if not self._stop:
                self.status = "done"; self.scanned = self.total
        except Exception as e:
            self.status = "error"; self.errors.append(str(e))
            self.journal("Recovery scan error", str(e), result="error")
        self.elapsed += time.time() - self.started
        try: self.save()
        except Exception as e: self.errors.append(f"save state: {e}")
        self.journal("Recovery scan " + self.status,
                     f"{self.source} found {len(self.found)} file(s), {len(self.partitions)} partition candidate(s)",
                     result=self.status)

    def _carve(self):
        align = 512 if self.depth == "quick" else 1
        headers = []  # (offset, ext)
        known = {(x["offset"], x["ext"]) for x in self.found}
        chunk_size = 4 << 20; overlap = 64
        pos = self.scanned if self.scanned < self.total else 0
        with open(self.source, "rb") as f:
            while pos < self.total and not self._stop:
                self._pause.wait()
                if self._stop: break
                f.seek(pos)
                try:
                    data = f.read(min(chunk_size, self.total - pos))
                except OSError as e:
                    self.bad_areas.append({"offset": pos, "error": str(e)})
                    pos += chunk_size; self.scanned = pos; continue
                if not data: break
                for ext in self.types:
                    header = SIGNATURES[ext][1]
                    start = 0
                    while True:
                        i = data.find(header, start)
                        if i < 0: break
                        start = i + 1
                        off = pos + i - HEADER_BACK.get(ext, 0)
                        if off < 0 or (align > 1 and off % align): continue
                        if ext in ("webp", "wav"):
                            if not _valid_header(data, i, ext): continue
                            want = "webp" if data[i + 8:i + 12] == b"WEBP" else "wav"
                            if ext != want: continue
                        elif not _valid_header(data, i, ext):
                            continue
                        if (off, ext) not in known:
                            headers.append((off, ext)); known.add((off, ext))
                pos += max(len(data) - overlap, 1) if pos + len(data) < self.total else len(data)
                self.scanned = min(pos, self.total)
                self._materialise(f, headers)
                headers = []
                if self.scanned % (64 << 20) < chunk_size:
                    try: self.save()
                    except Exception: pass
        with open(self.source, "rb") as f:
            self._materialise(f, headers)

    def _materialise(self, f, headers):
        headers = sorted(set(headers))
        for idx, (off, ext) in enumerate(headers):
            nxt = headers[idx + 1][0] if idx + 1 < len(headers) else None
            length, conf = _find_end(f, off, ext, self.total, nxt)
            if length <= 0: continue
            # Skip headers embedded inside an already-found file.
            if any(x["offset"] < off < x["offset"] + x["size"] for x in self.found):
                continue
            h = hashlib.sha256()
            f.seek(off); remaining = length
            while remaining > 0:
                block = f.read(min(1 << 20, remaining))
                if not block: break
                h.update(block); remaining -= len(block)
            n = len(self.found) + 1
            self.found.append({"id": n, "name": f"recovered_{n:04d}.{ext}", "ext": ext,
                               "category": SIGNATURES[ext][0], "offset": off, "size": length,
                               "confidence": conf, "sha256": h.hexdigest(), "state": "found"})
        self.found.sort(key=lambda x: x["offset"])

    def preview(self, file_id, max_bytes=2 << 20):
        item = next((x for x in self.found if x["id"] == int(file_id)), None)
        if not item: raise ValueError("File not in scan results")
        with open(self.source, "rb") as f:
            f.seek(item["offset"]); data = f.read(min(item["size"], max_bytes))
        return item, data

    def recover(self, dest, ids=None, actor="system"):
        err = validate_scan(self.source, dest, self.data_dir)
        if err: raise ValueError(err)
        if not dest: raise ValueError("Choose a recovery destination folder (different disk)")
        destp = pathlib.Path(dest); destp.mkdir(parents=True, exist_ok=True)
        items = [x for x in self.found if ids is None or x["id"] in ids]
        recovered, errors = [], []
        with open(self.source, "rb") as f:
            for item in items:
                rel = pathlib.Path(item["category"]) / item["name"]
                out = destp / rel; out.parent.mkdir(parents=True, exist_ok=True)
                h = hashlib.sha256()
                try:
                    f.seek(item["offset"]); remaining = item["size"]
                    with open(out, "wb") as o:
                        while remaining > 0:
                            block = f.read(min(1 << 20, remaining))
                            if not block: break
                            o.write(block); h.update(block); remaining -= len(block)
                    ok = h.hexdigest() == item["sha256"]
                    recovered.append({**item, "path": str(out), "hash_ok": ok})
                    item["state"] = "recovered" if ok else "recovered-hash-mismatch"
                except OSError as e:
                    errors.append(f"{item['name']}: {e}"); item["state"] = "error"
        report = {"source": self.source, "source_info": self.source_info,
                  "scan_id": self.id, "mode": self.mode, "depth": self.depth,
                  "found": len(self.found), "recovered": len(recovered),
                  "errors": errors + self.errors, "bad_areas": self.bad_areas,
                  "files": recovered, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        (destp / "kirrarescue-recovery-report.json").write_text(json.dumps(report, indent=1))
        (destp / "kirrarescue-recovery-report.txt").write_text(
            f"KirraRescue recovery report\nSource: {self.source} {self.source_info}\n"
            f"Scan: {self.mode}/{self.depth} id {self.id}\nFound: {len(self.found)}  "
            f"Recovered: {len(recovered)}\nErrors: {errors or 'none'}\n" +
            "\n".join(f"{r['path']}  {r['size']} bytes  sha256 {r['sha256']}  hash_ok={r['hash_ok']}"
                      for r in recovered) + "\n")
        self.save()
        self.journal("Recovery files recovered",
                     f"{len(recovered)}/{len(items)} from {self.source} to {dest}", actor)
        return report
