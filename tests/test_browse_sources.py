import io, json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("KIRRARESCUE_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import browse_sources as bs
import app

class FakeR:
    def __init__(self, out="", rc=0, err=""):
        self.stdout, self.returncode, self.stderr = out, rc, err

def mock_runner(calls):
    def run(argv):
        calls.append(argv)
        joined = " ".join(argv)
        if "obscure" in argv: return FakeR("OBSCURED")
        if "lsd" in argv: return FakeR("          -1 2026-01-01 00:00:00        -1 backups\n")
        if "lsjson" in argv:
            return FakeR(json.dumps([
                {"Name": "photos", "IsDir": True, "Size": -1},
                {"Name": "disk.img", "IsDir": False, "Size": 2048}]))
        if "copyto" in argv: return FakeR("100%")
        return FakeR("")
    return run

class T(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        os.environ.pop("RCLONE_CONFIG", None)

    def test_add_network_and_cloud_redacted(self):
        r = bs.add_remote(self.td, "office-share", "smb",
                          {"host": "192.168.11.3", "user": "rasel", "pass": "secret1"},
                          runner=mock_runner([]))
        self.assertTrue(r["ok"]); self.assertNotIn("secret1", json.dumps(r))
        self.assertNotIn("OBSCURED", json.dumps(r))
        r2 = bs.add_remote(self.td, "my-drive", "drive", {"token": "TOKENXYZ"})
        self.assertTrue(r2["ok"]); self.assertNotIn("TOKENXYZ", json.dumps(r2))
        remotes = bs.list_remotes(self.td)
        self.assertEqual({x["category"] for x in remotes}, {"network", "cloud"})
        self.assertTrue(all(x["has_secret"] for x in remotes))
        conf = pathlib.Path(self.td, "rclone.conf").read_text()
        self.assertIn("OBSCURED", conf); self.assertNotIn("secret1", conf)

    def test_refusals(self):
        self.assertIn("error", bs.add_remote(self.td, "bad name!", "smb", {}))
        self.assertIn("error", bs.add_remote(self.td, "ok", "nope", {}))
        self.assertIn("error", bs.list_remote(self.td, "missing", "", runner=mock_runner([])))
        bs.add_remote(self.td, "share", "sftp", {"host": "h"})
        self.assertIn("..", bs.list_remote(self.td, "share", "../etc", runner=mock_runner([]))["error"])
        self.assertIn("error", bs.transfer_plan(self.td, "share", "a.txt", "", "download"))
        self.assertIn("error", bs.transfer_plan(self.td, "share", "a.txt", "/nope/x", "upload"))
        self.assertIn("error", bs.delete_remote(self.td, "missing"))

    def test_test_list_transfer_mock_rclone(self):
        bs.add_remote(self.td, "share", "webdav", {"url": "https://nas/dav", "user": "u"})
        calls = []
        t = bs.test_remote(self.td, "share", runner=mock_runner(calls))
        self.assertTrue(t["ok"]); self.assertEqual(t["folders"], ["backups"])
        lst = bs.list_remote(self.td, "share", "backups", runner=mock_runner(calls))
        self.assertEqual([i["name"] for i in lst["items"]], ["photos", "disk.img"])
        self.assertEqual(lst["items"][1]["rel"], "backups/disk.img")
        seen = []
        dest = str(pathlib.Path(self.td, "incoming"))
        tr = bs.transfer(self.td, "share", "backups/disk.img", dest, "download",
                         progress=lambda p, m: seen.append(p), runner=mock_runner(calls))
        self.assertTrue(tr["ok"]); self.assertEqual(seen[-1], 100)
        self.assertTrue(any("copyto" in " ".join(c) for c in calls))

    def test_save_upload_this_computer(self):
        data = b"hello kirra"
        r = bs.save_upload(str(pathlib.Path(self.td, "in")), "../evil.txt",
                           io.BytesIO(data), len(data))
        self.assertTrue(r["ok"]); self.assertEqual(r["name"], "evil.txt")
        self.assertEqual(pathlib.Path(r["path"]).read_bytes(), data)
        self.assertIn("error", bs.save_upload("", "a.txt", io.BytesIO(b"x"), 1))

    def test_page_browse_sources(self):
        for m in ["logged-in device drives", "this computer (browser)",
                  "showOpenFilePicker", "showDirectoryPicker", "webkitdirectory",
                  "network share (rclone)", "Kirra cloud share", "Connected Remotes",
                  "sec-browse-device", "sec-browse-this", "sec-browse-network",
                  "sec-browse-cloud", "cannot read raw disks"]:
            self.assertIn(m, app.PAGE)

    def test_boot_usb_wizard(self):
        for m in ["boot-step1","boot-step2","boot-step3","boot-step4","boot-step5",
                  "Detect USB","Select USB","Create KirraBoot","Add ISO",
                  "Boot menu preview","bootSelect","class=steps","bselected","bcreatebar","Waiting for USB selection","Type ERASE"]:
            self.assertIn(m, app.PAGE)

if __name__ == "__main__":
    unittest.main()
