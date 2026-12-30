#!/usr/bin/env python3
"""KirraRescue Browse sources — device / this computer / network / cloud.

Network shares and Kirra cloud share both run on rclone (credited
upstream), reusing the KirraBackup & Sync Connected Remotes pattern:
remotes live in one rclone.conf in the app data folder (0600), secrets
are never returned to the browser, transfers show progress.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import configparser, hashlib, io, json, os, pathlib, re, shutil, subprocess

NETWORK_TYPES = {
    "smb": {"label": "SMB / Windows share", "keys": ["host", "user", "pass", "domain", "port"]},
    "nfs": {"label": "NFS share", "keys": ["host", "port"]},
    "sftp": {"label": "SFTP / SSH", "keys": ["host", "user", "pass", "port", "key_file"]},
    "ftp": {"label": "FTP / FTPS", "keys": ["host", "user", "pass", "port", "explicit_tls"]},
    "webdav": {"label": "WebDAV", "keys": ["url", "vendor", "user", "pass"]},
}
CLOUD_TYPES = {
    "s3": {"label": "S3 / compatible", "keys": ["provider", "access_key_id", "secret_access_key", "endpoint", "region"]},
    "drive": {"label": "Google Drive", "keys": ["token", "client_id", "client_secret"]},
    "onedrive": {"label": "OneDrive", "keys": ["token", "client_id", "client_secret", "drive_type"]},
    "dropbox": {"label": "Dropbox", "keys": ["token", "client_id", "client_secret"]},
    "box": {"label": "Box", "keys": ["token", "client_id", "client_secret"]},
}
ALL_TYPES = {**NETWORK_TYPES, **CLOUD_TYPES}
SECRET_KEYS = {"pass", "password", "token", "secret_access_key", "client_secret", "access_key_id"}
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,40}$")

def category(rtype):
    return "cloud" if rtype in CLOUD_TYPES else "network"

def config_path(data_dir):
    env = os.environ.get("RCLONE_CONFIG")
    if env:
        return pathlib.Path(env)
    return pathlib.Path(data_dir) / "rclone.conf"

def rclone_exe():
    return shutil.which("rclone") or shutil.which("rclone.exe")

def status(data_dir):
    exe = rclone_exe()
    return {"rclone": bool(exe), "rclone_path": exe or "",
            "message": ("rclone found — network shares and Kirra cloud share ready."
                        if exe else
                        "rclone is not installed on this host yet — install rclone "
                        "(apt install rclone / winget install Rclone.Rclone), then reopen "
                        "Browse. Remotes you add are saved and ready when it is installed."),
            "config": str(config_path(data_dir)),
            "network_types": [{"id": k, "label": v["label"]} for k, v in NETWORK_TYPES.items()],
            "cloud_types": [{"id": k, "label": v["label"]} for k, v in CLOUD_TYPES.items()]}

def _read_cfg(data_dir):
    cfg = configparser.ConfigParser(interpolation=None)
    p = config_path(data_dir)
    if p.exists():
        try: cfg.read(p)
        except Exception: pass
    return cfg

def list_remotes(data_dir):
    """Remotes with secrets redacted — name, type, category, host only."""
    cfg = _read_cfg(data_dir)
    out = []
    for name in cfg.sections():
        sec = cfg[name]
        rtype = sec.get("type", "")
        out.append({"name": name, "type": rtype, "category": category(rtype),
                    "label": ALL_TYPES.get(rtype, {}).get("label", rtype or "rclone remote"),
                    "host": sec.get("host", "") or sec.get("url", "") or sec.get("endpoint", ""),
                    "user": sec.get("user", ""),
                    "has_secret": any(sec.get(k) for k in SECRET_KEYS)})
    return sorted(out, key=lambda r: (r["category"], r["name"].lower()))

def validate_remote_name(name):
    if not NAME_RE.match(name or ""):
        return "Remote name: letters, numbers, - and _ only (max 41 chars)."
    return ""

def validate_remote_path(path):
    path = (path or "").strip().strip("/")
    if ".." in pathlib.PurePosixPath(path).parts:
        return "Path must not contain .."
    if any(c in path for c in ";\n\r`$|&<>"):
        return "Path contains characters that are not allowed."
    return ""

def _obscure(password, runner=None):
    exe = rclone_exe()
    if not password or (runner is None and not exe):
        return password
    try:
        run = runner or (lambda argv: subprocess.run(argv, capture_output=True, text=True, timeout=20))
        r = run([exe or "rclone", "obscure", password])
        out = (r.stdout or "").strip()
        return out or password
    except Exception:
        return password

def add_remote(data_dir, name, rtype, params=None, runner=None):
    err = validate_remote_name(name)
    if err: return {"error": err}
    if rtype not in ALL_TYPES:
        return {"error": "Unknown remote type: " + str(rtype)}
    params = params or {}
    allowed = ALL_TYPES[rtype]["keys"]
    cfg = _read_cfg(data_dir)
    if not cfg.has_section(name):
        cfg.add_section(name)
    cfg.set(name, "type", rtype)
    for key in allowed:
        val = str(params.get(key, "") or "").strip()
        if not val:
            continue
        if key == "pass":
            val = _obscure(val, runner)
        cfg.set(name, key, val)
    p = config_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w") as f:
        cfg.write(f)
    try: os.chmod(p, 0o600)
    except OSError: pass
    return {"ok": True, "remote": [r for r in list_remotes(data_dir) if r["name"] == name][0],
            "note": "Saved. Secret/token stored only in rclone.conf (0600), never shown back."}

def delete_remote(data_dir, name):
    err = validate_remote_name(name)
    if err: return {"error": err}
    cfg = _read_cfg(data_dir)
    if not cfg.has_section(name):
        return {"error": "Remote not found: " + name}
    cfg.remove_section(name)
    p = config_path(data_dir)
    with open(p, "w") as f:
        cfg.write(f)
    try: os.chmod(p, 0o600)
    except OSError: pass
    return {"ok": True, "deleted": name}

def _run(data_dir, args, runner=None, timeout=60):
    exe = rclone_exe()
    if runner is None and not exe:
        return None, {"error": "rclone is not installed on this host — install rclone first, then retry."}
    argv = [exe or "rclone", "--config", str(config_path(data_dir))] + args
    run = runner or (lambda a: subprocess.run(a, capture_output=True, text=True, timeout=timeout))
    try:
        r = run(argv)
    except Exception as e:
        return None, {"error": str(e)}
    if r.returncode != 0:
        tail = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()
        return None, {"error": "rclone failed: " + (tail[-1] if tail else "exit " + str(r.returncode))}
    return r, None

def _known(data_dir, name):
    err = validate_remote_name(name)
    if err: return err
    if name not in _read_cfg(data_dir).sections():
        return "Remote not found: " + str(name) + " — add it first."
    return ""

def test_remote(data_dir, name, runner=None):
    err = _known(data_dir, name)
    if err: return {"error": err}
    r, errd = _run(data_dir, ["lsd", name + ":"], runner=runner, timeout=45)
    if errd: return errd
    folders = [l.split()[-1] for l in (r.stdout or "").splitlines() if l.strip()]
    return {"ok": True, "remote": name, "folders": folders[:100],
            "message": "Connected — " + str(len(folders)) + " folder(s) at top level."}

def list_remote(data_dir, name, path="", runner=None):
    err = _known(data_dir, name) or validate_remote_path(path)
    if err: return {"error": err}
    target = name + ":" + (path or "").strip("/")
    r, errd = _run(data_dir, ["lsjson", target, "--max-depth", "1"], runner=runner, timeout=60)
    if errd: return errd
    try:
        raw = json.loads(r.stdout or "[]")
    except Exception:
        return {"error": "Could not read remote listing."}
    base = (path or "").strip("/")
    items = []
    for i in raw[:500]:
        rel = (base + "/" + i.get("Name", "")).strip("/")
        items.append({"name": i.get("Name", ""), "dir": bool(i.get("IsDir")),
                      "size": i.get("Size", 0) if not i.get("IsDir") else 0,
                      "rel": rel, "modified": i.get("ModTime", "")})
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"remote": name, "path": base, "items": items}

def transfer_plan(data_dir, name, path, dest, direction):
    err = _known(data_dir, name) or validate_remote_path(path)
    if err: return {"error": err}
    if direction not in ("download", "upload"):
        return {"error": "Direction must be download or upload."}
    if not path:
        return {"error": "Choose a file/folder on the remote first."}
    if not dest:
        return {"error": "Choose a destination folder/file on this device."}
    if direction == "upload" and not pathlib.Path(dest).exists():
        return {"error": "Upload source not found on this device: " + str(dest)}
    return {"ok": True, "remote": name, "path": path, "dest": dest, "direction": direction}

def transfer(data_dir, name, path, dest, direction, progress=None, runner=None):
    """Copy one file/folder with progress %. progress(pct, message)."""
    plan = transfer_plan(data_dir, name, path, dest, direction)
    if plan.get("error"):
        return plan
    remote_target = name + ":" + path.strip("/")
    if direction == "download":
        destp = pathlib.Path(dest)
        if destp.is_dir() or str(dest).endswith(("/", "\\")):
            destp.mkdir(parents=True, exist_ok=True)
            local = destp / pathlib.PurePosixPath(path).name
        else:
            local = destp
            local.parent.mkdir(parents=True, exist_ok=True)
        args = ["copyto", remote_target, str(local), "--progress", "--stats", "1s"]
        result_dest = str(local)
    else:
        args = ["copyto", str(dest), remote_target, "--progress", "--stats", "1s"]
        result_dest = remote_target
    if progress: progress(1, "Starting rclone " + direction + "…")
    exe = rclone_exe()
    if runner is None and not exe:
        return {"error": "rclone is not installed on this host — install rclone first, then retry."}
    argv = [exe or "rclone", "--config", str(config_path(data_dir))] + args
    if runner is not None:
        r = runner(argv)
        if r.returncode != 0:
            return {"error": "rclone transfer failed."}
        if progress: progress(100, "Done")
        return {"ok": True, "dest": result_dest, "direction": direction}
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    tail = []
    for line in proc.stdout:
        tail.append(line.rstrip())
        m = re.search(r"(\d{1,3})%", line)
        if m and progress:
            progress(min(99, int(m.group(1))), line.strip()[:160])
    proc.wait()
    if proc.returncode != 0:
        return {"error": "rclone transfer failed: " + (tail[-1] if tail else str(proc.returncode))}
    if progress: progress(100, "Done")
    return {"ok": True, "dest": result_dest, "direction": direction}

def save_upload(dest_dir, name, stream, length):
    """This-computer upload: save browser file to chosen device folder."""
    safe = pathlib.Path(name or "").name
    if not safe:
        return {"error": "No file name."}
    if not dest_dir:
        return {"error": "Choose a destination folder on the logged-in device first."}
    destp = pathlib.Path(dest_dir)
    destp.mkdir(parents=True, exist_ok=True)
    target = destp / safe
    if target.exists():
        stem, suffix = target.stem, target.suffix
        n = 1
        while target.exists():
            target = destp / (stem + " (" + str(n) + ")" + suffix); n += 1
    h = hashlib.sha256(); left = length
    with open(target, "wb") as f:
        while left > 0:
            chunk = stream.read(min(1024 * 256, left))
            if not chunk: break
            f.write(chunk); h.update(chunk); left -= len(chunk)
    return {"ok": True, "path": str(target), "name": target.name,
            "size": target.stat().st_size, "sha256": h.hexdigest()}
