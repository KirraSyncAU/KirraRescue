import os, pathlib, shutil, subprocess, sys, tempfile, unittest
os.environ.setdefault("KIRRARESCUE_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import app, preinstall as pre, windows_iso as wiso, portable_package as port

ROOT = pathlib.Path(__file__).parent.parent
HP = {"manufacturer": "HP", "model": "EliteBook 840 G8", "serial": "5DXXXXXX"}

def make_windows_iso(dest):
    """Tiny bootable Windows-marker ISO fixture via xorriso (test only;
    real source is always the user's official Windows ISO)."""
    stage = pathlib.Path(tempfile.mkdtemp())
    (stage / "sources").mkdir(); (stage / "boot").mkdir()
    (stage / "efi/microsoft/boot").mkdir(parents=True)
    (stage / "setup.exe").write_bytes(b"MZ fixture")
    (stage / "sources/install.wim").write_bytes(b"WIM fixture" * 100)
    (stage / "sources/boot.wim").write_bytes(b"BOOT fixture")
    (stage / "boot/etfsboot.com").write_bytes(b"\x00" * 2048)
    (stage / "efi/microsoft/boot/efisys.bin").write_bytes(b"\x00" * 2048)
    (stage / "efi/boot").mkdir(parents=True)
    (stage / "efi/boot/bootx64.efi").write_bytes(b"EFI fixture")
    r = subprocess.run(["xorriso", "-as", "mkisofs", "-iso-level", "3",
                        "-R", "-J", "-joliet-long", "-D", "-N",
                        "-relaxed-filenames", "-V", "WIN_FIXTURE",
                        "-o", str(dest), "-b", "boot/etfsboot.com",
                        "-no-emul-boot", "-boot-load-size", "8",
                        "-boot-info-table", "-eltorito-alt-boot",
                        "-e", "efi/microsoft/boot/efisys.bin", "-no-emul-boot",
                        str(stage)], capture_output=True, text=True)
    shutil.rmtree(stage, ignore_errors=True)
    assert r.returncode == 0, r.stderr
    return dest

class SafeBrowseTests(unittest.TestCase):
    def test_roots_browse_and_escape_refused(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            (base / "isos").mkdir(); (base / "isos/Win11.iso").write_bytes(b"x")
            (base / "isos/readme.txt").write_text("x")
            roots = [{"path": td, "label": "test", "exists": True}]
            top = wiso.browse_path("", roots)
            self.assertEqual(top["items"][0]["path"], td)
            listing = wiso.browse_path(str(base / "isos"), roots)
            self.assertEqual([i["name"] for i in listing["items"]], ["Win11.iso"])
            self.assertTrue(listing["items"][0]["is_iso"])
            with self.assertRaises(ValueError):
                wiso.browse_path("/etc", roots)
            with self.assertRaises(ValueError):
                wiso.resolve_under_roots(str(base / "../outside"), roots,
                                         must_exist=False)
            os.symlink("/etc", base / "escape")
            names = [i["name"] for i in wiso.browse_path(td, roots)["items"]]
            self.assertNotIn("escape", names)

    def test_env_roots(self):
        roots = wiso.safe_roots("/data", env={"KIRRARESCUE_BROWSE_ROOTS": "/srv/isos:/mnt/usb"})
        self.assertEqual([r["path"] for r in roots], ["/srv/isos", "/mnt/usb"])

class IsoInspectExportTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("xorriso"), "xorriso not available")
    def test_inspect_windows_iso(self):
        with tempfile.TemporaryDirectory() as td:
            iso = make_windows_iso(pathlib.Path(td) / "Win11.iso")
            info = wiso.inspect_iso(iso, compute_hash=True)
            self.assertTrue(info["iso9660"]); self.assertTrue(info["windows"])
            self.assertTrue(info["bootable_bios"]); self.assertTrue(info["bootable_uefi"])
            self.assertTrue(info["markers"]["sources/install.wim"])
            self.assertEqual(len(info["sha256"]), 64)
            self.assertIn("never bundles", info["note"])

    def test_inspect_rejects_non_iso_and_warns_stub(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "x.txt"; p.write_text("hi")
            with self.assertRaises(ValueError): wiso.inspect_iso(p)
            stub = pathlib.Path(td) / "stub.iso"; stub.write_bytes(b"nope")
            info = wiso.inspect_iso(stub)
            self.assertFalse(info["windows"])
            self.assertTrue(any("100 MB" in w for w in info["warnings"]))

    def test_export_plans_all_kinds(self):
        with tempfile.TemporaryDirectory() as td:
            roots = [{"path": td, "label": "t", "exists": True}]
            server = wiso.export_plan("server", "Custom.iso", td, roots=roots)
            self.assertEqual(server["dest"], str(pathlib.Path(td) / "Custom.iso"))
            this = wiso.export_plan("this-computer", "Custom.iso", data_dir=td)
            self.assertIn("save picker", " ".join(this["steps"]))
            cloud = wiso.export_plan("cloud", "Custom.iso", remote="my-drive",
                                     remote_path="isos/custom", data_dir=td)
            self.assertEqual(cloud["dest"], "my-drive:isos/custom/Custom.iso")
            net = wiso.export_plan("rclone", "Custom.iso", remote="office-share",
                                   data_dir=td)
            self.assertTrue(net["dest"].startswith("office-share:"))
            with self.assertRaises(ValueError):
                wiso.export_plan("server", "Custom.iso", "/etc", roots=roots)
            with self.assertRaises(ValueError):
                wiso.export_plan("cloud", "Custom.iso", remote="bad name", data_dir=td)
            with self.assertRaises(ValueError):
                wiso.export_plan("cloud", "Custom.iso", remote="ok",
                                 remote_path="../x", data_dir=td)

class CustomIsoTests(unittest.TestCase):
    def test_tool_status_honest(self):
        none = wiso.tool_status(which=lambda exe: None)
        self.assertFalse(none["can_extract"])
        for needle in ("xorriso", "oscdimg", "DISM", "wimlib"):
            self.assertIn(needle, none["message"] + str(none["tools"]))
        cmds = wiso.build_commands("src.iso", "stage", "out.iso", none)
        self.assertIn("error", cmds)

    def test_plan_refuses_overwrite_source(self):
        with tempfile.TemporaryDirectory() as td:
            iso = pathlib.Path(td) / "Win11.iso"; iso.write_bytes(b"x")
            export = wiso.export_plan("server", "Win11.iso", td,
                                      roots=[{"path": td, "label": "t", "exists": True}])
            with self.assertRaises(ValueError):
                wiso.custom_iso_plan(iso, export)

    @unittest.skipUnless(shutil.which("xorriso"), "xorriso not available")
    def test_build_custom_iso_real(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            src = make_windows_iso(base / "Win11.iso")
            roots = [{"path": td, "label": "t", "exists": True}]
            export = wiso.export_plan("server", "KirraCustom-Windows.iso",
                                      td, roots=roots)
            cl = pre.build_checklist({"device": HP, "intune": "skip"})
            plan = wiso.custom_iso_plan(src, export, roots=roots,
                                        checklist_name=cl["computer_name"])
            self.assertTrue(plan["can_build"])
            self.assertTrue(any("Debloat" in s["label"] for s in plan["stages"]))
            bundle = pre.boot_bundle(cl, str(src))
            seen = []
            r = wiso.build_custom_iso(plan, bundle,
                                      progress=lambda p, m: seen.append(p))
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(seen[-1], 100)
            self.assertTrue(pathlib.Path(r["dest"]).exists())
            self.assertTrue(pathlib.Path(r["checksum_file"]).exists())
            self.assertTrue(r["inspect"]["windows"])
            self.assertTrue(r["inspect"]["markers"]["autounattend.xml"])
            self.assertEqual(r["sha256"], wiso.sha256_file(r["dest"]))
            # never overwrite existing output
            again = wiso.build_custom_iso(plan, bundle)
            self.assertIn("already exists", again["error"])

class DebloatCustomizeTests(unittest.TestCase):
    def test_debloat_recommended_summary_and_script(self):
        sel = pre.resolve_debloat()
        self.assertTrue(sel["enabled"]); self.assertGreater(sel["total"], 30)
        self.assertIn("built-in apps", sel["summary"])
        self.assertIn("privacy/AI", sel["summary"])
        script = pre.debloat_script(sel)
        for needle in ("Microsoft.BingNews", "Remove-AppxPackage",
                       "Remove-WindowsCapability", "TurnOffWindowsCopilot",
                       "DisableAIDataAnalysis", "DiagTrack", "Set-Service"):
            self.assertIn(needle, script)
        off = pre.resolve_debloat({"enabled": False})
        self.assertEqual(off["total"], 0)
        custom = pre.resolve_debloat({"apps": ["Microsoft.BingNews"],
                                      "capabilities": [], "privacy": [],
                                      "services": [], "enabled": True})
        self.assertEqual(custom["total"], 1)
        self.assertNotIn("BingWeather", pre.debloat_script(custom))

    def test_customize_sections_summary_autounattend(self):
        cat = pre.customize_catalogue()
        self.assertEqual([s["id"] for s in cat["sections"]],
                         ["optimize", "appearance", "region", "accounts",
                          "drivers", "branding"])
        cl = pre.build_checklist({"device": HP, "customize": {
            "locale": "en-AU", "timezone": "AUS Eastern Standard Time",
            "local_account": "kirraadmin", "oem_manufacturer": "KirraSyncAU"}})
        self.assertGreater(cl["customize"]["total"], 20)
        self.assertTrue(any("Customise:" in s for s in cl["summary"]))
        self.assertTrue(any("Debloat ON" in s for s in cl["summary"]))
        au = pre.autounattend_xml(cl)
        for needle in ("OEMInformation", "kirraadmin", "en-AU", "Debloat ON"):
            self.assertIn(needle, au)
        fb = pre.first_boot_script(cl)
        for needle in ("DeliveryOptimization", "HideFileExt", "pnputil",
                       "Microsoft.BingNews"):
            self.assertIn(needle, fb)
        bundle = pre.boot_bundle(cl)
        self.assertIn("KirraPreInstall/debloat.ps1", bundle["files"])
        self.assertIn("KirraPreInstall/customize.ps1", bundle["files"])
        overlay = wiso.overlay_files(bundle, {"debloat": True, "branding": True,
                                              "drivers": True, "apps": True,
                                              "autounattend": True})
        self.assertIn("KirraPreInstall/debloat.ps1", overlay)
        self.assertIn("KirraPreInstall/customize.ps1", overlay)
        self.assertIn("KirraDrivers/README.txt", overlay)

class PortableTests(unittest.TestCase):
    def test_manifest_and_audit_staged_tree(self):
        man = port.manifest(app.VERSION)
        self.assertEqual(man["zip"], f"KirraRescue-Portable-{app.VERSION}.zip")
        with tempfile.TemporaryDirectory() as td:
            stage = pathlib.Path(td) / man["folder"]
            (stage / "assets").mkdir(parents=True); (stage / "data").mkdir()
            for rel in port.REQUIRED:
                src = {"Start-KirraRescue.cmd": ROOT / "desktop/windows-installer/portable/Start-KirraRescue.cmd",
                       "README.txt": ROOT / "desktop/windows-installer/portable/README.txt",
                       "KirraRescueTray.ps1": ROOT / "desktop/windows/KirraRescueTray.ps1",
                       "kirrarescue.ico": ROOT / "desktop/windows-installer/kirrarescue.ico",
                       "data/README.txt": None}.get(rel, ROOT / rel)
                dest = stage / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if src is None: dest.write_text("data beside folder")
                else: shutil.copy(src, dest)
            audit = port.audit_portable_tree(stage, app.VERSION)
            self.assertTrue(audit["ok"], audit["problems"])
            (stage / "app.py").unlink()
            self.assertFalse(port.audit_portable_tree(stage, app.VERSION)["ok"])

    def test_build_scripts_portable(self):
        build_all = (ROOT / "desktop/windows-installer/Build-All.cmd").read_text()
        for needle in ("Build-Portable.ps1", "KirraRescue-Portable-0.6.11.zip",
                       "KirraRescue-Setup-0.6.11.exe", "KirraRescue-0.6.11.msi",
                       "winget", "bootstrap_winget"):
            self.assertIn(needle, build_all)
        ps1 = (ROOT / "desktop/windows-installer/Build-Portable.ps1").read_text()
        for needle in ("Compress-Archive", "Start-KirraRescue.cmd", "data",
                       "SHA256SUMS", "no registry"):
            self.assertIn(needle, ps1)
        start = (ROOT / "desktop/windows-installer/portable/Start-KirraRescue.cmd").read_text()
        for needle in ("KIRRARESCUE_DATA", "-Portable", "admin", "no registry"):
            self.assertIn(needle, start)
        code = "\n".join(l for l in start.splitlines()
                          if not l.strip().lower().startswith("rem "))
        for bad in ("reg add", "msiexec", "ProgramData"):
            self.assertNotIn(bad, code)
        tray = (ROOT / "desktop/windows/KirraRescueTray.ps1").read_text()
        for needle in ("[switch]$Portable", "admin - raw disks", "Find-Python",
                       "Python 3.12 not found"):
            self.assertIn(needle, tray)
        self.assertEqual(app.VERSION, "0.6.11")
        self.assertEqual((ROOT / "VERSION").read_text().strip(), "0.6.11")

class UiMarkerTests(unittest.TestCase):
    def test_preinstall_iso_debloat_customize_markers(self):
        for m in ["⭐ Debloat", "Privacy / AI", "Optimize — Performance / Power / Update",
                  "Customize — Theme / Taskbar / Start / Explorer / Wallpaper-Lock-Logon",
                  "Region / Locale", "Accounts / OOBE", "Apps / WinGet",
                  "🧩 Drivers", "🏷 Branding", "windowsCustomizeHtml",
                  "sec-pre-debloat", "sec-pre-privacy", "sec-pre-optimize",
                  "sec-pre-appearance", "sec-pre-region", "sec-pre-accounts",
                  "sec-pre-apps", "sec-pre-drivers", "sec-pre-branding",
                  "sec-win-debloat", "sec-win-customize",
                  "💿 Windows ISO — Browse", "Browse ISO", "isoBrowse",
                  "Drag &amp; drop Windows .iso", "pisofile",
                  "Network share", "Kirra cloud share", "isoRemoteBrowse",
                  "📤 Export destination", "Browse export folder",
                  "This computer", "showSaveFilePicker", "saveToThisComputer",
                  "Create bootable custom Windows ISO", "customIsoCreate",
                  "customIsoPlan", "exportPlan", "debloatSelection",
                  "customizeSelection", "customCount", "data-count",
                  "recommended", "Portable ZIP"]:
            self.assertIn(m, app.PAGE, m)

if __name__ == "__main__":
    unittest.main()
