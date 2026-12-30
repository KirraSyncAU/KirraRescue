import io, json, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "desktop"))
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import tray_core as core

class FakeResp:
    def __enter__(self): return io.BytesIO(json.dumps({"app": "KirraRescue", "version": "0.1.1"}).encode())
    def __exit__(self, *a): pass

class TrayTests(unittest.TestCase):
    def test_url_normalize(self):
        self.assertEqual(core.normalize_url("192.168.1.5"), "http://192.168.1.5:8772/")
        self.assertEqual(core.normalize_url("nas.local:8772"), "http://nas.local:8772/")
        self.assertEqual(core.normalize_url("https://nas:8481"), "https://nas:8481/")
        self.assertEqual(core.normalize_url("nas:8481"), "https://nas:8481/")
        self.assertEqual(core.normalize_url(""), "")
    def test_config_roundtrip_and_target(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "tray-config.json"
            cfg = {"server_url": "http://nas:8772/", "mode": "remote", "autostart": True}
            core.save_config(cfg, p)
            self.assertEqual(core.load_config(p)["mode"], "remote")
            self.assertEqual(core.target_url(cfg), "http://nas:8772/")
            self.assertEqual(core.target_url({"mode": "local"}), core.LOCAL_URL)
    def test_status_mocked(self):
        ok, msg = core.check_status({"mode": "local"}, opener=lambda req, timeout=4: FakeResp())
        self.assertTrue(ok); self.assertIn("answering", msg)
        def boom(req, timeout=4): raise OSError("refused")
        ok, msg = core.check_status({"mode": "local"}, opener=boom)
        self.assertFalse(ok); self.assertIn("not answering", msg)
    def test_menu_and_about(self):
        labels = [x[0] for x in core.menu_items({"mode": "local"})]
        for want in ["Open KirraRescue", "Status", "Help - About KirraRescue"]:
            self.assertIn(want, labels)
        self.assertTrue(any("Connect to KirraNAS" in x for x in labels))
        about = core.about_text()
        for want in ["Rasel Mahmud", "Ashi and Arizrah", "MIT", "KirraSyncAU@gmail.com", "github.com/KirraSyncAU/KirraRescue"]:
            self.assertIn(want, about)
    def test_open_browser_url(self):
        seen = []
        url = core.open_browser({"mode": "remote", "server_url": "nas"}, opener=seen.append)
        self.assertEqual(url, "http://nas:8772/"); self.assertEqual(seen, [url])
    def test_downloads_no_fake_binaries(self):
        import app
        for d in app.download_list():
            if d["status"] == "ready":
                self.assertTrue((app.DOWNLOADS / d["file"]).exists())
            else:
                self.assertEqual(d["file"], "")

if __name__ == "__main__":
    unittest.main()
