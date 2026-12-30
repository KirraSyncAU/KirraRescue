import os, sys, tempfile, pathlib, unittest, json
os.environ.setdefault("KIRRARESCUE_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import app

def dev(name, tran, rota, size, model, serial, rm=False, hotplug=False, children=None, fstype=None):
    return {"name": name, "path": "/dev/" + name, "type": "disk", "size": size,
            "model": model, "serial": serial, "tran": tran, "rota": rota,
            "rm": rm, "hotplug": hotplug, "vendor": "", "fstype": fstype,
            "label": None, "mountpoints": [None], "children": children or []}

def part(name, size, fstype, label=None, mounts=None):
    return {"name": name, "path": "/dev/" + name, "type": "part", "size": size,
            "fstype": fstype, "label": label, "mountpoints": mounts or [None]}

FIXTURE = {"blockdevices": [
    dev("sda", "sata", True, 250_000_000_000, "WDC WD2500", "SATA-HDD-1",
        children=[part("sda1", 249_000_000_000, "ext4", "root", ["/"])]),
    dev("nvme0n1", "nvme", False, 1_000_000_000_000, "Samsung 990", "NVME-1",
        children=[part("nvme0n1p1", 999_000_000_000, "btrfs", "pool")]),
    dev("sdb", "usb", True, 2_000_000_000_000, "WD Elements", "USB-HDD-1", rm=True, hotplug=True,
        children=[part("sdb1", 2_000_000_000_000, "ntfs", "Backup")]),
    dev("sdc", "usb", False, 32_000_000_000, "SanDisk Ultra", "USB-FLASH-1", rm=True, hotplug=True,
        children=[part("sdc1", 32_000_000_000, "exfat", "USB", ["/media/usb"])]),
    dev("mmcblk0", "mmc", False, 64_000_000_000, "SD Card", "SD-1", rm=True,
        children=[part("mmcblk0p1", 64_000_000_000, "vfat", "BOOT")]),
    {"name": "loop0", "path": "/dev/loop0", "type": "loop", "size": 1_000_000_000,
     "model": None, "serial": None, "tran": None, "rota": False, "rm": False,
     "hotplug": False, "mountpoints": [None], "children": []},
]}

class DiskDetection(unittest.TestCase):
    def setUp(self):
        self.disks = app.parse_lsblk(FIXTURE)
        self.by = {d["name"]: d for d in self.disks}

    def test_all_real_disks_detected_loop_excluded(self):
        self.assertEqual(set(self.by), {"sda", "nvme0n1", "sdb", "sdc", "mmcblk0"})
        expert = app.parse_lsblk(FIXTURE, include_virtual=True)
        self.assertIn("loop0", {d["name"] for d in expert})

    def test_internal_sata_hdd_system(self):
        d = self.by["sda"]
        self.assertEqual((d["interface"], d["media"]), ("SATA", "HDD"))
        self.assertTrue(d["system"]); self.assertTrue(d["protected"])
        self.assertIn("system", d["protection"]); self.assertEqual(d["size_human"], "250 GB")

    def test_nvme_pool_protected(self):
        d = self.by["nvme0n1"]
        self.assertEqual((d["interface"], d["media"]), ("NVMe", "SSD"))
        self.assertTrue(d["pool"]); self.assertIn("Pool", d["badges"])

    def test_usb_hdd_removable_unmounted_clone_dest_allowed(self):
        d = self.by["sdb"]
        self.assertTrue(d["usb"]); self.assertTrue(d["removable"])
        self.assertIn("USB", d["badges"]); self.assertFalse(d["mounted"])
        self.assertEqual("", app.validate_clone("/dev/sda", "/dev/sdb", "ERASE", self.disks))

    def test_usb_flash_mounted_refused_as_dest(self):
        d = self.by["sdc"]
        self.assertTrue(d["usb"]); self.assertTrue(d["mounted"])
        self.assertIn("mounted", app.validate_clone("/dev/sda", "/dev/sdc", "ERASE", self.disks))

    def test_sd_card_detected(self):
        self.assertEqual(self.by["mmcblk0"]["interface"], "SD/MMC")

    def test_pool_and_unknown_dest_refused(self):
        self.assertIn("pool", app.validate_clone("/dev/sda", "/dev/nvme0n1", "ERASE", self.disks))
        self.assertIn("not detected", app.validate_clone("/dev/sda", "/dev/sdz", "ERASE", self.disks))

    def test_hotplug_diff_and_journal(self):
        app._KNOWN_DISKS = None
        base = [d for d in self.disks if d["name"] != "sdb"]
        app.check_hotplug(base)  # baseline, silent
        events = app.check_hotplug(self.disks)
        self.assertEqual([d["name"] for d in events["added"]], ["sdb"])
        log = app.read_journal()
        self.assertTrue(any("USB disk detected" in e["action"] and "USB-HDD-1" in e["detail"] for e in log))
        removed = app.check_hotplug(base)
        self.assertEqual([d["name"] for d in removed["removed"]], ["sdb"])

    def test_usb_smart_sat_fallback(self):
        calls = []
        def fake_run(argv, timeout=30):
            calls.append(argv)
            if "-d" in argv:
                return 0, json.dumps({"smart_status": {"passed": True},
                                      "temperature": {"current": 38}}), ""
            return 1, "", "Unknown USB bridge"
        r = app.smart_verdict("sdb", disks=self.disks, _run=fake_run)
        self.assertEqual(r["verdict"], "Good")
        self.assertTrue(any("SAT" in x for x in r["reasons"]))

    def test_usb_smart_bridge_unavailable_plain(self):
        r = app.smart_verdict("sdb", disks=self.disks, _run=lambda a, timeout=30: (1, "", "no"))
        self.assertEqual(r["verdict"], "Unknown")
        self.assertIn("SMART not available via this USB bridge", r["reasons"][0])

    def test_page_disk_ui(self):
        for s in ["Rescan disks", "Auto-refresh", "USB disk detected", "Surface scan",
                  "local tray mode", "Expert: show loop/ram"]:
            self.assertIn(s, app.PAGE)

if __name__ == "__main__":
    unittest.main()
