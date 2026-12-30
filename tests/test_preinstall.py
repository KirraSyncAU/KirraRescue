import pathlib
import os, pathlib, sys, tempfile, unittest
os.environ.setdefault("KIRRADEPLOY_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import preinstall as pre

HP = {"manufacturer": "HP", "model": "EliteBook 840 G8", "serial": "5DXXXXXX"}
DELL = {"manufacturer": "Dell Inc.", "model": "Latitude 5440", "serial": "ABC1234"}
LENOVO = {"manufacturer": "LENOVO", "model": "ThinkPad T14", "serial": "PF-1234567890LONG"}

class NamingTests(unittest.TestCase):
    def test_brand_serial_default(self):
        self.assertEqual(pre.computer_name(HP), "HP-5DXXXXXX")
        self.assertEqual(pre.computer_name(DELL), "DELL-ABC1234")
    def test_sanitise_truncate_keeps_tail(self):
        n = pre.computer_name(LENOVO)
        self.assertLessEqual(len(n), 15); self.assertTrue(n.startswith("LENOVO-"))
        self.assertTrue(n.endswith("LONG"))
        self.assertEqual(pre.sanitise_name("hp 5d_xx!"), "HP-5D-XX")
    def test_formats(self):
        self.assertTrue(pre.computer_name(HP, "brand-model-serial").startswith("HP-ELITE"))
        self.assertEqual(pre.computer_name(HP, "prefix-serial", prefix="SYD"), "SYD-5DXXXXXX")
        self.assertEqual(pre.computer_name(HP, "manual", manual="reception-01"), "RECEPTION-01")
    def test_parse_fixtures(self):
        d = pre.parse_wmi({"computer_system": {"Manufacturer": "HP", "Model": "EliteBook"},
                           "bios": {"SerialNumber": "5DXXXXXX"}, "tpm": {"IsEnabled_InitialValue": True},
                           "nics": [{"MACAddress": "AA:BB:CC:DD:EE:FF"}]})
        self.assertEqual(pre.computer_name(d), "HP-5DXXXXXX"); self.assertTrue(d["tpm"])
        d2 = pre.parse_dmidecode("System Information\n\tManufacturer: Dell Inc.\n\tProduct Name: Latitude 5440\n\tSerial Number: ABC1234\n")
        self.assertEqual(pre.computer_name(d2), "DELL-ABC1234")
        d3 = pre.parse_sys_dmi({"sys_vendor": "LENOVO", "product_name": "ThinkPad", "product_serial": "PF123"})
        self.assertEqual(pre.computer_name(d3), "LENOVO-PF123")

class AgentAppsTests(unittest.TestCase):
    def test_brand_agents(self):
        self.assertIn("HP Support Assistant", pre.brand_agent("HP")["name"])
        self.assertTrue(pre.brand_agent("DELL")["available"])
        self.assertIn("Lenovo", pre.brand_agent("LENOVO")["name"])
        unknown = pre.brand_agent("ACME")
        self.assertFalse(unknown["available"]); self.assertIn("continues", unknown["message"])
    def test_default_apps_and_packs(self):
        ids = pre.default_apps()
        for needle in ("Microsoft.PowerToys", "Notepad++.Notepad++",
                       "Microsoft.PCManager", "kirra.photo-viewer"):
            self.assertIn(needle, ids)
        resolved = [a["id"] for a in pre.resolve_apps(None, ["it", "browser"])]
        self.assertIn("PuTTY.PuTTY", resolved); self.assertIn("Google.Chrome", resolved)
        self.assertEqual(len(resolved), len(set(resolved)))

class IntuneChecklistTests(unittest.TestCase):
    def test_hash_csv_format(self):
        csv_text = pre.hash_csv("5DXXXXXX", "", "HASHDATA", "KirraDeploy")
        lines = csv_text.strip().splitlines()
        self.assertEqual(lines[0], "Device Serial Number,Windows Product ID,Hardware Hash,Group Tag")
        self.assertEqual(lines[1], "5DXXXXXX,,HASHDATA,KirraDeploy")
        with self.assertRaises(ValueError): pre.hash_csv("")
    def test_checklist_skip_intune(self):
        cl = pre.build_checklist({"device": HP, "intune": "skip"})
        self.assertEqual(cl["computer_name"], "HP-5DXXXXXX")
        self.assertTrue(cl["brand_agent"]["enabled"])
        self.assertTrue(any("SKIP" in s for s in cl["summary"]))
        script = pre.first_boot_script(cl)
        for needle in ("HP-5DXXXXXX", "HP.HPSupportAssistant", "Microsoft.PowerToys",
                       "Notepad++.Notepad++", "Microsoft.PCManager", "Photo Viewer",
                       "winget install", "Rename-Computer"):
            self.assertIn(needle, script)
    def test_checklist_add_intune_and_agent_off(self):
        cl = pre.build_checklist({"device": DELL, "intune": "add", "brand_agent": False,
                                  "apps": [], "packs": ["dev"]})
        self.assertEqual(cl["intune"]["choice"], "add")
        self.assertFalse(cl["brand_agent"]["enabled"])
        self.assertIn("Git.Git", cl["apps"])
        self.assertNotIn("Dell.SupportAssist", pre.first_boot_script(cl))
    def test_oem_profile_integration(self):
        oem = unittest.importorskip('oem') if False else None
        try:
            import oem
        except ImportError:
            self.skipTest('OEM module lives in KirraDeploy')
        p, err = oem.oem_validate_profile({"name": "Checklist OEM",
                                           "preinstall": {"device": HP, "intune": "skip"}})
        self.assertIsNone(err)
        self.assertEqual(p["computer_name"], "HP-5DXXXXXX")
        au = oem.oem_autounattend(p)
        self.assertIn("HP-5DXXXXXX", au)
        script = oem.oem_first_logon_script(p)
        self.assertIn("Microsoft.PowerToys", script)
        self.assertIn("HP.HPSupportAssistant", script)

    def test_boot_bundle_autounattend_export(self):
        import tempfile, os
        cl = pre.build_checklist({"device": HP, "intune": "skip"})
        b = pre.boot_bundle(cl, "/ISO/Win11.iso", hardware_hash="HASHX")
        self.assertIn("HP-5DXXXXXX", b["files"]["autounattend.xml"])
        self.assertIn("Microsoft.PowerToys", b["files"]["KirraPreInstall/first-boot.ps1"])
        self.assertIn("AutopilotHWID.csv", str(b["files"].keys()))
        self.assertIn("wimboot", b["launch"]["pxe_wimboot"])
        self.assertIn("Secure Boot", " ".join(b["guide"]))
        with tempfile.TemporaryDirectory() as d:
            iso_dir = pathlib.Path(d) / "ISO"; iso_dir.mkdir()
            (iso_dir / "Win11.iso").write_bytes(b"x")
            self.assertEqual(pre.find_windows_isos([d])[0]["name"], "Win11.iso")
            written = pre.export_bundle(b, d)
            self.assertTrue((pathlib.Path(d) / "autounattend.xml").exists())
            self.assertTrue(any(w.endswith("preinstall-profile.json") for w in written))
        self.assertEqual(pre.sync_payload(cl)["source"], "boot-iso")

    def test_intune_timing_flow_and_graph_push(self):
        self.assertEqual(pre.intune_flow_state("skip")["step"], "start-installation")
        self.assertEqual(pre.intune_flow_state("add")["step"], "connect")
        self.assertEqual(pre.intune_flow_state("add", True, True)["step"], "waiting-sync-profile")
        ready = pre.intune_flow_state("add", True, True, True, True)
        self.assertTrue(ready["ready"]); self.assertIn("OOBE", ready["message"])
        self.assertIn("Cannot enrol before installation", " ".join(pre.INTUNE_TIMING))
        push = pre.graph_push_hash_payload("5DXXXXXX", "HASH", "KirraDeploy")
        self.assertEqual(push["body"]["serialNumber"], "5DXXXXXX")
        self.assertFalse(pre.graph_device_code_request()["ok"])

if __name__ == "__main__":
    unittest.main()
