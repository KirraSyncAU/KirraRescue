import gzip, hashlib, json, pathlib, struct, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import image_restore as ir

def mbr_image(size=2 << 20):
    data = bytearray(size)
    # partition 1: type 0x83, LBA 2048, 2048 sectors; NTFS sig at offset
    e = bytearray(16); e[0] = 0x80; e[4] = 0x83
    struct.pack_into("<II", e, 8, 2048, 2048)
    data[446:462] = e; data[510:512] = b"\x55\xaa"
    data[2048*512+3:2048*512+11] = b"NTFS    "
    return bytes(data)

class ImageRestoreTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(); self.dir = pathlib.Path(self.td.name)
    def tearDown(self): self.td.cleanup()

    def test_raw_inspect_partitions(self):
        p = self.dir / "disk.img"; p.write_bytes(mbr_image())
        info = ir.inspect_image(str(p))
        self.assertEqual(info["format"], "raw")
        self.assertEqual(info["partitions"][0]["filesystem"], "NTFS")
        self.assertTrue(info["partitions"][0]["bootable"])

    def test_gzip_and_split(self):
        p = self.dir / "disk.img.gz"
        with gzip.open(p, "wb") as f: f.write(mbr_image())
        info = ir.inspect_image(str(p))
        self.assertEqual((info["format"], info["compression"]), ("raw", "gzip"))
        raw = mbr_image()
        (self.dir / "s.img.001").write_bytes(raw[:len(raw)//2])
        (self.dir / "s.img.002").write_bytes(raw[len(raw)//2:])
        info = ir.inspect_image(str(self.dir / "s.img.001"))
        self.assertEqual(len(info["split_parts"]), 2)
        self.assertEqual(info["partitions"][0]["filesystem"], "NTFS")

    def test_format_magic(self):
        q = self.dir / "a.qcow2"; q.write_bytes(b"QFI\xfb" + struct.pack(">I", 3) + b"\x00"*16 + struct.pack(">Q", 10 << 30))
        info = ir.inspect_image(str(q))
        self.assertEqual(info["format"], "qcow2"); self.assertEqual(info["virtual_size_bytes"], 10 << 30)
        v = self.dir / "a.vhd"; foot = bytearray(512); foot[:8] = b"conectix"
        struct.pack_into(">Q", foot, 40, 20 << 30); v.write_bytes(b"\x00"*512 + bytes(foot))
        info = ir.inspect_image(str(v))
        self.assertEqual(info["format"], "vhd"); self.assertEqual(info["virtual_size_bytes"], 20 << 30)
        w = self.dir / "install.wim"; w.write_bytes(b"MSWIM\x00\x00\x00" + b"\x00"*100)
        self.assertEqual(ir.inspect_image(str(w))["format"], "wim")
        for ext in ("vhdx", "vmdk", "vdi", "esd", "iso"):
            f = self.dir / f"x.{ext}"; f.write_bytes(b"\x00"*2048)
            self.assertEqual(ir.detect_format(str(f))["format"], ext)

    def test_restore_refusals(self):
        p = self.dir / "disk.img"; p.write_bytes(mbr_image(4 << 20))
        dest = {"path": "/dev/sdz", "model": "USB", "serial": "S1", "size_bytes": 8 << 20, "size_human": "8 MB"}
        self.assertIn("ERASE", ir.restore_plan(str(p), dest, "")["error"])
        self.assertIn("system", ir.restore_plan(str(p), {**dest, "system": True}, "ERASE")["error"])
        self.assertIn("pool", ir.restore_plan(str(p), {**dest, "pool": True}, "ERASE")["error"])
        self.assertIn("mounted", ir.restore_plan(str(p), {**dest, "mounted": True}, "ERASE")["error"])
        small = {**dest, "size_bytes": 1 << 20, "size_human": "1 MB"}
        self.assertIn("Refused", ir.restore_plan(str(p), small, "ERASE")["error"])
        plan = ir.restore_plan(str(p), dest, "ERASE")
        self.assertTrue(plan["ok"]); self.assertTrue(plan["expand"])

    def test_restore_execute_and_convert(self):
        raw = mbr_image(); p = self.dir / "disk.img.gz"
        with gzip.open(p, "wb") as f: f.write(raw)
        out = self.dir / "restored.bin"; out.write_bytes(b"\x00" * len(raw))
        dest = {"path": str(out), "model": "File", "serial": "", "size_bytes": len(raw), "size_human": "2 MB"}
        plan = ir.restore_plan(str(p), dest, "ERASE")
        r = ir.execute_restore(plan)
        self.assertEqual(out.read_bytes(), raw)
        self.assertEqual(r["sha256"], hashlib.sha256(raw).hexdigest())
        conv = self.dir / "disk2.img"
        res = ir.convert_image(str(p), str(conv), "raw")
        self.assertTrue(res["ok"]); self.assertEqual(conv.read_bytes(), raw)

    def test_library_and_manifest(self):
        p = self.dir / "nas-disk.vhdx"; p.write_bytes(b"vhdxfile" + b"\x00"*100)
        (self.dir / "nas-disk.vhdx.kirra.json").write_text(json.dumps({"kirra": True, "used_bytes": 123}))
        lib = ir.list_library([str(self.dir)])
        self.assertTrue(any(x["format"] == "vhdx" for x in lib))
        self.assertEqual(ir.inspect_image(str(p))["manifest"]["used_bytes"], 123)

if __name__ == "__main__":
    unittest.main()
