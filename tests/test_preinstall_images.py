import os, pathlib, re, shutil, subprocess, sys, tempfile, unittest
os.environ.setdefault("KIRRARESCUE_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import preinstall as pre
import preinstall_images as pimg
import windows_iso as wiso

def make_png(w=800, h=600):
    """Generated PNG fixture (gradient) via the pure encoder."""
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            row += bytes((x % 256, y % 256, (x + y) % 256))
        rows.append(bytes(row))
    return pimg._png_encode_rgb(w, h, rows)

class ProcessTests(unittest.TestCase):
    def test_resize_fixture_png_to_1920x1080_jpg_and_png(self):
        png = make_png(800, 600)
        seen = []
        r = pimg.process_image(png, "fixture.png",
                               progress=lambda p, m: seen.append(p))
        self.assertEqual((r["width"], r["height"]), (1920, 1080))
        self.assertEqual(pimg._header_dimensions("png", r["png"]), (1920, 1080))
        if r["jpg"] is not None:  # Pillow present
            self.assertEqual(pimg.sniff_format(r["jpg"]), "jpeg")
            self.assertEqual(pimg._header_dimensions("jpeg", r["jpg"]), (1920, 1080))
            self.assertEqual(r["engine"], "pillow")
        self.assertEqual(seen[-1], 100)
        self.assertTrue(any("upscaled" in w for w in r["warnings"]))

    def test_centre_crop_box(self):
        self.assertEqual(pimg.centre_crop_box(800, 600), (0, 75, 800, 525))
        self.assertEqual(pimg.centre_crop_box(600, 1200), (0, 431, 600, 768))
        self.assertEqual(pimg.centre_crop_box(1920, 1080), (0, 0, 1920, 1080))

    def test_pure_fallback_png(self):
        png = make_png(640, 480)
        r = pimg.process_image(png, "x.png", target=(320, 180), force_pure=True)
        self.assertEqual(r["engine"], "pure-png")
        self.assertIsNone(r["jpg"])
        self.assertEqual(pimg._header_dimensions("png", r["png"]), (320, 180))
        w, h, rows = pimg._png_decode_rgb(r["png"])
        self.assertEqual((w, h, len(rows[0])), (320, 180, 960))
        self.assertTrue(any("Pillow" in w for w in r["warnings"]))

    def test_pure_fallback_jpeg_plain_install_message(self):
        fake_jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64
        # header dimensions unknown -> validation passes format, pure refuses
        with self.assertRaises(ValueError) as cm:
            pimg._process_pure(fake_jpeg, "jpeg", 1920, 1080, None)
        self.assertIn("Pillow", str(cm.exception))
        self.assertIn("apt install python3-pil", str(cm.exception))

    def test_validation_format_and_size(self):
        with self.assertRaises(ValueError):
            pimg.validate_image(b"not an image at all", "x.jpg")
        with self.assertRaises(ValueError) as cm:
            pimg.validate_image(make_png(100, 100), "small.png")
        self.assertIn("too small", str(cm.exception))
        big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (pimg.MAX_INPUT_BYTES + 1)
        with self.assertRaises(ValueError) as cm:
            pimg.validate_image(big, "big.png")
        self.assertIn("25 MB", str(cm.exception))
        with self.assertRaises(ValueError):
            pimg.validate_image(b"", "x.png")
        info = pimg.validate_image(make_png(800, 600), "ok.png")
        self.assertEqual((info["format"], info["width"], info["height"]),
                         ("png", 800, 600))

    def test_pillow_status_plain(self):
        st = pimg.pillow_status()
        self.assertIn("Pillow", st["message"])
        if not st["available"]:
            self.assertIn("apt install python3-pil", st["message"])

class SlotBundleTests(unittest.TestCase):
    def _stored(self, td):
        r = pimg.process_image(make_png(800, 600), "wall.png",
                               target=(640, 360))
        if r["jpg"] is None:  # no Pillow here: fake jpg bytes for path tests
            r["jpg"] = b"\xff\xd8\xff" + b"x" * 32
        pimg.save_slot(td, "wallpaper", r, origin="this computer")
        r2 = pimg.process_image(make_png(900, 500), "lock.png",
                                target=(640, 360))
        if r2["jpg"] is None:
            r2["jpg"] = b"\xff\xd8\xff" + b"y" * 32
        pimg.save_slot(td, "lockscreen", r2, origin="server/NAS")
        return r, r2

    def test_slots_separate_and_status(self):
        with tempfile.TemporaryDirectory() as td:
            self._stored(td)
            st = pimg.slot_status(td)
            self.assertTrue(st["slots"]["wallpaper"]["set"])
            self.assertTrue(st["slots"]["lockscreen"]["set"])
            self.assertFalse(st["same_image"])
            self.assertEqual(st["slots"]["wallpaper"]["bundle_path"],
                             "KirraPreInstall/assets/wallpaper.jpg")
            self.assertIn(r"C:\Windows\Web\Wallpaper\Kirra",
                          st["slots"]["wallpaper"]["windows_path"])
            self.assertTrue(pimg.slot_file(td, "wallpaper", "jpg").exists())
            pimg.clear_slot(td, "wallpaper")
            st = pimg.slot_status(td)
            self.assertFalse(st["slots"]["wallpaper"]["set"])
            self.assertTrue(st["slots"]["lockscreen"]["set"])

    def test_same_image_toggle_mirrors(self):
        with tempfile.TemporaryDirectory() as td:
            r = pimg.process_image(make_png(800, 600), "one.png",
                                   target=(640, 360))
            if r["jpg"] is None:
                r["jpg"] = b"\xff\xd8\xff" + b"x" * 32
            pimg.save_slot(td, "wallpaper", r, same=False)
            st = pimg.set_same_image(td, True)
            self.assertTrue(st["same_image"])
            self.assertTrue(st["slots"]["lockscreen"]["set"])
            self.assertEqual(
                (pathlib.Path(td) / "preinstall-assets/wallpaper.jpg").read_bytes(),
                (pathlib.Path(td) / "preinstall-assets/lockscreen.jpg").read_bytes())
            # upload while same on updates both
            pimg.save_slot(td, "lockscreen", r, same=True)
            self.assertTrue(pimg.slot_status(td)["slots"]["wallpaper"]["set"])

    def test_bundle_paths_oem_backgrounds(self):
        with tempfile.TemporaryDirectory() as td:
            self._stored(td)
            files = pimg.bundle_files(td)
            for rel in ("KirraPreInstall/assets/wallpaper.jpg",
                        "KirraPreInstall/assets/wallpaper.png",
                        "KirraPreInstall/assets/lockscreen.jpg",
                        "KirraPreInstall/assets/lockscreen.png",
                        "sources/$OEM$/$$/Web/Wallpaper/Kirra/wallpaper.jpg",
                        "sources/$OEM$/$$/Web/Wallpaper/Kirra/lockscreen.jpg",
                        "sources/$OEM$/$$/System32/oobe/info/backgrounds/backgroundDefault.jpg",
                        "sources/$OEM$/$1/KirraDeploy/assets/wallpaper.jpg",
                        "KirraBranding/wallpaper.jpg", "KirraBranding/lock.jpg"):
                self.assertIn(rel, files, rel)
            self.assertEqual(
                files["sources/$OEM$/$$/System32/oobe/info/backgrounds/backgroundDefault.jpg"],
                files["KirraPreInstall/assets/lockscreen.jpg"])

    def test_boot_bundle_and_overlay_and_export(self):
        with tempfile.TemporaryDirectory() as td:
            self._stored(td)
            cl = pre.build_checklist({
                "device": {"manufacturer": "HP", "serial": "X1"},
                "images": {"same_image": False,
                           "wallpaper": {"set": True, "source": {"name": "wall.png"}},
                           "lockscreen": {"set": True, "source": {"name": "lock.png"}}}})
            self.assertTrue(any("Wallpaper/lock images" in s
                                for s in cl["summary"]))
            bundle = pre.boot_bundle(cl, image_assets=pimg.bundle_files(td))
            self.assertIn("KirraPreInstall/assets/wallpaper.jpg",
                          bundle["binary_files"])
            self.assertIn("KirraPreInstall/assets/lockscreen.jpg",
                          bundle["sha256"])
            au = bundle["files"]["autounattend.xml"]
            self.assertIn("backgroundDefault.jpg", au)
            self.assertIn("LockScreenImage", au)
            overlay = wiso.overlay_files(bundle, {"images": True})
            self.assertIn("sources/$OEM$/$$/System32/oobe/info/backgrounds/backgroundDefault.jpg",
                          overlay)
            self.assertIsInstance(
                overlay["KirraPreInstall/assets/wallpaper.jpg"], bytes)
            out = pathlib.Path(td) / "export"
            written = pre.export_bundle(bundle, out)
            self.assertTrue((out / "KirraPreInstall/assets/wallpaper.jpg").exists())
            self.assertTrue((out / "sources/$OEM$/$$/Web/Wallpaper/Kirra/wallpaper.jpg").exists())
            self.assertTrue(any(w.endswith("backgroundDefault.jpg")
                                for w in written))

    def test_first_boot_registry_policy(self):
        cl = pre.build_checklist({"device": {"manufacturer": "HP",
                                             "serial": "X1"}})
        fb = pre.first_boot_script(cl)
        for needle in (r"C:\Windows\Web\Wallpaper\Kirra\wallpaper.jpg",
                       r"C:\Windows\System32\oobe\info\backgrounds\backgroundDefault.jpg",
                       "LockScreenImage", "PersonalizationCSP",
                       r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\Personalization",
                       "WallpaperStyle", "KirraPreInstall\\assets"):
            self.assertIn(needle, fb, needle)
        cust = pre.customize_script(pre.resolve_customize())
        self.assertIn("LockScreenImage", cust)

class UiMarkerTests(unittest.TestCase):
    def test_image_ui_markers_and_js_syntax(self):
        import app
        for m in ("🖼 Wallpaper / Lock / Logon images — browse",
                  "imageSlotsHtml", "imgSlotHtml", "imgUpload", "imgBrowse",
                  "imgFromPath", "imgRemoteBrowse", "imgRemotePick",
                  "imgSameToggle", "imgClear", "imagesSelection",
                  "Use same image for wallpaper + lock/logon",
                  "Desktop wallpaper", "Lock screen / logon",
                  "Browse server/NAS", "Network / rclone path",
                  "1920x1080 JPG (also PNG)",
                  "KirraPreInstall/assets/wallpaper.jpg",
                  "backgroundDefault.jpg", "sec-pre-images",
                  "sec-win-images", "/api/preinstall/image-upload",
                  "lockscreen-kirra" if False else "Wallpaper-Lock-Logon"):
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
