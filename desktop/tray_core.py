#!/usr/bin/env python3
"""KirraRescue tray core — shared Windows/Linux logic, stdlib only.

Tray icon opens KirraRescue in the default browser. Local mode talks to
the local service (127.0.0.1:8772); remote mode remembers a
KirraNAS/Rescue server address. No secrets are stored here: sign-in is
in the browser (Rescue own login, or KirraNAS SSO when NAS-installed).
Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import json, os, pathlib, platform, subprocess, urllib.request, webbrowser

VERSION = "0.6.0"
APP = "KirraRescue"
LOCAL_URL = "http://127.0.0.1:8772/"
GITHUB = "https://github.com/KirraSyncAU/KirraRescue"

def config_path():
    if platform.system() == "Windows":
        base = pathlib.Path(os.environ.get("ProgramData", r"C:\ProgramData")) / APP
    else:
        base = pathlib.Path(os.environ.get("XDG_CONFIG_HOME", pathlib.Path.home() / ".config")) / "kirrarescue"
    return base / "tray-config.json"

def load_config(path=None):
    cfg = {"server_url": "", "mode": "local", "autostart": True}
    try:
        cfg.update(json.loads(pathlib.Path(path or config_path()).read_text()))
    except Exception:
        pass
    return cfg

def save_config(cfg, path=None):
    p = pathlib.Path(path or config_path()); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2))
    try: os.chmod(p, 0o600)
    except OSError: pass
    return p

def normalize_url(text):
    """'192.168.1.5' / 'nas:8772' / 'https://nas' -> full Rescue URL."""
    t = (text or "").strip().rstrip("/")
    if not t:
        return ""
    if "://" not in t:
        scheme = "https" if t.endswith(":8481") else "http"
        t = f"{scheme}://{t}"
    from urllib.parse import urlparse
    u = urlparse(t)
    if not u.hostname:
        return ""
    port = u.port
    if port is None and u.scheme == "http":
        port = 8772
    netloc = u.hostname + (f":{port}" if port else "")
    return f"{u.scheme}://{netloc}/"

def target_url(cfg):
    if cfg.get("mode") == "remote" and cfg.get("server_url"):
        return normalize_url(cfg["server_url"]) or LOCAL_URL
    return LOCAL_URL

def check_status(cfg, opener=None, timeout=4):
    """Return (ok, plain-English status). opener injectable for tests."""
    url = target_url(cfg)
    where = "connected server" if cfg.get("mode") == "remote" and cfg.get("server_url") else "local service"
    try:
        req = urllib.request.Request(url + "health")
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
        if data.get("app") == APP:
            return True, f"KirraRescue {data.get('version','')} answering ({where}, {url})"
        return False, f"Something answered at {url} but it is not KirraRescue."
    except Exception as e:
        return False, f"KirraRescue not answering ({where}, {url}): {e}. Start the local service or check the server address."

def open_browser(cfg, opener=None):
    url = target_url(cfg)
    (opener or webbrowser.open)(url)
    return url

def menu_items(cfg, running=True):
    """Tray menu model — same labels Windows + Linux."""
    return [
        ("Open KirraRescue", "open"),
        ("Status", "status"),
        ("Connect to KirraNAS / Rescue server...", "connect"),
        ("Use local service", "local"),
        ("Stop local Rescue service" if running else "Start local Rescue service", "toggle_service"),
        ("Help - About KirraRescue", "about"),
        ("Copy system info", "sysinfo"),
        ("Exit tray (service keeps running)", "exit"),
    ]

def about_text():
    return (f"KirraRescue {VERSION}\nBuild: {VERSION}\n\n"
            "Concept, idea and project management - Rasel Mahmud (founder).\n"
            "Developers: Ashi and Arizrah.\n"
            "MIT. Copyright contact: KirraSyncAU@gmail.com\n\n"
            f"GitHub: {GITHUB}\nKirraSyncAU: https://github.com/KirraSyncAU\n"
            f"Releases / updates: {GITHUB}/releases\n"
            f"Changelog: {GITHUB}/blob/main/CHANGELOG.md\n"
            f"Report an issue: {GITHUB}/issues")

def system_info(cfg):
    return (f"KirraRescue tray {VERSION}\nComputer: {platform.node()}\n"
            f"OS: {platform.system()} {platform.release()}\nMode: {cfg.get('mode','local')}\n"
            f"Target: {target_url(cfg)}\n(no passwords, tokens or secrets included)")

def linux_service(action):
    """systemd user service first, then system service. Returns message."""
    for scope in (["--user"], []):
        r = subprocess.run(["systemctl", *scope, action, "kirrarescue"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return f"Local Rescue service {action}ed."
    return "Could not " + action + " local service (no kirrarescue systemd unit found). Install KirraRescue native first, or use Connect to server."
