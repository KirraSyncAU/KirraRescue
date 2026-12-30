import hashlib, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import boot_usb as boot

GB = 10**9
USB = {"path": "/dev/sdb", "number": 2, "usb": True, "removable": True,
       "system": False, "pool": False, "model": "SanDisk Ultra",
       "serial": "USB-9", "size_bytes": 64*GB, "size_human": "64 GB"}
INTERNAL = {**USB, "path": "/dev/sda", "usb": False, "removable": False}

class BootUsbTests(unittest.TestCase):
    def test_target_safety(self):
        self.assertEqual(boot.validate_boot_target(USB, "ERASE", "USB-9"), "")
        self.assertIn("internal", boot.validate_boot_target(INTERNAL, "ERASE", "USB-9"))
        self.assertIn("system", boot.validate_boot_target(
            {**USB, "system": True}, "ERASE", "USB-9"))
        self.assertIn("pool", boot.validate_boot_target(
            {**USB, "pool": True}, "ERASE", "USB-9"))
        self.assertIn("ERASE", boot.validate_boot_target(USB, "", "USB-9"))
        self.assertIn("serial", boot.validate_boot_target(USB, "ERASE", "WRONG"))
        self.assertIn("4 GB", boot.validate_boot_target(
            {**USB, "size_bytes": 1*GB}, "ERASE", "USB-9"))
    def test_layout_plan(self):
        plan = boot.layout_plan(USB)
        self.assertEqual(plan["partitions"][0]["filesystem"], "FAT32")
        self.assertEqual(plan["partitions"][1]["filesystem"], "exFAT")
        self.assertTrue(any("grub-install" in c[0] for c in plan["linux_commands"]))
        self.assertIn("convert gpt", plan["windows_plan"][1]["diskpart_script"])
        self.assertIn("BIOS", plan["windows_plan"][1]["note"])
    def test_iso_library_add_verify_delete(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "usb"; src = pathlib.Path(td) / "kirrarescue-0.2.0-amd64.iso"
            src.write_bytes(b"ISO-DATA" * 1000)
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            added = boot.add_iso(root, src, digest)
            self.assertEqual(added["kind"], "KirraRescue")
            self.assertEqual(boot.list_isos(root)[0]["name"], src.name)
            self.assertTrue(boot.verify_iso(added["path"], digest)["ok"])
            with self.assertRaises(ValueError):
                boot.add_iso(root, src)  # duplicate
            bad = pathlib.Path(td) / "ubuntu.iso"; bad.write_bytes(b"x")
            with self.assertRaises(ValueError):
                boot.add_iso(root, bad, "0" * 64)  # checksum mismatch removed
            self.assertEqual([i["name"] for i in boot.list_isos(root)], [src.name])
            self.assertEqual(boot.delete_iso(root, src.name)["deleted"], src.name)
            self.assertEqual(boot.list_isos(root), [])
    def test_grub_menu_generation(self):
        cfg = boot.grub_cfg([{"name": "kirrarescue-0.2.0-amd64.iso"},
                             {"name": "ubuntu-24.04.iso"},
                             {"name": "windows11.iso"}])
        self.assertIn("loopback loop $isofile", cfg)
        self.assertIn("casper/vmlinuz", cfg)
        self.assertIn("wimboot", cfg)  # honest Windows note
        self.assertIn("KirraBoot", cfg)
    def test_update_preserves_isos_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "usb"
            src = pathlib.Path(td) / "debian.iso"; src.write_bytes(b"D" * 5000)
            boot.add_iso(root, src)
            before = boot.sha256_file(root / "ISO" / "debian.iso")
            r = boot.update_boot_files(root, root)
            self.assertEqual(r["preserved_isos"], 1)
            self.assertEqual(boot.sha256_file(root / "ISO" / "debian.iso"), before)
            cfg = (root / "boot" / "grub" / "grub.cfg").read_text()
            self.assertIn("debian.iso", cfg)
            p = boot.create_persistence(root, "debian.iso", 1024)
            self.assertEqual(pathlib.Path(p["path"]).stat().st_size, 1024 << 20)
    def test_secure_boot_honest(self):
        msg = boot.secure_boot_status()["message"]
        self.assertIn("not Microsoft-signed", msg)
        self.assertIn("disable Secure Boot", msg)

if __name__ == "__main__":
    unittest.main()

class DragDropTests(unittest.TestCase):
    def test_iso_folder_readme_created_by_default(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "usb"
            r = boot.ensure_iso_folder(root)
            self.assertTrue((root / "ISO").is_dir())
            readme = (root / "README.txt").read_text()
            self.assertIn("Drag and drop", readme)
            self.assertIn("ISO folder", readme)
            self.assertIn("Do not format", readme)
            self.assertTrue((root / "ISO" / "README.txt").exists())
            # idempotent, user ISO preserved
            (root / "ISO" / "keep.iso").write_bytes(b"K")
            boot.ensure_iso_folder(root)
            self.assertTrue((root / "ISO" / "keep.iso").exists())

    def test_scan_subfolders_spaces_and_persistence_sidecars(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "usb"
            boot.ensure_iso_folder(root)
            (root / "ISO" / "Linux").mkdir()
            (root / "ISO" / "Linux" / "Ubuntu 24.04 LTS.iso").write_bytes(b"U" * 100)
            (root / "ISO" / "kirrarescue.iso").write_bytes(b"K" * 100)
            (root / "ISO" / "Linux" / "Ubuntu 24.04 LTS.dat").write_bytes(b"P")
            (root / "ISO" / "notes.txt").write_text("ignore me")
            isos = boot.list_isos(root)
            self.assertEqual([i["rel"] for i in isos],
                             ["ISO/kirrarescue.iso", "ISO/Linux/Ubuntu 24.04 LTS.iso"])
            ubuntu = isos[1]
            self.assertEqual(ubuntu["persistence"]["name"], "Ubuntu 24.04 LTS.dat")
            cfg = boot.grub_cfg(isos)
            self.assertIn("/ISO/Linux/Ubuntu 24.04 LTS.iso", cfg)  # spaces preserved
            self.assertIn("for isofile in /ISO/*.iso", cfg)        # boot-time scan
            self.assertIn("/ISO/*/*.iso", cfg)                      # subfolders
            self.assertIn('menuentry "Boot ISO: $isofile" "$isofile"', cfg)

    def test_legacy_isos_folder_still_read(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "usb"
            (root / "isos").mkdir(parents=True)
            (root / "isos" / "old.iso").write_bytes(b"O")
            self.assertEqual([i["rel"] for i in boot.list_isos(root)], ["isos/old.iso"])

    def test_upload_stream_and_free_space(self):
        import io
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "usb"
            data = b"ISO-UPLOAD" * 500
            r = boot.save_uploaded_iso(root, "My Linux.iso", io.BytesIO(data), len(data))
            self.assertEqual(r["rel"], "ISO/My Linux.iso")
            self.assertEqual(r["sha256"], hashlib.sha256(data).hexdigest())
            self.assertGreater(boot.free_space(root)["free_bytes"], 0)
            with self.assertRaises(ValueError):
                boot.save_uploaded_iso(root, "My Linux.iso", io.BytesIO(data), len(data))
            with self.assertRaises(ValueError):
                boot.save_uploaded_iso(root, "evil.exe", io.BytesIO(b"x"), 1)

    def test_detect_and_sync_preserves_isos(self):
        with tempfile.TemporaryDirectory() as td:
            data = pathlib.Path(td) / "data"; bootr = pathlib.Path(td) / "boot"
            boot.ensure_iso_folder(data)
            (data / "ISO" / "debian.iso").write_bytes(b"D" * 100)
            disks = [{"path": "/dev/sdb", "model": "SanDisk", "serial": "USB-9",
                      "partitions": [
                          {"label": "KIRRA_BOOT", "mountpoints": [str(bootr)]},
                          {"label": "KIRRA_ISOS", "mountpoints": [str(data)]}]}]
            found = boot.detect_kirraboot(disks)
            self.assertEqual(len(found), 1)
            self.assertTrue(found[0]["boot_mounted"])
            before = boot.sha256_file(data / "ISO" / "debian.iso")
            r = boot.sync_kirraboot(found[0]["boot_root"], found[0]["data_root"])
            self.assertIn("KirraBoot USB detected: 1 ISO", r["message"])
            self.assertEqual(boot.sha256_file(data / "ISO" / "debian.iso"), before)
            cfg = (bootr / "boot" / "grub" / "grub.cfg").read_text()
            self.assertIn("for isofile in", cfg)
            self.assertIn("debian.iso", cfg)

    def test_apply_linux_mocked_commands_verified(self):
        with tempfile.TemporaryDirectory() as td:
            bootr = pathlib.Path(td) / "boot"; datar = pathlib.Path(td) / "data"
            calls = []
            def runner(argv):
                calls.append(argv)
                return (0, "", "")
            progress = []
            r = boot.apply_create_linux(USB, "ERASE", "USB-9", runner=runner,
                                        progress=lambda p, l: progress.append(p),
                                        boot_mount=str(bootr), data_mount=str(datar))
            self.assertEqual(r["status"], "created")
            self.assertTrue(r["verified"]["ok"])
            self.assertTrue(r["verified"]["iso_folder"])
            self.assertTrue(r["verified"]["auto_discovery"])
            self.assertTrue((datar / "ISO").is_dir())
            self.assertIn("Drag and drop", (datar / "README.txt").read_text())
            flat = [" ".join(c) for c in calls]
            self.assertTrue(any("mklabel gpt" in c for c in flat))
            self.assertTrue(any("mkfs.exfat" in c and "/dev/sdb2" in c for c in flat))
            self.assertTrue(any("grub-install" in c and "x86_64-efi" in c for c in flat))
            self.assertTrue(any("i386-pc" in c for c in flat))
            self.assertEqual(progress[-1], 100)
            with self.assertRaises(ValueError):  # internal refused, no commands run
                boot.apply_create_linux(INTERNAL, "ERASE", "USB-9", runner=runner)

    def test_apply_linux_failure_not_claimed(self):
        with tempfile.TemporaryDirectory() as td:
            def runner(argv):
                return (1, "", "parted exploded") if "mklabel" in argv else (0, "", "")
            with self.assertRaises(RuntimeError) as cm:
                boot.apply_create_linux(USB, "ERASE", "USB-9", runner=runner,
                                        boot_mount=td + "/b", data_mount=td + "/d")
            self.assertIn("Failed at", str(cm.exception))

    def test_apply_windows_mocked_partial_without_efi(self):
        with tempfile.TemporaryDirectory() as td:
            bootr = pathlib.Path(td) / "S"; datar = pathlib.Path(td) / "T"
            calls = []
            def runner(argv):
                calls.append(argv); return (0, "", "")
            r = boot.apply_create_windows(USB, "ERASE", "USB-9", runner=runner,
                                          boot_root=str(bootr), data_root=str(datar))
            self.assertEqual(r["status"], "partial")  # no BOOTX64.EFI, honest
            self.assertIn("Not claimed bootable", r["message"])
            self.assertTrue((datar / "ISO").is_dir())
            self.assertTrue(any("Clear-Disk" in " ".join(c) for c in calls))
            self.assertTrue(any("diskpart" in c[0] for c in calls))
            # with grub bundle containing BOOTX64.EFI -> created
            bundle = pathlib.Path(td) / "bundle"
            (bundle / "EFI" / "BOOT").mkdir(parents=True)
            (bundle / "EFI" / "BOOT" / "BOOTX64.EFI").write_bytes(b"EFI")
            r2 = boot.apply_create_windows(USB, "ERASE", "USB-9", runner=runner,
                                           boot_root=str(bootr), data_root=str(datar),
                                           grub_bundle=str(bundle))
            self.assertEqual(r2["status"], "created")
            self.assertTrue(r2["verified"]["efi_boot_file"])

    def test_partition_path_suffix(self):
        self.assertEqual(boot.partition_path("/dev/sdb", 2), "/dev/sdb2")
        self.assertEqual(boot.partition_path("/dev/mmcblk0", 2), "/dev/mmcblk0p2")
        self.assertEqual(boot.partition_path("/dev/nvme0n1", 1), "/dev/nvme0n1p1")
