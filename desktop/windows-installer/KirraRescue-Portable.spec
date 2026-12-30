# -*- mode: python ; coding: utf-8 -*-
# KirraRescue-Portable.exe - PyInstaller onefile portable EXE (Windows).
# Build: desktop\windows-installer\Build-PortableExe.ps1 (called by
# Build-All.cmd) -> downloads\KirraRescue-Portable.exe
# Manifest requireAdministrator via uac_admin=True (see
# KirraRescue-Portable.manifest beside this spec). Portable = no install,
# NO login, 127.0.0.1 only, data\ beside the EXE, tray + browser.
# Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
# Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
import pathlib
ROOT = pathlib.Path(SPECPATH).resolve().parent.parent
datas = [
    (str(ROOT / "assets/icon.png"), "assets"),
    (str(ROOT / "assets/boot-icon.png"), "assets"),
    (str(ROOT / "desktop/windows/KirraRescueTray.ps1"), "."),
    (str(ROOT / "desktop/windows-installer/kirrarescue.ico"), "."),
    (str(ROOT / "desktop/windows-installer/portable/portable.flag"), "."),
    (str(ROOT / "desktop/windows-installer/portable/README.txt"), "."),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "VERSION"), "."),
]
a = Analysis(
    [str(ROOT / "portable_exe.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=['account_recovery', 'recovery', 'windows_engine', 'boot_usb', 'storage_module', 'preinstall', 'preinstall_images', 'preinstall_drivers', 'preinstall_kirraapps', 'preinstall_essential8', 'preinstall_kirrasecure', 'postinstall', 'oem_builder', 'image_restore', 'browse_sources', 'windows_iso', 'portable_package'],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=["tkinter", "test", "unittest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="KirraRescue-Portable",
    debug=False, bootloader_ignore_signals=False, strip=False,
    upx=False, upx_exclude=[], runtime_tmpdir=None,
    console=True,          # visible banner/progress, never blank
    disable_windowed_traceback=False,
    argv_emulation=False, target_arch=None, codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "desktop/windows-installer/kirrarescue.ico"),
    uac_admin=True,        # manifest: requireAdministrator
)
