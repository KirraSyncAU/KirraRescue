import hashlib, json, os, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import windows_engine as win

GB = 10**9
FIXTURE = {
 "disks": [
  {"Number": 0, "FriendlyName": "Samsung SSD 970", "SerialNumber": "S4EWNX0M",
   "Size": 250*GB, "BusType": "NVMe", "PartitionStyle": "GPT",
   "IsSystem": True, "IsBoot": True, "HealthStatus": "Healthy"},
  {"Number": 1, "FriendlyName": "WDC WD10EZEX", "SerialNumber": "WD-123",
   "Size": 1000*GB, "BusType": "SATA", "PartitionStyle": "GPT",
   "IsSystem": False, "IsBoot": False, "HealthStatus": "Healthy"},
  {"Number": 2, "FriendlyName": "SanDisk Ultra", "SerialNumber": "USB-9",
   "Size": 64*GB, "BusType": "USB", "PartitionStyle": "MBR",
   "IsSystem": False, "IsBoot": False, "HealthStatus": "Healthy"}],
 "physical": [
  {"DeviceId": "0", "MediaType": "SSD", "BusType": "NVMe"},
  {"DeviceId": "1", "MediaType": "HDD", "BusType": "SATA", "SpindleSpeed": 7200},
  {"DeviceId": "2", "MediaType": "Unspecified", "BusType": "USB"}],
 "partitions": [
  {"DiskNumber": 0, "PartitionNumber": 1, "DriveLetter": "", "Size": 100*10**6,
   "Type": "System", "IsSystem": True},
  {"DiskNumber": 0, "PartitionNumber": 3, "DriveLetter": "C", "Size": 249*GB,
   "Type": "Basic", "IsBoot": True},
  {"DiskNumber": 1, "PartitionNumber": 1, "DriveLetter": "D", "Size": 1000*GB, "Type": "Basic"},
  {"DiskNumber": 2, "PartitionNumber": 1, "DriveLetter": "E", "Size": 64*GB, "Type": "Basic"}],
 "volumes": [
  {"DriveLetter": "C", "FileSystem": "NTFS", "FileSystemLabel": "Windows", "Size": 249*GB},
  {"DriveLetter": "D", "FileSystem": "NTFS", "FileSystemLabel": "Data", "Size": 1000*GB},
  {"DriveLetter": "E", "FileSystem": "exFAT", "FileSystemLabel": "USB", "Size": 64*GB}],
 "bitlocker": [{"MountPoint": "C:", "ProtectionStatus": "On", "VolumeStatus": "FullyEncrypted"}]}

class WindowsDiskTests(unittest.TestCase):
    def setUp(self): self.disks = win.parse_windows_disks(FIXTURE)
    def test_parse_internal_nvme_sata_usb(self):
        self.assertEqual([d["name"] for d in self.disks], ["Disk0", "Disk1", "Disk2"])
        nvme, sata, usb = self.disks
        self.assertEqual(nvme["path"], r"\\.\PhysicalDrive0")
        self.assertTrue(nvme["system"]); self.assertIn("System", nvme["badges"])
        self.assertEqual(nvme["media"], "SSD"); self.assertEqual(nvme["interface"], "NVMe")
        self.assertEqual(sata["media"], "HDD"); self.assertTrue(sata["rotational"])
        self.assertTrue(usb["usb"]); self.assertIn("USB", usb["badges"])
        self.assertEqual(usb["partitions"][0]["fstype"], "exFAT")
        self.assertEqual(usb["partitions"][0]["mountpoints"], ["E:\\"])
        self.assertEqual(nvme["partitions"][1]["bitlocker"], "On")
    def test_wmi_fallback(self):
        disks = win.parse_wmi_disks({"disks": [
            {"Index": 0, "Model": "Old HDD", "SerialNumber": "X1", "Size": 500*GB,
             "InterfaceType": "IDE", "MediaType": "Fixed hard disk media"}],
            "partitions": [{"DiskIndex": 0, "Index": 1, "Size": 500*GB,
                            "Type": "NTFS", "BootPartition": True}]})
        self.assertTrue(disks[0]["system"])
    def test_smart_verdicts(self):
        ok = win.parse_windows_smart({"counters": [
            {"DeviceId": "0", "Temperature": 41, "Wear": 12, "PowerOnHours": 5000}]}, 0)
        self.assertEqual(ok["verdict"], "Good")
        bad = win.parse_windows_smart({"counters": [
            {"DeviceId": "2", "Temperature": 65, "Wear": 90,
             "ReadErrorsUncorrected": 3}],
            "predict": [{"PredictFailure": True}]}, 2)
        self.assertEqual(bad["verdict"], "Bad")
        unknown = win.parse_windows_smart({"counters": []}, 2)
        self.assertEqual(unknown["verdict"], "Unknown")
        self.assertIn("USB", unknown["reasons"][0])
    def test_clone_safety_250_to_1tb(self):
        sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
        os.environ.setdefault("KIRRARESCUE_DATA", tempfile.mkdtemp())
        import app
        src, big, usb = (d["path"] for d in self.disks)
        # mounted destinations refused; unmounted 1TB allowed
        self.assertIn("mounted", app.validate_clone(src, big, "ERASE", self.disks))
        unmounted = [dict(d) for d in self.disks]
        unmounted[1] = {**unmounted[1], "mounted": False, "mountpoints": []}
        self.assertEqual(app.validate_clone(src, big, "ERASE", unmounted), "")
        self.assertIn("ERASE", app.validate_clone(src, big, "", unmounted))
        self.assertIn("same", app.validate_clone(src, src, "ERASE", unmounted))
        self.assertIn("system", app.validate_clone(big, src, "ERASE", unmounted))
        self.assertIn("smaller", app.validate_clone(big, usb, "ERASE",
                      [{**d, "mounted": False} for d in self.disks]))
    def test_vss_and_expand_plan_dry_run(self):
        steps = win.vss_plan(["C:\\"])
        cmds = [s.get("argv") for s in steps]
        self.assertIn(["vssadmin", "create", "shadow", "/for=C:"], cmds)
        self.assertIn(["manage-bde", "-status"], cmds)
        parsed = win.parse_vss_output(
            "Shadow Copy ID: {11111111-2222-3333-4444-555555555555}\n"
            r"Shadow Copy Volume: \\?\GLOBALROOT\Device\HarddiskVolumeShadowCopy1")
        self.assertTrue(parsed["shadow_id"].startswith("{1111"))
        expand = win.expand_plan(1, 3)
        self.assertTrue(any("Resize-Partition" in s.get("powershell", "") for s in expand))
        self.assertTrue(any(s.get("argv", [None])[0] == "bcdboot" for s in expand))
    def test_partition_plans_and_refusals(self):
        create = win.partition_plan("create", {"disk_number": 2, "filesystem": "exFAT",
                                               "label": "ISOS"}, self.disks)
        self.assertIn("New-Partition", create["steps"][0]["powershell"])
        self.assertIn("ERASE", win.partition_plan("format",
                      {"disk_number": 2, "drive_letter": "E"}, self.disks)["error"])
        self.assertIn("system", win.partition_plan("delete",
                      {"disk_number": 0, "partition_number": 3}, self.disks, "ERASE")["error"])
        self.assertIn("not supported", win.partition_plan("move",
                      {"disk_number": 2}, self.disks)["error"])
        resize = win.partition_plan("resize", {"disk_number": 1, "partition_number": 1,
                                               "size_bytes": 500*GB}, self.disks)
        self.assertIn("Resize-Partition", resize["steps"][0]["powershell"])
    def test_wipe_trim_benchmark_surface(self):
        self.assertIn("ERASE", win.wipe_plan(self.disks[2])["error"])
        self.assertIn("system", win.wipe_plan(self.disks[0], "ERASE")["error"])
        self.assertIn("mounted", win.wipe_plan(self.disks[2], "ERASE")["error"])
        plan = win.wipe_plan({**self.disks[2], "mounted": False}, "ERASE")
        self.assertEqual(plan["certificate"]["serial"], "USB-9")
        self.assertIn("Optimize-Volume", win.trim_plan("e")["powershell"])
        self.assertIn("error", win.trim_plan("EE"))
        with tempfile.TemporaryDirectory() as td:
            f = pathlib.Path(td) / "disk.img"; f.write_bytes(b"A" * (2 << 20))
            bench = win.benchmark(str(f), sample_bytes=1 << 20)
            self.assertGreater(bench["mb_per_s"], 0)
            scan = win.surface_scan(str(f))
            self.assertEqual(scan["bytes_read"], 2 << 20); self.assertEqual(scan["bad_areas"], [])
            dest = pathlib.Path(td) / "clone.img"
            n = win.copy_raw(str(f), str(dest))
            self.assertEqual(n, 2 << 20)
            self.assertEqual(hashlib.sha256(dest.read_bytes()).hexdigest(),
                             hashlib.sha256(f.read_bytes()).hexdigest())
    def test_recovery_dest_same_disk_refused(self):
        err = win.validate_recovery_dest(r"\\.\PhysicalDrive0", r"C:\recovered", self.disks)
        self.assertIn("different disk", err)
        self.assertEqual(win.validate_recovery_dest(
            r"\\.\PhysicalDrive0", r"E:\recovered", self.disks), "")
    def test_nas_only_plain(self):
        cap = win.capabilities()
        feats = " ".join(x["feature"] for x in cap["nas_or_boot_iso_only"])
        self.assertIn("ZFS", feats); self.assertIn("GRUB", feats)

if __name__ == "__main__":
    unittest.main()
