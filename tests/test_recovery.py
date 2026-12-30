import hashlib, io, json, os, pathlib, sys, tempfile, time, unittest, zipfile
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import recovery

def make_image(path):
    jpg = b"\xff\xd8\xff\xe0" + b"JFIF\x00" + b"A" * 500 + b"\xff\xd9"
    png = b"\x89PNG\r\n\x1a\n" + b"B" * 300 + b"IEND\xaeB`\x82"
    pdf = b"%PDF-1.4\n" + b"C" * 400 + b"\n%%EOF"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z: z.writestr("hello.txt", "KirraRescue recovery test")
    zdata = buf.getvalue()
    mp4 = (12).to_bytes(4, "big") + b"ftypisom" + (8).to_bytes(4, "big") + b"free"
    img = bytearray(b"\x00" * (2 << 20))
    # lost ext partition at 1 MiB: superblock magic at +1080
    img[(1 << 20) + 1080:(1 << 20) + 1082] = b"\x53\xef"
    img[(1 << 20) + 1024 + 120:(1 << 20) + 1024 + 128] = b"RESCUE\x00\x00"
    for off, blob in [(12345, jpg), (54321, png), (100001, pdf), (200003, zdata), (300007, mp4)]:
        img[off:off + len(blob)] = blob
    pathlib.Path(path).write_bytes(bytes(img))
    return {"jpg": jpg, "png": png, "pdf": pdf, "zip": zdata, "mp4": mp4}

class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.dir = pathlib.Path(self.tmp.name)
        self.img = self.dir / "raw.img"; self.blobs = make_image(self.img)
        self.before = hashlib.sha256(self.img.read_bytes()).hexdigest()
    def tearDown(self): self.tmp.cleanup()
    def run_scan(self, mode="carving", depth="deep"):
        s = recovery.Scan(str(self.img), mode, depth, None, self.dir / "data")
        s.start(); s.thread.join(30)
        self.assertEqual(s.status, "done", s.errors)
        return s

    def test_carve_finds_types_and_source_unchanged(self):
        s = self.run_scan()
        found = {x["ext"]: x for x in s.found}
        for ext in ("jpg", "png", "pdf", "zip", "mp4"):
            self.assertIn(ext, found)
            self.assertEqual(found[ext]["size"], len(self.blobs[ext]), ext)
            self.assertEqual(found[ext]["confidence"], "high", ext)
        self.assertEqual(hashlib.sha256(self.img.read_bytes()).hexdigest(), self.before)

    def test_recover_selected_hash_and_report(self):
        s = self.run_scan(); dest = self.dir / "recovered"
        report = s.recover(str(dest))
        self.assertEqual(report["recovered"], len(s.found))
        self.assertTrue(all(r["hash_ok"] for r in report["files"]))
        self.assertTrue((dest / "kirrarescue-recovery-report.txt").exists())
        jpg = next(dest.rglob("*.jpg")); self.assertEqual(jpg.read_bytes(), self.blobs["jpg"])

    def test_source_equals_dest_refused(self):
        s = self.run_scan()
        with self.assertRaises(ValueError):
            s.recover(str(self.img))
        self.assertTrue(recovery.validate_scan(str(self.img), str(self.img), self.dir / "data"))
        self.assertTrue(recovery.dest_on_source_disk(
            "/dev/sda", "/mnt/usb/recovered",
            mounts=[("/dev/sda1", "/mnt/usb"), ("/dev/sdb1", "/srv/pool")]))
        self.assertFalse(recovery.dest_on_source_disk(
            "/dev/sda", "/srv/pool/recovered",
            mounts=[("/dev/sda1", "/mnt/usb"), ("/dev/sdb1", "/srv/pool")]))

    def test_lost_partition_found_no_write(self):
        s = self.run_scan(mode="lost-partition")
        ext = [p for p in s.partitions if p["fstype"].startswith("ext")]
        self.assertTrue(ext); self.assertEqual(ext[0]["offset"], 1 << 20)
        self.assertEqual(ext[0]["label"], "RESCUE")
        self.assertEqual(hashlib.sha256(self.img.read_bytes()).hexdigest(), self.before)

    def test_session_save_load_resume(self):
        s = recovery.Scan(str(self.img), "carving", "deep", None, self.dir / "data")
        s.status = "paused"; s._pause.clear(); s.save()
        loaded = recovery.Scan.load(s.state_path(), self.dir / "data")
        self.assertEqual(loaded.id, s.id); self.assertEqual(loaded.status, "paused")
        loaded.resume(); loaded.thread.join(30)
        self.assertEqual(loaded.status, "done")
        self.assertGreaterEqual(len(loaded.found), 5)
        exported = loaded.export(); self.assertEqual(exported["found_count"], len(loaded.found))

    def test_pause_stop_flags_and_preview(self):
        s = self.run_scan()
        item, data = s.preview(s.found[0]["id"])
        self.assertTrue(data)
        s2 = recovery.Scan(str(self.img), "carving", "quick", ["jpg"], self.dir / "data")
        s2.start(); s2.stop(); s2.thread.join(30)
        self.assertIn(s2.status, ("stopped", "done"))

    def test_tool_status_plain(self):
        st = recovery.tool_status()
        self.assertTrue(st["builtin_carver"]); self.assertTrue(st["message"])

if __name__ == "__main__":
    unittest.main()
