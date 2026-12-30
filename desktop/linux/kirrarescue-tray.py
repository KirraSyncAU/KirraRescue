#!/usr/bin/env python3
"""KirraRescue Linux tray — shield icon, opens KirraRescue in browser.

Uses GTK AppIndicator/Ayatana when present, else pystray, else plain
fallback: --open opens the browser, --status prints status (no tray
library needed). Menu labels come from tray_core (same as Windows).
"""
import argparse, pathlib, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, "/opt/kirrarescue/desktop")
import tray_core as core

ICON = next((str(p) for p in [pathlib.Path(__file__).resolve().parent.parent.parent / "assets/icon.png",
             pathlib.Path("/opt/kirrarescue/assets/icon.png"),
             pathlib.Path.home() / ".local/share/icons/kirrarescue.png"] if p.exists()), "drive-harddisk")

def notify(title, text):
    try: subprocess.run(["notify-send", "-i", ICON, title, text], timeout=5)
    except Exception: print(f"{title}: {text}")

def ask_server(current):
    for cmd in (["zenity", "--entry", "--title=Connect to KirraNAS / Rescue server",
                 "--text=Server address (e.g. 192.168.1.5, nas.local:8772, https://nas:8481). Leave blank for local.",
                 f"--entry-text={current}"],
                ["kdialog", "--inputbox", "Server address (blank = local)", current]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if r.returncode == 0: return r.stdout.strip()
            return None
        except FileNotFoundError: continue
    return None

def handle(action, cfg):
    if action == "open":
        ok, msg = core.check_status(cfg)
        if not ok: notify("KirraRescue", msg)
        core.open_browser(cfg)
    elif action == "status":
        notify("KirraRescue status", core.check_status(cfg)[1])
    elif action == "connect":
        val = ask_server(cfg.get("server_url", ""))
        if val is not None:
            if val:
                cfg.update(server_url=core.normalize_url(val), mode="remote")
            else:
                cfg.update(server_url="", mode="local")
            core.save_config(cfg); notify("KirraRescue", "Target: " + core.target_url(cfg))
    elif action == "local":
        cfg["mode"] = "local"; core.save_config(cfg); notify("KirraRescue", "Using local service " + core.LOCAL_URL)
    elif action == "toggle_service":
        ok, _ = core.check_status({**cfg, "mode": "local"})
        notify("KirraRescue", core.linux_service("stop" if ok else "start"))
    elif action == "about":
        notify("About KirraRescue", core.about_text())
    elif action == "sysinfo":
        info = core.system_info(cfg)
        try:
            subprocess.run(["xclip", "-selection", "clipboard"], input=info.encode(), timeout=5)
            notify("KirraRescue", "System info copied (no secrets).")
        except Exception: notify("KirraRescue", info)
    return cfg

def run_gtk(cfg):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    try:
        gi.require_version("AyatanaAppIndicator3", "0.1")
        from gi.repository import AyatanaAppIndicator3 as Ind
    except Exception:
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3 as Ind
    ind = Ind.Indicator.new("kirrarescue", ICON, Ind.IndicatorCategory.APPLICATION_STATUS)
    ind.set_status(Ind.IndicatorStatus.ACTIVE)
    ind.set_title("KirraRescue")
    menu = Gtk.Menu()
    for label, action in core.menu_items(cfg):
        item = Gtk.MenuItem(label=label)
        if action == "exit":
            item.connect("activate", lambda *_: Gtk.main_quit())
        else:
            item.connect("activate", lambda *_a, a=action: handle(a, cfg))
        menu.append(item)
    menu.show_all(); ind.set_menu(menu)
    notify("KirraRescue", "Tray icon running. Click it, then Open KirraRescue.")
    Gtk.main()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--open", action="store_true"); ap.add_argument("--status", action="store_true")
    ap.add_argument("--connect", metavar="ADDR"); ap.add_argument("--about", action="store_true")
    a = ap.parse_args(); cfg = core.load_config()
    if a.connect is not None:
        cfg.update(server_url=core.normalize_url(a.connect), mode="remote" if a.connect else "local")
        core.save_config(cfg); print("Target:", core.target_url(cfg)); return
    if a.about: print(core.about_text()); return
    if a.status: print(core.check_status(cfg)[1]); return
    if a.open: print("Opening", core.open_browser(cfg)); return
    try:
        run_gtk(cfg)
    except Exception as e:
        print(f"Tray library not available ({e}).\nInstall: sudo apt install gir1.2-ayatanaappindicator3-0.1 python3-gi\n"
              f"Opening KirraRescue in browser instead: {core.target_url(cfg)}")
        core.open_browser(cfg)

if __name__ == "__main__":
    main()
