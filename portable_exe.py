#!/usr/bin/env python3
"""KirraRescue-Portable.exe entry point (PyInstaller onefile, Windows).

Double-click the EXE: Windows asks UAC once (manifest
requireAdministrator - raw-disk/deployment/firewall work needs it),
the local service starts on 127.0.0.1:8772, the tray icon appears
and the browser opens straight in - portable = NO login, local-only.
Data/config live in the data folder beside the EXE. No install, no registry,
no Python needed on the PC (embedded in the EXE by PyInstaller).
Already running? Just opens the browser and exits.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
"""
import os, pathlib, shutil, subprocess, sys, threading, time
import urllib.request, webbrowser

APP = "KirraRescue"; PORT = 8772; ENV = "KIRRARESCUE"
URL = f"http://127.0.0.1:{PORT}/"


def exe_dir():
    if getattr(sys, "frozen", False):
        return pathlib.Path(sys.executable).resolve().parent
    return pathlib.Path(__file__).resolve().parent


def bundle_dir():
    return pathlib.Path(getattr(sys, "_MEIPASS", exe_dir()))


def health_ok():
    try:
        with urllib.request.urlopen(URL + "health", timeout=2) as r:
            return r.status == 200
    except Exception:
        try:
            with urllib.request.urlopen(URL + "api/health", timeout=2) as r:
                return r.status == 200
        except Exception:
            return False


def open_browser_when_ready():
    for _ in range(60):
        if health_ok():
            break
        time.sleep(0.5)
    print(f"Opening {URL} (no login - portable, local only)", flush=True)
    webbrowser.open(URL)


def start_tray(data_dir):
    """Launch the bundled PowerShell tray (Open/Status/Stop/About).
    Tray Open checks health first, so it opens the browser for this
    already-running EXE service - no Python/app.py needed."""
    if os.name != "nt":
        return
    src = bundle_dir() / "KirraRescueTray.ps1"
    if not src.exists():
        src = exe_dir() / "KirraRescueTray.ps1"
    if not src.exists():
        print("Tray script not bundled; browser + this window still work.")
        return
    tray_dir = data_dir / "tray"; tray_dir.mkdir(parents=True, exist_ok=True)
    dst = tray_dir / "KirraRescueTray.ps1"
    try:
        shutil.copy2(src, dst)
        ico = bundle_dir() / "kirrarescue.ico"
        if ico.exists():
            shutil.copy2(ico, exe_dir() / "kirrarescue.ico")
    except OSError:
        dst = src
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-WindowStyle", "Hidden", "-File", str(dst),
             "-Portable", "-InstallDir", str(exe_dir()),
             "-DataDir", str(data_dir)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print("Tray icon started (near the clock, click ^ if hidden).")
    except OSError as e:
        print(f"Tray did not start ({e}); browser still opens.")


def main():
    data_dir = exe_dir() / "data"; data_dir.mkdir(parents=True, exist_ok=True)
    os.environ[ENV + "_PORTABLE"] = "1"
    os.environ["KIRRA_PORTABLE"] = "1"
    os.environ.setdefault(ENV + "_DATA", str(data_dir))
    os.environ[ENV + "_HOST"] = "127.0.0.1"
    print("=" * 58)
    print(f" {APP}-Portable - no install, NO login, local only")
    print(f" Portal: {URL}")
    print(f" Data:   {data_dir}")
    print(" Close this window / tray Exit to stop.")
    print("=" * 58, flush=True)
    if health_ok():
        print(f"{APP} already running - opening browser.")
        webbrowser.open(URL)
        return 0
    start_tray(data_dir)
    threading.Thread(target=open_browser_when_ready, daemon=True).start()
    sys.argv = [sys.argv[0], "--portable", "--host", "127.0.0.1",
                "--port", str(PORT)]
    import app
    app.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
