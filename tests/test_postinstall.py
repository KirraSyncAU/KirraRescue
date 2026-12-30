import pathlib, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import postinstall as post

class PostInstall(unittest.TestCase):
    def test_parsers_and_protected(self):
        wing = "Name  Id  Version\n----  --  -------\nVLC  VideoLAN.VLC  3.0\nMicrosoft Edge  Microsoft.Edge  1\n"
        apps = post.parse_winget_list(wing)
        self.assertEqual(len(apps), 2)
        reg = post.parse_registry_uninstall([{"DisplayName": "Steam", "PSChildName": "{x}"},
                                             {"DisplayName": "Hidden", "SystemComponent": 1}])
        self.assertEqual([a["name"] for a in reg], ["Steam"])
        self.assertTrue(post.is_protected("Microsoft.WindowsStore"))
        self.assertEqual(post.categorise("Steam"), "games")

    def test_policy_install_patch_uninstall_refused(self):
        pol = post.build_policy({
            "install": [{"id": "Microsoft.PowerToys", "name": "PowerToys"}],
            "patch_apps": True,
            "uninstall": [{"name": "Candy Crush", "id": "king.Candy", "source": "winget"},
                          {"name": "Microsoft.WindowsStore", "id": "x", "source": "appx"}],
            "intune": "hash", "source": "kirrawatch-policy"})
        self.assertEqual(pol["kind"], "kirra-postinstall")
        self.assertIn("Microsoft.WindowsStore", pol["refused_protected"])
        scr = post.script(pol)
        for needle in ("Checkpoint-Computer", "winget install --id 'Microsoft.PowerToys'",
                       "winget upgrade --all", "winget uninstall --id 'king.Candy'",
                       "REFUSED protected app: Microsoft.WindowsStore",
                       "Get-WindowsAutopilotInfo", "KIRRA-PROGRESS 100",
                       "Start-Transcript"):
            self.assertIn(needle, scr)

    def test_invalid_winget_id_refused(self):
        lines = post.install_lines([{"id": "bad;rm", "name": "Bad"}])
        self.assertIn("REFUSED invalid winget id", lines[0])

    def test_catalogue_and_packaging(self):
        cat = post.catalogue()
        self.assertTrue(cat["allowed_apps"])
        self.assertIn("kirra-postinstall", cat["kirrawatch"])
        for rel in ("desktop/windows-installer/KirraRescue.wxs",
                    "desktop/windows-installer/KirraRescue.iss",
                    "desktop/windows-installer/Build-Portable.ps1",
                    "portable_package.py", "desktop/linux/build-deb.sh"):
            self.assertIn("postinstall.py", (ROOT / rel).read_text(), rel)
        app = (ROOT / "app.py").read_text()
        for needle in ("sec-post-install", "sec-post-uninstall", "postpatch",
                       "/api/postinstall/apps"):
            self.assertIn(needle, app)

if __name__ == "__main__":
    unittest.main()

class PatchApps(unittest.TestCase):
    def test_parse_upgrade_list_pick(self):
        txt = ("Name  Id  Version  Available  Source\n"
               "----  --  -------  ---------  ------\n"
               "VLC  VideoLAN.VLC  3.0.20  3.0.21  winget\n"
               "Chrome  Google.Chrome  130.0  131.0  winget\n"
               "2 upgrades available.\n")
        apps = post.parse_winget_upgrade(txt)
        self.assertEqual([(a["id"], a["available"]) for a in apps],
                         [("VideoLAN.VLC", "3.0.21"), ("Google.Chrome", "131.0")])

    def test_patch_pick_schedule_report_script(self):
        pol = post.build_policy({
            "patch_pick": [{"id": "VideoLAN.VLC", "name": "VLC"}],
            "patch_schedule": {"enabled": True, "frequency": "daily", "time": "02:30"}})
        self.assertIn("Patch 1 picked", pol["summary"])
        self.assertIn("Schedule patching daily", pol["summary"])
        scr = post.script(pol)
        for needle in ("winget upgrade --id 'VideoLAN.VLC'",
                       "KIRRA-PATCH-REPORT", "patch-report.json",
                       "Register-ScheduledTask -TaskName 'KirraRescue-PatchApps'",
                       "-Daily -At 02:30"):
            self.assertIn(needle, scr)

    def test_patch_ui_markers(self):
        app = (ROOT / "app.py").read_text()
        for needle in ("sec-post-patch", "postpatchpick", "postsched",
                       "/api/postinstall/patchable", "Patch applications"):
            self.assertIn(needle, app)
