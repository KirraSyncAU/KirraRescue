#!/usr/bin/env python3
"""KirraRescue Pre-Install Customize — Wallpaper / Lock / Logon images.

Rasel direction (30 Dec 2026): in Pre-Install Customize, browse/drag-drop
a wallpaper image and a separate lock/logon image (server/NAS path, this
computer picker/drag-drop, network/rclone path), preview, auto
resize/centre-crop to 1920x1080 JPG (also PNG), validate format/size, and
store into the required folders:

  KirraPreInstall/assets/wallpaper.jpg   (+ wallpaper.png)
  KirraPreInstall/assets/lockscreen.jpg  (+ lockscreen.png)
  OEM (ISO bundle, sources/$OEM$/$$ = C:\\Windows):
    C:\\Windows\\Web\\Wallpaper\\Kirra\\wallpaper.jpg / lockscreen.jpg
    C:\\Windows\\System32\\oobe\\info\\backgrounds\\backgroundDefault.jpg
  plus sources/$OEM$/$1/KirraDeploy/assets/* (= C:\\KirraDeploy\\assets)
  and the lock-screen registry policy applied by first-boot.ps1.

"Use same image" toggle mirrors one slot onto the other. Python Pillow is
used when available; without it a pure-Python PNG path (decode PNG,
centre-crop/resize, encode PNG) still works and a plain install message
explains JPG/other formats need Pillow. Never fake a resize.

Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import hashlib, io, json, pathlib, struct, time, zlib

TARGET_W, TARGET_H = 1920, 1080
MAX_INPUT_BYTES = 25 * 1024 * 1024          # 25 MB source cap
MIN_W, MIN_H = 320, 180                     # smaller = unusable wallpaper
MAX_PIXELS = 40_000_000                     # decompression-bomb guard
SLOTS = ("wallpaper", "lockscreen")
SLOT_LABELS = {"wallpaper": "Desktop wallpaper",
               "lockscreen": "Lock screen / logon image"}
ACCEPT_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
WINDOWS_TARGETS = {
    "wallpaper": r"C:\Windows\Web\Wallpaper\Kirra\wallpaper.jpg",
    "lockscreen": r"C:\Windows\Web\Wallpaper\Kirra\lockscreen.jpg",
    "oem_background": r"C:\Windows\System32\oobe\info\backgrounds\backgroundDefault.jpg",
}
BRANDING_DEFAULTS={"manufacturer":"KirraSyncAU","model":"","support_url":"https://github.com/KirraSyncAU","support_email":"KirraSyncAU@gmail.com","support_phone":""}
INSTALL_HINT = ("Install Pillow for full image support: NAS/Linux "
                "`apt install python3-pil`, Windows `py -m pip install Pillow` "
                "(or winget install Python.Python.3.12, then pip).")


def pillow_status():
    try:
        import PIL
        return {"available": True, "version": PIL.__version__,
                "message": f"Pillow {PIL.__version__} found — JPG/PNG/WebP/BMP/GIF "
                           "resize + centre-crop to 1920x1080 JPG and PNG ready."}
    except Exception:
        return {"available": False, "version": "",
                "message": "Pillow is not installed on this host yet — PNG images "
                           "still work (built-in pure-Python resize to 1920x1080 PNG); "
                           "JPG output and JPG/WebP/BMP/GIF input need Pillow. "
                           + INSTALL_HINT}


# --------------------------------------------------------------- validation
def sniff_format(data):
    """Magic-byte format sniff; extension alone is never trusted."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:2] == b"BM":
        return "bmp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def _header_dimensions(fmt, data):
    """Width/height from file headers (no Pillow needed). (0,0) unknown."""
    try:
        if fmt == "png" and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if fmt == "gif" and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if fmt == "bmp" and len(data) >= 26:
            w, h = struct.unpack("<ii", data[18:26])
            return abs(w), abs(h)
        if fmt == "jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seg
        if fmt == "webp" and len(data) >= 30:
            if data[12:16] == b"VP8X":
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return w, h
            if data[12:16] == b"VP8L" and len(data) >= 25:
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if data[12:16] == b"VP8 " and len(data) >= 30:
                w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
                return w, h
    except Exception:
        pass
    return 0, 0


def validate_image(data, name=""):
    """Validate bytes -> {format,width,height,size}. ValueError plainly."""
    if not data:
        raise ValueError("No image received — pick or drop an image file first.")
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError(f"Image is {len(data) // 1048576} MB — limit is "
                         f"{MAX_INPUT_BYTES // 1048576} MB. Export a smaller copy "
                         "(1920x1080 JPG is plenty) and try again.")
    fmt = sniff_format(data)
    if not fmt:
        raise ValueError("That file is not a JPG, PNG, WebP, BMP or GIF image "
                         "(checked by content, not just the name"
                         + (f" '{pathlib.Path(name).name}'" if name else "")
                         + "). Pick a real image file.")
    w, h = _header_dimensions(fmt, data)
    if w and h:
        if w < MIN_W or h < MIN_H:
            raise ValueError(f"Image is only {w}x{h} — too small for a wallpaper "
                             f"(minimum {MIN_W}x{MIN_H}, 1920x1080 or larger is best).")
        if w * h > MAX_PIXELS:
            raise ValueError(f"Image is {w}x{h} ({w * h // 1000000} megapixels) — "
                             "over the 40 megapixel safety limit. "
                             "Export a 1920x1080 copy and try again.")
    return {"format": fmt, "width": w, "height": h, "size": len(data)}


def centre_crop_box(w, h, target_w=TARGET_W, target_h=TARGET_H):
    """Largest centred box of w x h with the target aspect ratio."""
    target_ratio = target_w / target_h
    if w / h > target_ratio:      # too wide: crop left/right
        cw = int(h * target_ratio)
        x0 = (w - cw) // 2
        return (x0, 0, x0 + cw, h)
    ch = int(w / target_ratio)    # too tall: crop top/bottom
    y0 = (h - ch) // 2
    return (0, y0, w, y0 + ch)


# --------------------------------------------------------------- Pillow path
def _process_pillow(data, target_w, target_h, progress):
    from PIL import Image, ImageOps
    if progress:
        progress(35, "Opening image (Pillow)…")
    img = Image.open(io.BytesIO(data))
    img.verify()                                  # corrupt files fail here
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)            # honour camera rotation
    src_w, src_h = img.size
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (30, 13, 64))   # Kirra purple behind alpha
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    if progress:
        progress(55, "Centre-cropping + resizing to "
                 f"{target_w}x{target_h}…")
    img = img.crop(centre_crop_box(src_w, src_h, target_w, target_h))
    img = img.resize((target_w, target_h), Image.LANCZOS)
    jpg, png = io.BytesIO(), io.BytesIO()
    img.save(jpg, "JPEG", quality=88, optimize=True)
    img.save(png, "PNG", optimize=True)
    if progress:
        progress(90, "Saving JPG + PNG…")
    return jpg.getvalue(), png.getvalue(), src_w, src_h


# --------------------------------------------------------------- pure PNG
def _png_decode_rgb(data):
    """Pure-Python PNG decode -> (width, height, rows of RGB bytes).
    Non-interlaced 8/16-bit grey/RGB/palette/grey+alpha/RGBA."""
    if sniff_format(data) != "png":
        raise ValueError("Pure-Python fallback only reads PNG.")
    pos, idat, plte = 8, b"", b""
    w = h = bit_depth = color_type = interlace = None
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR":
            w, h, bit_depth, color_type, _c, _f, interlace = struct.unpack(
                ">IIBBBBB", chunk[:13])
        elif ctype == b"PLTE":
            plte = chunk
        elif ctype == b"IDAT":
            idat += chunk
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if not w or interlace:
        raise ValueError("Interlaced PNG needs Pillow. " + INSTALL_HINT)
    if bit_depth not in (8, 16):
        raise ValueError(f"{bit_depth}-bit PNG needs Pillow. " + INSTALL_HINT)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if not channels:
        raise ValueError("Unsupported PNG colour type — needs Pillow. " + INSTALL_HINT)
    step = channels * (bit_depth // 8)
    stride = w * step
    raw = zlib.decompress(idat)
    rows, prev, p = [], bytearray(stride), 0
    for _y in range(h):
        ftype = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        if ftype == 1:
            for i in range(step, stride):
                line[i] = (line[i] + line[i - step]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = line[i - step] if i >= step else 0
                line[i] = (line[i] + (left + prev[i]) // 2) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = line[i - step] if i >= step else 0
                b = prev[i]
                c = prev[i - step] if i >= step else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif ftype != 0:
            raise ValueError("Corrupt PNG (bad row filter).")
        prev = line
        # normalise to RGB bytes (16-bit: high byte; alpha over Kirra purple)
        rgb = bytearray(w * 3)
        hi = 1 if bit_depth == 16 else 0
        for x in range(w):
            o = x * step
            if color_type == 0:
                v = line[o + hi]; r = g = b = v
            elif color_type == 3:
                idx = line[o] * 3
                r, g, b = (plte[idx:idx + 3] + b"\0\0\0")[:3]
            elif color_type == 2:
                r, g, b = line[o + hi], line[o + step // 3 + hi], line[o + 2 * (step // 3) + hi]
            elif color_type == 4:
                v, a = line[o + hi], line[o + step // 2 + hi]
                r = (v * a + 30 * (255 - a)) // 255
                g = (v * a + 13 * (255 - a)) // 255
                b = (v * a + 64 * (255 - a)) // 255
            else:  # 6 RGBA
                cstep = step // 4
                a = line[o + 3 * cstep + hi]
                r = (line[o + hi] * a + 30 * (255 - a)) // 255
                g = (line[o + cstep + hi] * a + 13 * (255 - a)) // 255
                b = (line[o + 2 * cstep + hi] * a + 64 * (255 - a)) // 255
            rgb[x * 3:x * 3 + 3] = bytes((r, g, b))
        rows.append(bytes(rgb))
    return w, h, rows


def _png_encode_rgb(w, h, rows):
    def chunk(ctype, payload):
        return (struct.pack(">I", len(payload)) + ctype + payload
                + struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def _resize_rgb_rows(w, h, rows, target_w, target_h):
    """Centre-crop + bilinear resize of RGB rows (pure Python)."""
    x0, y0, x1, y1 = centre_crop_box(w, h, target_w, target_h)
    cw, ch = x1 - x0, y1 - y0
    # pre-shrink huge sources by nearest-neighbour so bilinear stays fast
    while cw > target_w * 2 or ch > target_h * 2:
        nw, nh = max(target_w, cw // 2), max(target_h, ch // 2)
        rows = [b"".join(rows[y0 + (yy * ch) // nh][x0 * 3 + ((xx * cw) // nw) * 3:
                                                      x0 * 3 + ((xx * cw) // nw) * 3 + 3]
                         for xx in range(nw)) for yy in range(nh)]
        w, h, x0, y0, cw, ch = nw, nh, 0, 0, nw, nh
    out = []
    xmap = []
    for tx in range(target_w):
        sx = x0 + (tx + 0.5) * cw / target_w - 0.5
        ix = max(0, min(cw - 1, int(sx)))
        fx = max(0.0, min(1.0, sx - ix))
        xmap.append((ix, min(ix + 1, cw - 1), fx))
    for ty in range(target_h):
        sy = y0 + (ty + 0.5) * ch / target_h - 0.5
        iy = max(0, min(ch - 1, int(sy)))
        fy = max(0.0, min(1.0, sy - iy))
        top, bot = rows[iy], rows[min(iy + 1, ch - 1)]
        row = bytearray(target_w * 3)
        for tx, (ix, ix2, fx) in enumerate(xmap):
            o, o2, d = ix * 3, ix2 * 3, tx * 3
            for c in range(3):
                v = (top[o + c] * (1 - fx) + top[o2 + c] * fx) * (1 - fy) \
                    + (bot[o + c] * (1 - fx) + bot[o2 + c] * fx) * fy
                row[d + c] = int(v + 0.5)
        out.append(bytes(row))
    return out


def _process_pure(data, fmt, target_w, target_h, progress):
    if fmt != "png":
        raise ValueError(f"{fmt.upper()} input needs Pillow on this host "
                         "(built-in fallback reads PNG only). " + INSTALL_HINT
                         + " Or convert the image to PNG and drop it again.")
    if progress:
        progress(35, "Opening PNG (built-in pure-Python path)…")
    w, h, rows = _png_decode_rgb(data)
    if progress:
        progress(55, f"Centre-cropping + resizing to {target_w}x{target_h}…")
    rows = _resize_rgb_rows(w, h, rows, target_w, target_h)
    if progress:
        progress(90, "Saving PNG…")
    return None, _png_encode_rgb(target_w, target_h, rows), w, h


def process_image(data, name="", target=(TARGET_W, TARGET_H),
                  progress=None, force_pure=False):
    """Validate + centre-crop/resize -> {jpg, png, meta...}. jpg may be
    None on the pure-Python path (plain warning says why)."""
    info = validate_image(data, name)
    target_w, target_h = target
    warnings = []
    if info["width"] and (info["width"] < target_w or info["height"] < target_h):
        warnings.append(f"Source is {info['width']}x{info['height']}, smaller than "
                        f"{target_w}x{target_h} — upscaled; a larger original "
                        "will look sharper.")
    status = pillow_status()
    if status["available"] and not force_pure:
        try:
            jpg, png, sw, sh = _process_pillow(data, target_w, target_h, progress)
            engine = "pillow"
        except Exception as e:
            raise ValueError(f"Could not read that {info['format'].upper()} image "
                             f"({e}). It may be corrupt — export it again and retry.")
    else:
        jpg, png, sw, sh = _process_pure(data, info["format"],
                                         target_w, target_h, progress)
        engine = "pure-png"
        warnings.append("Pillow not installed: saved 1920x1080 PNG only — "
                        "wallpaper.jpg / OEM backgroundDefault.jpg need Pillow. "
                        + INSTALL_HINT)
    if progress:
        progress(100, "Image ready")
    return {"jpg": jpg, "png": png, "engine": engine,
            "width": target_w, "height": target_h,
            "source": {"name": pathlib.Path(name or "").name,
                       "format": info["format"], "width": sw, "height": sh,
                       "size": info["size"]},
            "warnings": warnings}


# --------------------------------------------------------------- slot store
def assets_dir(data_dir):
    return pathlib.Path(data_dir) / "preinstall-assets"


def _manifest_path(data_dir):
    return assets_dir(data_dir) / "manifest.json"


def _load_manifest(data_dir):
    try:
        return json.loads(_manifest_path(data_dir).read_text())
    except Exception:
        return {"slots": {}, "same_image": False}


def _save_manifest(data_dir, manifest):
    d = assets_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    _manifest_path(data_dir).write_text(json.dumps(manifest, indent=2))


def _write_slot_files(data_dir, slot, processed):
    d = assets_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    written = {}
    for ext in ("jpg", "png"):
        p = d / f"{slot}.{ext}"
        blob = processed.get(ext)
        if blob:
            p.write_bytes(blob)
            written[ext] = {"size": len(blob),
                            "sha256": hashlib.sha256(blob).hexdigest()}
        elif p.exists():
            p.unlink()          # stale JPG must not outlive a PNG-only save
    return written


def save_slot(data_dir, slot, processed, origin="this-computer", same=False):
    """Store processed image into a slot (and mirror if same-image on)."""
    if slot not in SLOTS:
        raise ValueError("Image slot must be wallpaper or lockscreen.")
    manifest = _load_manifest(data_dir)
    targets = list(SLOTS) if same else [slot]
    for t in targets:
        written = _write_slot_files(data_dir, t, processed)
        manifest["slots"][t] = {
            "set": True, "origin": origin,
            "source": processed["source"], "engine": processed["engine"],
            "width": processed["width"], "height": processed["height"],
            "files": written, "warnings": processed["warnings"],
            "updated": int(time.time()),
            "bundle_path": f"KirraPreInstall/assets/{t}.jpg",
            "windows_path": WINDOWS_TARGETS[t]}
    manifest["same_image"] = bool(same)
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def set_same_image(data_dir, same):
    """Toggle same-image: turning on mirrors wallpaper -> lockscreen
    (or lockscreen -> wallpaper if only that slot is set)."""
    manifest = _load_manifest(data_dir)
    if same:
        src = next((s for s in SLOTS if manifest["slots"].get(s, {}).get("set")),
                   None)
        if src:
            d = assets_dir(data_dir)
            processed = {}
            for ext in ("jpg", "png"):
                p = d / f"{src}.{ext}"
                processed[ext] = p.read_bytes() if p.exists() else None
            meta = dict(manifest["slots"][src])
            for t in SLOTS:
                if t == src:
                    continue
                written = _write_slot_files(data_dir, t, processed)
                manifest["slots"][t] = {**meta, "files": written,
                                        "updated": int(time.time()),
                                        "bundle_path": f"KirraPreInstall/assets/{t}.jpg",
                                        "windows_path": WINDOWS_TARGETS[t]}
    manifest["same_image"] = bool(same)
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def clear_slot(data_dir, slot):
    if slot not in SLOTS:
        raise ValueError("Image slot must be wallpaper or lockscreen.")
    manifest = _load_manifest(data_dir)
    targets = list(SLOTS) if manifest.get("same_image") else [slot]
    d = assets_dir(data_dir)
    for t in targets:
        for ext in ("jpg", "png"):
            p = d / f"{t}.{ext}"
            if p.exists():
                p.unlink()
        manifest["slots"].pop(t, None)
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def slot_status(data_dir):
    manifest = _load_manifest(data_dir)
    d = assets_dir(data_dir)
    slots = {}
    for slot in SLOTS:
        meta = dict(manifest["slots"].get(slot) or {})
        files = {}
        for ext in ("jpg", "png"):
            p = d / f"{slot}.{ext}"
            if p.exists():
                files[ext] = {"size": p.stat().st_size,
                              "preview": f"/api/preinstall/image?slot={slot}&fmt={ext}"}
        slots[slot] = {"slot": slot, "label": SLOT_LABELS[slot],
                       "set": bool(files), "files": files,
                       "source": meta.get("source") or {},
                       "origin": meta.get("origin", ""),
                       "engine": meta.get("engine", ""),
                       "width": meta.get("width", TARGET_W),
                       "height": meta.get("height", TARGET_H),
                       "warnings": meta.get("warnings") or [],
                       "updated": meta.get("updated", 0),
                       "bundle_path": f"KirraPreInstall/assets/{slot}.jpg",
                       "windows_path": WINDOWS_TARGETS[slot]}
    return {"ok": True, "slots": slots, **extra_status(data_dir),
            "same_image": bool(manifest.get("same_image")),
            "target": {"width": TARGET_W, "height": TARGET_H},
            "pillow": pillow_status(),
            "accept": list(ACCEPT_EXTS),
            "max_mb": MAX_INPUT_BYTES // 1048576,
            "windows_targets": WINDOWS_TARGETS,
            "guide": ["Wallpaper and lock/logon are separate slots — or tick "
                      "'Use same image' to mirror one onto both.",
                      "Every image is centre-cropped + resized to 1920x1080 "
                      "JPG (also PNG) and stored in KirraPreInstall/assets/.",
                      "Custom ISO / bundle also places OEM backgrounds: "
                      + WINDOWS_TARGETS["wallpaper"] + " and "
                      + WINDOWS_TARGETS["oem_background"] +
                      "; first-boot sets the desktop wallpaper + lock-screen "
                      "registry policy."]}


def slot_file(data_dir, slot, fmt):
    if slot == "oemlogo" and fmt in ("bmp","png"):
        p = assets_dir(data_dir) / f"oem-logo.{fmt}"
        return p if p.exists() else None
    if slot == "usericon" and fmt == "png":
        p = assets_dir(data_dir) / "usericon.png"
        return p if p.exists() else None
    if slot not in SLOTS or fmt not in ("jpg", "png"):
        return None
    p = assets_dir(data_dir) / f"{slot}.{fmt}"
    return p if p.exists() else None


def bundle_files(data_dir):
    """Binary bundle/ISO files for the stored slots (rel -> bytes).

    KirraPreInstall/assets/* for the boot bundle, $OEM$ paths so Windows
    Setup itself lands the OEM backgrounds, $1/KirraDeploy/assets so
    first-boot.ps1 finds them at C:\\KirraDeploy\\assets, and legacy
    KirraBranding aliases older scripts look for."""
    d = assets_dir(data_dir)
    out = {}
    blobs = {}
    for slot in SLOTS:
        for ext in ("jpg", "png"):
            p = d / f"{slot}.{ext}"
            if p.exists():
                blobs[(slot, ext)] = p.read_bytes()
                out[f"KirraPreInstall/assets/{slot}.{ext}"] = blobs[(slot, ext)]
                out[f"sources/$OEM$/$1/KirraDeploy/assets/{slot}.{ext}"] = blobs[(slot, ext)]
    if ("wallpaper", "jpg") in blobs:
        out["sources/$OEM$/$$/Web/Wallpaper/Kirra/wallpaper.jpg"] = blobs[("wallpaper", "jpg")]
        out["KirraBranding/wallpaper.jpg"] = blobs[("wallpaper", "jpg")]
    if ("wallpaper", "png") in blobs:
        out["sources/$OEM$/$$/Web/Wallpaper/Kirra/wallpaper.png"] = blobs[("wallpaper", "png")]
    if ("lockscreen", "jpg") in blobs:
        out["sources/$OEM$/$$/Web/Wallpaper/Kirra/lockscreen.jpg"] = blobs[("lockscreen", "jpg")]
        out["sources/$OEM$/$$/System32/oobe/info/backgrounds/backgroundDefault.jpg"] = \
            blobs[("lockscreen", "jpg")]
        out["KirraBranding/lock.jpg"] = blobs[("lockscreen", "jpg")]
    if ("lockscreen", "png") in blobs:
        out["sources/$OEM$/$$/Web/Wallpaper/Kirra/lockscreen.png"] = blobs[("lockscreen", "png")]
    out.update(extra_bundle_files(data_dir))
    return out


# --------------------------------------------------------------- first boot
def first_boot_image_lines():
    """PowerShell: find KirraPreInstall/assets images, install OEM
    backgrounds, set desktop wallpaper + lock-screen registry policy.
    Logs and continues; missing images leave Windows defaults."""
    return [
        "# --- Wallpaper / lock / logon images (KirraPreInstall/assets) ---",
        "$kirraAssets = $null",
        "foreach ($cand in @('C:\\KirraDeploy\\assets', 'C:\\KirraPreInstall\\assets')) { "
        "if (Test-Path (Join-Path $cand 'wallpaper.jpg')) { $kirraAssets = $cand; break } }",
        "if (-not $kirraAssets) { foreach ($drv in Get-PSDrive -PSProvider FileSystem) { "
        "$cand = Join-Path $drv.Root 'KirraPreInstall\\assets'; "
        "if (Test-Path (Join-Path $cand 'wallpaper.jpg')) { $kirraAssets = $cand; break } } }",
        "if ($kirraAssets) { Write-Host \"Wallpaper/lock images found: $kirraAssets\" } "
        "else { Write-Host 'No KirraPreInstall/assets images found - wallpaper/lock unchanged' }",
        "New-Item -ItemType Directory -Force -Path 'C:\\Windows\\Web\\Wallpaper\\Kirra' | Out-Null",
        "New-Item -ItemType Directory -Force -Path 'C:\\Windows\\System32\\oobe\\info\\backgrounds' | Out-Null",
        "$wpSrc = if ($kirraAssets) { Join-Path $kirraAssets 'wallpaper.jpg' } else { $null }",
        "if ($wpSrc -and (Test-Path $wpSrc)) { "
        "Copy-Item $wpSrc 'C:\\Windows\\Web\\Wallpaper\\Kirra\\wallpaper.jpg' -Force; "
        "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name Wallpaper "
        "-Value 'C:\\Windows\\Web\\Wallpaper\\Kirra\\wallpaper.jpg'; "
        "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name WallpaperStyle -Value 10; "
        "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name TileWallpaper -Value 0; "
        "New-Item -Force 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Policies\\System' | Out-Null; "
        "Set-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Policies\\System' "
        "-Name Wallpaper -Value 'C:\\Windows\\Web\\Wallpaper\\Kirra\\wallpaper.jpg'; "
        "Set-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Policies\\System' "
        "-Name WallpaperStyle -Value 10; "
        "rundll32.exe user32.dll,UpdatePerUserSystemParameters; "
        "Write-Host 'Desktop wallpaper set: C:\\Windows\\Web\\Wallpaper\\Kirra\\wallpaper.jpg' }",
        "$lockSrc = if ($kirraAssets) { Join-Path $kirraAssets 'lockscreen.jpg' } else { $null }",
        "if ($lockSrc -and (Test-Path $lockSrc)) { "
        "Copy-Item $lockSrc 'C:\\Windows\\Web\\Wallpaper\\Kirra\\lockscreen.jpg' -Force; "
        "Copy-Item $lockSrc 'C:\\Windows\\System32\\oobe\\info\\backgrounds\\backgroundDefault.jpg' -Force; "
        "New-Item -Force 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\Personalization' | Out-Null; "
        "Set-ItemProperty 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\Personalization' "
        "-Name LockScreenImage -Value 'C:\\Windows\\Web\\Wallpaper\\Kirra\\lockscreen.jpg'; "
        "New-Item -Force 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\PersonalizationCSP' | Out-Null; "
        "Set-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\PersonalizationCSP' "
        "-Name LockScreenImagePath -Value 'C:\\Windows\\Web\\Wallpaper\\Kirra\\lockscreen.jpg'; "
        "Set-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\PersonalizationCSP' "
        "-Name LockScreenImageUrl -Value 'C:\\Windows\\Web\\Wallpaper\\Kirra\\lockscreen.jpg'; "
        "Set-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\PersonalizationCSP' "
        "-Name LockScreenImageStatus -Value 1; "
        "Write-Host 'Lock/logon image set (registry policy LockScreenImage + OEM backgroundDefault.jpg)' }",
    ]


# --------------------------------------------------------------- user icon
ICON_SIZES = (32, 40, 48, 64, 96, 128, 192, 256, 448)
MAX_SCR_BYTES = 50 * 1024 * 1024
SCREENSAVER_MODES = ("custom-scr", "lock-slideshow", "off")


def process_user_icon(data, name="", progress=None, force_pure=False):
    """Square centre-crop account picture -> {size: png bytes}.
    Guide limits: JPG/PNG/WebP/BMP/GIF, 25 MB, min 320x180 source
    (square crop uses the shorter side); output PNG sizes Windows uses
    for account pictures (32..448)."""
    info = validate_image(data, name)
    warnings = []
    status = pillow_status()
    out = {}
    if status["available"] and not force_pure:
        try:
            from PIL import Image, ImageOps
            img = Image.open(io.BytesIO(data)); img.verify()
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
            sw, sh = img.size
            if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, (30, 13, 64))
                bg.paste(img, mask=img.split()[-1]); img = bg
            else:
                img = img.convert("RGB")
            side = min(sw, sh)
            x0, y0 = (sw - side) // 2, (sh - side) // 2
            img = img.crop((x0, y0, x0 + side, y0 + side))
            for size in ICON_SIZES:
                buf = io.BytesIO()
                img.resize((size, size), Image.LANCZOS).save(buf, "PNG", optimize=True)
                out[size] = buf.getvalue()
            engine = "pillow"
        except Exception as e:
            raise ValueError(f"Could not read that {info['format'].upper()} image ({e}).")
    else:
        if info["format"] != "png":
            raise ValueError(f"{info['format'].upper()} input needs Pillow on this host "
                             "(built-in fallback reads PNG only). " + INSTALL_HINT)
        w, h, rows = _png_decode_rgb(data)
        sw, sh = w, h
        side = min(w, h)
        x0, y0 = (w - side) // 2, (h - side) // 2
        cropped = [row[x0 * 3:(x0 + side) * 3] for row in rows[y0:y0 + side]]
        for size in ICON_SIZES:
            resized = _resize_rgb_rows(side, side, cropped, size, size)
            out[size] = _png_encode_rgb(size, size, resized)
        engine = "pure-png"
        warnings.append("Pillow not installed: PNG account-picture sizes made "
                        "with the built-in pure-Python path.")
    if progress:
        progress(100, "User icon ready")
    return {"sizes": out, "engine": engine,
            "source": {"name": pathlib.Path(name or "").name,
                       "format": info["format"], "width": sw, "height": sh,
                       "size": info["size"]},
            "warnings": warnings}


def save_user_icon(data_dir, processed, origin="this computer"):
    d = assets_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    for size, blob in processed["sizes"].items():
        (d / f"usericon-{size}.png").write_bytes(blob)
        files[str(size)] = {"size": len(blob),
                            "sha256": hashlib.sha256(blob).hexdigest()}
    (d / "usericon.png").write_bytes(processed["sizes"][448])
    manifest = _load_manifest(data_dir)
    manifest["usericon"] = {"set": True, "origin": origin,
                            "source": processed["source"],
                            "engine": processed["engine"], "files": files,
                            "warnings": processed["warnings"],
                            "updated": int(time.time())}
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def validate_screensaver(data, name=""):
    """Custom .scr is a Windows program: MZ header + size cap.
    Guide limit: only use a .scr from a trusted source, scan it first."""
    if not data:
        raise ValueError("No .scr file received — pick or drop one first.")
    if len(data) > MAX_SCR_BYTES:
        raise ValueError("Screensaver .scr is over 50 MB — that is unusually "
                         "large; check it is really a screensaver.")
    if data[:2] != b"MZ":
        raise ValueError("That file is not a Windows .scr screensaver "
                         "(no MZ program header). Pick a real .scr, or use "
                         "the lock-image slideshow screensaver instead.")
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def save_screensaver(data_dir, data, name, origin="this computer",
                     timeout_min=10):
    info = validate_screensaver(data, name)
    d = assets_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / "screensaver.scr").write_bytes(data)
    manifest = _load_manifest(data_dir)
    manifest["screensaver"] = {
        "set": True, "mode": "custom-scr",
        "timeout_min": max(1, min(120, int(timeout_min or 10))),
        "source_name": pathlib.Path(name or "screensaver.scr").name,
        "origin": origin, "size": info["size"], "sha256": info["sha256"],
        "updated": int(time.time())}
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def set_screensaver_settings(data_dir, mode, timeout_min=10):
    if mode not in SCREENSAVER_MODES:
        raise ValueError("Screensaver mode must be custom-scr, "
                         "lock-slideshow or off.")
    manifest = _load_manifest(data_dir)
    cur = manifest.get("screensaver") or {}
    if mode == "custom-scr" and not (assets_dir(data_dir) / "screensaver.scr").exists():
        raise ValueError("Drop a custom .scr screensaver first, or choose "
                         "the lock-image slideshow.")
    cur.update({"mode": mode,
                "timeout_min": max(1, min(120, int(timeout_min or 10))),
                "set": mode != "off", "updated": int(time.time())})
    manifest["screensaver"] = cur
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def clear_extra(data_dir, what):
    d = assets_dir(data_dir)
    manifest = _load_manifest(data_dir)
    if what == "usericon":
        for p in list(d.glob("usericon*.png")):
            p.unlink()
        manifest.pop("usericon", None)
    elif what == "oemlogo":
        for ext in ("bmp","png"):
            q=d/f"oem-logo.{ext}"
            if q.exists(): q.unlink()
        manifest.pop("oemlogo",None)
    elif what == "screensaver":
        p = d / "screensaver.scr"
        if p.exists():
            p.unlink()
        manifest["screensaver"] = {"set": False, "mode": "off",
                                   "timeout_min": 10}
    else:
        raise ValueError("Clear what: usericon, oemlogo or screensaver.")
    _save_manifest(data_dir, manifest)
    return slot_status(data_dir)


def extra_status(data_dir):
    manifest = _load_manifest(data_dir)
    d = assets_dir(data_dir)
    icon = dict(manifest.get("usericon") or {})
    icon_set = (d / "usericon.png").exists()
    scr = dict(manifest.get("screensaver") or {})
    logo=dict(manifest.get("oemlogo") or {})
    return {
        "oemlogo":{"set":(d/"oem-logo.bmp").exists(),"source":logo.get("source") or {},"origin":logo.get("origin",""),"preview":"/api/preinstall/image?slot=oemlogo&fmt=png","updated":logo.get("updated",0),"warnings":logo.get("warnings") or [],"bundle_path":"KirraPreInstall/assets/oem-logo.bmp","windows_path":r"C:\Windows\System32\oem-logo.bmp","defaults":BRANDING_DEFAULTS},
        "usericon": {"set": icon_set, "source": icon.get("source") or {},
                     "origin": icon.get("origin", ""),
                     "sizes": list(ICON_SIZES),
                     "preview": "/api/preinstall/image?slot=usericon&fmt=png",
                     "updated": icon.get("updated", 0),
                     "warnings": icon.get("warnings") or [],
                     "bundle_path": "KirraPreInstall/assets/usericon.png",
                     "windows_path": r"C:\ProgramData\Microsoft\User Account Pictures\user.png"},
        "screensaver": {"set": bool(scr.get("set")),
                        "mode": scr.get("mode", "off"),
                        "timeout_min": scr.get("timeout_min", 10),
                        "source_name": scr.get("source_name", ""),
                        "origin": scr.get("origin", ""),
                        "size": scr.get("size", 0),
                        "has_scr": (d / "screensaver.scr").exists(),
                        "bundle_path": "KirraPreInstall/assets/screensaver.scr",
                        "windows_path": r"C:\Windows\System32\KirraScreensaver.scr"},
    }


def extra_bundle_files(data_dir):
    d = assets_dir(data_dir)
    out = {}
    for p in sorted(d.glob("usericon*.png")):
        blob = p.read_bytes()
        out[f"KirraPreInstall/assets/{p.name}"] = blob
        out[f"sources/$OEM$/$1/KirraDeploy/assets/{p.name}"] = blob
    if (d / "usericon.png").exists():
        blob = (d / "usericon.png").read_bytes()
        out["sources/$OEM$/$1/ProgramData/Microsoft/User Account Pictures/user.png"] = blob
        out["sources/$OEM$/$1/ProgramData/Microsoft/User Account Pictures/guest.png"] = blob
    if (d / "oem-logo.bmp").exists():
        blob=(d/"oem-logo.bmp").read_bytes()
        out["KirraPreInstall/assets/oem-logo.bmp"]=blob
        out["sources/$OEM$/$1/KirraDeploy/assets/oem-logo.bmp"]=blob
        out["sources/$OEM$/$$/System32/oem-logo.bmp"]=blob
        out["KirraBranding/oem-logo.bmp"]=blob
    if (d / "oem-logo.png").exists():
        out["KirraPreInstall/assets/oem-logo.png"]=(d/"oem-logo.png").read_bytes()
    if (d / "screensaver.scr").exists():
        blob = (d / "screensaver.scr").read_bytes()
        out["KirraPreInstall/assets/screensaver.scr"] = blob
        out["sources/$OEM$/$1/KirraDeploy/assets/screensaver.scr"] = blob
        out["sources/$OEM$/$$/System32/KirraScreensaver.scr"] = blob
    return out


def first_boot_extra_lines(screensaver=None):
    """PowerShell: custom .scr / lock-image slideshow screensaver +
    timeout registry, and login user icon account pictures."""
    scr = screensaver or {}
    mode = scr.get("mode", "off")
    timeout = max(1, min(120, int(scr.get("timeout_min") or 10))) * 60
    lines = [
        "# --- Screensaver + login user icon ---",
        "$kirraAssets2 = $null",
        "foreach ($cand in @('C:\\KirraDeploy\\assets', 'C:\\KirraPreInstall\\assets')) { "
        "if (Test-Path $cand) { $kirraAssets2 = $cand; break } }",
        "if (-not $kirraAssets2) { foreach ($drv in Get-PSDrive -PSProvider FileSystem) { "
        "$cand = Join-Path $drv.Root 'KirraPreInstall\\assets'; "
        "if (Test-Path $cand) { $kirraAssets2 = $cand; break } } }",
    ]
    if mode == "custom-scr":
        lines += [
            "if ($kirraAssets2 -and (Test-Path (Join-Path $kirraAssets2 'screensaver.scr'))) { "
            "Copy-Item (Join-Path $kirraAssets2 'screensaver.scr') "
            "'C:\\Windows\\System32\\KirraScreensaver.scr' -Force; "
            "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name SCRNSAVE.EXE "
            "-Value 'C:\\Windows\\System32\\KirraScreensaver.scr'; "
            "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name ScreenSaveActive -Value 1; "
            f"Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name ScreenSaveTimeOut -Value {timeout}; "
            "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name ScreenSaverIsSecure -Value 1; "
            f"Write-Host 'Custom screensaver set: KirraScreensaver.scr, timeout {timeout // 60} min, secure on resume' "
            "} else { Write-Host 'No screensaver.scr found - screensaver unchanged' }",
        ]
    elif mode == "lock-slideshow":
        lines += [
            "$photoScr = 'C:\\Windows\\System32\\PhotoScreensaver.scr'",
            "if (-not (Test-Path $photoScr)) { $photoScr = 'C:\\Windows\\System32\\scrnsave.scr' }",
            "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name SCRNSAVE.EXE -Value $photoScr",
            "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name ScreenSaveActive -Value 1",
            f"Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name ScreenSaveTimeOut -Value {timeout}",
            "Set-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name ScreenSaverIsSecure -Value 1",
            "New-Item -Force 'HKCU:\\Software\\Microsoft\\Windows Photo Viewer\\Slideshow\\Screensaver' | Out-Null",
            "Set-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows Photo Viewer\\Slideshow\\Screensaver' "
            "-Name EncryptedPIDL -Value '' -ErrorAction SilentlyContinue",
            f"Write-Host 'Lock-image slideshow screensaver set (images: C:\\Windows\\Web\\Wallpaper\\Kirra), timeout {timeout // 60} min. "
            "Note: newer Windows builds may ignore PhotoScreensaver - lock image still shows on lock screen.'",
        ]
    else:
        lines.append("Write-Host 'Screensaver: off / not set in Pre-Install'")
    lines += [
        "if ($kirraAssets2 -and (Test-Path (Join-Path $kirraAssets2 'usericon.png'))) { "
        "New-Item -ItemType Directory -Force -Path 'C:\\ProgramData\\Microsoft\\User Account Pictures' | Out-Null; "
        "Copy-Item (Join-Path $kirraAssets2 'usericon.png') "
        "'C:\\ProgramData\\Microsoft\\User Account Pictures\\user.png' -Force; "
        "Copy-Item (Join-Path $kirraAssets2 'usericon.png') "
        "'C:\\ProgramData\\Microsoft\\User Account Pictures\\guest.png' -Force; "
        "$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value; "
        "$acctDir = Join-Path $env:APPDATA 'Microsoft\\Windows\\AccountPictures'; "
        "New-Item -ItemType Directory -Force -Path $acctDir | Out-Null; "
        "$reg = \"HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\AccountPicture\\Users\\$sid\"; "
        "New-Item -Force $reg | Out-Null; "
        "foreach ($size in 32,40,48,64,96,128,192,256,448) { "
        "$srcIcon = Join-Path $kirraAssets2 \"usericon-$size.png\"; "
        "if (Test-Path $srcIcon) { $dstIcon = Join-Path $acctDir \"Image$size.png\"; "
        "Copy-Item $srcIcon $dstIcon -Force; "
        "Set-ItemProperty $reg -Name \"Image$size\" -Value $dstIcon } }; "
        "Write-Host 'Login user icon set (account pictures 32-448 PNG + default user/guest picture)' "
        "} else { Write-Host 'No usericon.png found - account picture unchanged' }",
    ]
    return lines


def _bmp_encode_rgb(w,h,rows):
    stride=((w*3+3)//4)*4; pad=b"\0"*(stride-w*3)
    body=b"".join(b"".join(bytes((row[x*3+2],row[x*3+1],row[x*3])) for x in range(w))+pad for row in reversed(rows))
    return b"BM"+struct.pack("<IHHI",54+len(body),0,0,54)+struct.pack("<IiiHHIIiiII",40,w,h,1,24,0,len(body),2835,2835,0,0)+body

def process_oem_logo(data,name="",progress=None,force_pure=False):
    """Any image -> square 256x256 OEM logo BMP (+PNG preview), auto."""
    icon=process_user_icon(data,name,progress,force_pure)
    png=icon["sizes"][256]; w,h,rows=_png_decode_rgb(png)
    return {"bmp":_bmp_encode_rgb(w,h,rows),"png":png,"engine":icon["engine"],"source":icon["source"],"warnings":icon["warnings"],"width":256,"height":256}

def save_oem_logo(data_dir,processed,origin="this computer"):
    d=assets_dir(data_dir); d.mkdir(parents=True,exist_ok=True)
    (d/"oem-logo.bmp").write_bytes(processed["bmp"]); (d/"oem-logo.png").write_bytes(processed["png"])
    m=_load_manifest(data_dir); m["oemlogo"]={"set":True,"origin":origin,"source":processed["source"],"engine":processed["engine"],"warnings":processed["warnings"],"updated":int(time.time())}
    _save_manifest(data_dir,m); return slot_status(data_dir)
