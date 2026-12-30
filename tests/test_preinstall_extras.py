import io, json, os, pathlib, re, shutil, subprocess, sys, tempfile
import unittest, zipfile
os.environ.setdefault("KIRRARESCUE_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import preinstall as pre
import preinstall_drivers as drv
import preinstall_essential8 as e8
import preinstall_images as pimg
import preinstall_kirraapps as kapp
import windows_iso as wiso

HP = {"manufacturer": "HP", "model": "EliteBook", "serial": "X1"}

def png_fixture(w=800, h=600):
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            row += bytes((x % 256, y % 256, 99))
        rows.append(bytes(row))
    return pimg._png_encode_rgb(w, h, rows)

class DriversTests(unittest.TestCase):
    def test_zip_folder_counts_warnings_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("net/e1d.inf", "[Version]")
                z.writestr("net/e1d.sys", "x")
                z.writestr("net/e1d.cat", "y")
                z.writestr("setup.exe", "MZxxxx")
                z.writestr("readme.txt", "ignore me")
                z.writestr("../evil.inf", "z")
            r = drv.add_driver_bytes(td, "hp-pack.zip", buf.getvalue())
            self.assertEqual(len(r["added"]), 5)  # txt skipped, evil sanitised in
            st = drv.status(td)
            self.assertTrue(st["set"])
            self.assertEqual(st["inf_count"], 2)
            self.assertEqual(st["installers"], 1)
            self.assertTrue(any("brand" in b["name"] or b["brand"] == "HP"
                                for b in st["brands"]))
            files = drv.bundle_files(td)
            self.assertTrue(any(k.startswith("KirraDrivers/hp-pack/net/")
                                for k in files))
            self.assertTrue(any("KirraDeploy/drivers" in k for k in files))
            with self.assertRaises(ValueError):
                drv.add_driver_bytes(td, "notes.txt", b"hello")
            folder = pathlib.Path(td) / "src"
            (folder / "chipset").mkdir(parents=True)
            (folder / "chipset" / "chip.inf").write_text("[Version]")
            r2 = drv.add_driver_path(td, folder)
            self.assertEqual(len(r2["added"]), 1)
            self.assertTrue(any("without .sys/.cat" in w
                                for w in drv.status(td)["warnings"]))

    def test_driver_automation_script_and_bundle(self):
        cl = pre.build_checklist({"device": HP, "drivers": {
            "set": True, "file_count": 5, "inf_count": 2, "total_mb": 3.0}})
        fb = pre.first_boot_script(cl)
        for needle in ("pnputil /add-driver", "Microsoft.Update.Session",
                       "Type='Driver'", "missing-drivers.txt",
                       "Get-PnpDevice", "expand.exe", "msiexec"):
            self.assertIn(needle, fb, needle)
        with tempfile.TemporaryDirectory() as td:
            drv.add_driver_bytes(td, "a.inf", b"[Version]")
            bundle = pre.boot_bundle(cl, driver_assets=drv.bundle_files(td))
            self.assertIn("KirraDrivers/inject-drivers-dism.cmd", bundle["files"])
            self.assertIn("DISM /Image:", bundle["files"]["KirraDrivers/inject-drivers-dism.cmd"])
            overlay = wiso.overlay_files(bundle, {"drivers": True, "apps": True,
                                                  "images": True, "branding": True})
            self.assertIn("KirraDrivers/a.inf", overlay)
            self.assertIn("KirraDrivers/inject-drivers-dism.cmd", overlay)

class KirraAppsTests(unittest.TestCase):
    def test_store_github_pick_token_rules(self):
        with tempfile.TemporaryDirectory() as td:
            st = kapp.save_installer(td, "kirrawatch", "KirraWatch.msi",
                                     b"MZ" + b"x" * 100)
            self.assertTrue(st["apps"]["kirrawatch"]["set"])
            self.assertIn("KirraApps/kirrawatch/KirraWatch.msi",
                          kapp.bundle_files(td, ["kirrawatch"]))
            with self.assertRaises(ValueError):
                kapp.save_installer(td, "kirrawatch", "evil.txt", b"x")
        asset = kapp.pick_release_asset(
            [{"name": "app.zip"}, {"name": "app.msi"},
             {"name": "checksums.txt"}])
        self.assertEqual(asset["name"], "app.msi")
        # github fetch with fake opener
        release = json.dumps({"tag_name": "v9.9", "assets": [
            {"name": "KirraWatch-9.9.msi",
             "browser_download_url": "https://example.invalid/k.msi"}]}).encode()
        class Resp:
            def __init__(self, data): self.data = data
            def read(self, n=-1): return self.data
            def __enter__(self): return self
            def __exit__(self, *a): pass
        calls = []
        def opener(url):
            calls.append(url)
            return Resp(release if "api.github.com" in url else b"MZ" + b"y" * 50)
        name, data, version = kapp.github_latest("kirrawatch", opener=opener)
        self.assertEqual((name, version), ("KirraWatch-9.9.msi", "v9.9"))
        cl = pre.build_checklist({"device": HP, "kirraapps": {
            "enabled": ["kirrawatch", "kirranvr"],
            "server_url": "https://kw.local:9443", "token_set": True}})
        bundle = pre.boot_bundle(cl, kirrawatch_token="SECRET123")
        self.assertIn("SECRET123", bundle["files"]["KirraPreInstall/first-boot.ps1"])
        self.assertNotIn("SECRET123",
                         bundle["files"]["KirraPreInstall/preinstall-profile.json"])
        fb = bundle["files"]["KirraPreInstall/first-boot.ps1"]
        for needle in ("Install-KirraApp", "api.github.com/repos/$repo",
                       "agent-config.json", "kirra-apps.log", "SERVERURL"):
            self.assertIn(needle, fb, needle)

class ScreensaverIconTests(unittest.TestCase):
    def test_user_icon_sizes_and_bundle(self):
        icon = pimg.process_user_icon(png_fixture(), "face.png")
        self.assertEqual(sorted(icon["sizes"]), list(pimg.ICON_SIZES))
        self.assertEqual(pimg._header_dimensions("png", icon["sizes"][448]),
                         (448, 448))
        with tempfile.TemporaryDirectory() as td:
            pimg.save_user_icon(td, icon)
            st = pimg.slot_status(td)
            self.assertTrue(st["usericon"]["set"])
            files = pimg.bundle_files(td)
            self.assertIn("KirraPreInstall/assets/usericon-448.png", files)
            self.assertIn("sources/$OEM$/$1/ProgramData/Microsoft/User Account Pictures/user.png",
                          files)

    def test_screensaver_scr_and_slideshow(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                pimg.save_screensaver(td, b"not a program", "x.scr")
            pimg.save_screensaver(td, b"MZ" + b"x" * 64, "fun.scr",
                                  timeout_min=5)
            st = pimg.slot_status(td)
            self.assertEqual(st["screensaver"]["mode"], "custom-scr")
            self.assertIn("sources/$OEM$/$$/System32/KirraScreensaver.scr",
                          pimg.bundle_files(td))
            pimg.set_screensaver_settings(td, "lock-slideshow", 15)
            lines = "\n".join(pimg.first_boot_extra_lines(
                {"mode": "lock-slideshow", "timeout_min": 15}))
            self.assertIn("SCRNSAVE.EXE", lines)
            self.assertIn("ScreenSaveTimeOut -Value 900", lines)
            self.assertIn("AccountPicture", lines)
            lines = "\n".join(pimg.first_boot_extra_lines(
                {"mode": "custom-scr", "timeout_min": 5}))
            self.assertIn("KirraScreensaver.scr", lines)

class Essential8Tests(unittest.TestCase):
    def test_resolve_report_script(self):
        sel = e8.resolve({"level": 2, "controls": {"macros": 3, "backups": 1}})
        self.assertEqual(sel["overall"], 1)
        self.assertIn("Essential Eight: target ML2", sel["summary"])
        rep = e8.report(sel)
        for name in ("Patch applications", "Multi-factor authentication",
                     "Application control", "Regular backups",
                     "Warning/tradeoff"):
            self.assertIn(name, rep)
        cl = pre.build_checklist({"device": HP,
                                  "essential8": {"level": 2}})
        fb = pre.first_boot_script(cl)
        for needle in ("Essential Eight", "blockcontentexecutionfrominternet",
                       "EnableSmartScreen", "PassportForWork", "EnableLUA",
                       "Checkpoint-Computer"):
            self.assertIn(needle, fb, needle)
        bundle = pre.boot_bundle(cl)
        self.assertIn("KirraPreInstall/essential-eight-report.txt",
                      bundle["files"])

class KirraSecureTests(unittest.TestCase):
    def test_categories_dns_allowlist_apps(self):
        import preinstall_kirrasecure as ks
        cat = ks.catalogue()
        ids = [c["id"] for c in cat["categories"]]
        for need in ("ads", "trackers", "malware", "phishing", "adult",
                     "gambling", "social", "gaming", "streaming"):
            self.assertIn(need, ids)
        self.assertIn("Defender stays", cat["defender_note"])
        sel = ks.resolve({"categories": ["ads", "adult", "social"],
                          "dns": "cloudflare-family",
                          "category_hours": "09:00-17:00",
                          "allowlist": "bank.example, https://school.edu.au/x bad",
                          "app_block": "C:\\Games\\game.exe",
                          "app_allow": "C:\\Apps\\app.exe"})
        self.assertEqual(sel["allowlist"], ["bank.example", "school.edu.au"])
        self.assertEqual(sel["category_hours"], "09:00-17:00")
        script = "\n".join(ks.first_boot_lines(sel, "https://kw.example:9443", "T"))
        for needle in ("KirraSecure", "Set-NetFirewallProfile",
                       "1.1.1.3", "update-filter.ps1", "allow",
                       "KirraSecure-BlockApp", "KirraSecure-AllowApp",
                       "Spamhaus DROP", "FireHOL", "KirraSecure-Blocklist",
                       "/api/kirrasecure/report", "kirrasecure-report.json",
                       "Defender stays Windows default"):
            self.assertIn(needle, script)
        for absent in ("ClamAV", "FreshClam", "YARA", "Sigma", "quarantine"):
            self.assertNotIn(absent, script)
        rep = ks.report(sel)
        self.assertIn("KirraSecure firewall plan", rep)
        self.assertIn("bank.example", rep)

    def test_optional_ticked_default_untick_skips(self):
        import preinstall_kirrasecure as ks, preinstall_kirraapps as ka, preinstall
        self.assertTrue(ks.resolve({})["enabled"])
        self.assertTrue(ks.catalogue()["enabled_default"])
        off = ks.resolve({"enabled": False})
        self.assertFalse(off["enabled"]); self.assertIn("OFF", off["summary"])
        self.assertIn("skipped", "\n".join(ks.first_boot_lines(off)))
        self.assertEqual(ka.resolve_selection({})["enabled"],
                         ["kirrawatch", "kirrasecure"])
        self.assertEqual(ka.resolve_selection({"enabled": []})["enabled"], [])
        defaults = {a["id"]: a["default"] for a in ka.KIRRA_APPS}
        self.assertTrue(defaults["kirrawatch"]); self.assertTrue(defaults["kirrasecure"])
        cl = preinstall.build_checklist({})
        self.assertTrue(cl["kirrasecure"]["enabled"])
        cl = preinstall.build_checklist({"kirraapps": {"enabled": ["kirrawatch"]}})
        self.assertFalse(cl["kirrasecure"]["enabled"])
        cl = preinstall.build_checklist({"kirrasecure": {"enabled": False}})
        self.assertNotIn("kirrasecure", cl["kirraapps"]["enabled"])
        script = "\n".join(ks.first_boot_lines(ks.resolve(
            {"install_mode": "msi", "auto_update": True, "policy_source": "both"}),
            "https://kw.example:9443", "T"))
        for needle in ("KirraSecure-Agent.msi", "KirraSecureAgent",
                       "signed", "rollback", "offline", "allowlist-local",
                       "/api/kirrasecure/policy", "HaGeZi"):
            self.assertIn(needle.lower(), script.lower(), needle)

    def test_bundle_plan_and_no_av(self):
        import preinstall
        cl = preinstall.build_checklist(
            {"kirrasecure": {"categories": ["ads", "malware"],
                             "dns": "quad9"}})
        b = preinstall.boot_bundle(cl)
        self.assertIn("KirraPreInstall/kirrasecure-plan.txt", b["files"])
        self.assertNotIn("KirraPreInstall/endpoint-security-plan.txt", b["files"])
        self.assertIn("KirraSecure", cl["kirrasecure"]["summary"])
        script = b["files"]["KirraPreInstall/first-boot.ps1"]
        self.assertIn("9.9.9.9", script)
        self.assertNotIn("ClamAV", script)


class UiMarkerTests(unittest.TestCase):
    def test_extras_markers_and_js_syntax(self):
        import app
        for m in ("Driver pack", "drvUploadFiles", "drvBrowse",
                  "KirraWatch agent", "kappGithub", "Pull latest from GitHub",
                  "screensaverHtml", "userIconHtml", "custom .scr",
                  "Login user icon", "Essential Eight — suggest",
                  "essential8Html", "e8ApplyLevel", "sec-pre-essential8",
                  "KirraSecure Firewall", "kirraSecureHtml", "ks-enabled",
                  "optional, ticked by default, untick to skip",
                  "Agent install mode", "Auto-update filtering lists",
                  "Policy source", "How KirraSecure MSI",
                  "sec-pre-kirrasecure", "Defender stays",
                  "missing-drivers.txt", "Use same image"):
            self.assertIn(m, app.PAGE, m)
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        js = re.findall(r"<script>(.*?)</script>", app.PAGE, re.S)[-1]
        with tempfile.NamedTemporaryFile("w", suffix=".js",
                                         delete=False) as f:
            f.write(js); path = f.name
        r = subprocess.run([node, "--check", path],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[:500])

if __name__ == "__main__":
    unittest.main()
