import pathlib, re, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import storage_module as st
import app

DISKS = [
    {"path": "/dev/sda", "model": "System SSD", "serial": "SYS1", "system": True,
     "pool": False, "mounted": True, "protection": "system disk", "partitions": []},
    {"path": "/dev/sdb", "model": "WD Red", "serial": "WD123", "system": False,
     "pool": False, "mounted": False, "protection": "", "partitions": []},
    {"path": "/dev/sdc", "model": "WD Red", "serial": "WD456", "system": False,
     "pool": False, "mounted": False, "protection": "", "partitions": []},
]

class StoragePlanTests(unittest.TestCase):
    def test_create_pool_mirror_plan_teaching(self):
        plan = st.storage_plan("create-pool", {"name": "family", "pool_kind": "zfs",
                               "profile": "mirror", "disks": ["/dev/sdb", "/dev/sdc"]}, DISKS)
        self.assertNotIn("error", plan)
        self.assertTrue(plan["destructive"] and plan["needs_serial"])
        self.assertEqual(plan["commands"][0][:4], ["zpool", "create", "-f", "family"])
        self.assertTrue(any("ERASES" in w for w in plan["warnings"]))

    def test_create_pool_refuses_system_and_single_mirror(self):
        self.assertIn("error", st.storage_plan("create-pool",
            {"name": "x", "profile": "mirror", "disks": ["/dev/sda", "/dev/sdb"]}, DISKS))
        self.assertIn("at least 2", st.storage_plan("create-pool",
            {"name": "x", "profile": "mirror", "disks": ["/dev/sdb"]}, DISKS)["error"])

    def test_dataset_snapshot_share_scrub(self):
        self.assertEqual(st.storage_plan("create-dataset",
            {"name": "photos", "pool": "family", "quota": "500G"})["commands"][0][-1], "family/photos")
        self.assertIn("@manual", st.storage_plan("snapshot",
            {"target": "family/photos", "name": "manual"})["commands"][0][-1])
        share = st.storage_plan("create-share",
            {"name": "Family", "folder": "/srv/pool/family", "share_kind": "SMB"})
        self.assertIn("[Family]", share["config_snippet"])
        self.assertEqual(st.storage_plan("scrub", {"pool": "family"})["commands"][0],
                         ["zpool", "scrub", "family"])

    def test_discover_parsers(self):
        pools = st.parse_zpool_list("family\t1T\t200G\t800G\tONLINE\n")
        self.assertEqual(pools[0]["health"], "ONLINE")
        b = st.parse_btrfs_show("Label: 'data' uuid: abc\n\tTotal devices 2 FS bytes used 10GiB\n"
                                "\tdevid 1 size 500GiB used 10GiB path /dev/sdb\n")
        self.assertEqual(b[0]["devices"][0]["path"], "/dev/sdb")

class PartitionPlanTests(unittest.TestCase):
    def test_expand_plan(self):
        plan = st.partition_plan("expand", {"disk": "/dev/sdb", "partition": "/dev/sdb1"}, DISKS)
        self.assertNotIn("error", plan)
        self.assertTrue(any("files stay" in s for s in plan["steps"]))

    def test_delete_refuses_system_disk(self):
        self.assertIn("Refused", st.partition_plan("delete",
            {"disk": "/dev/sda", "partition": "/dev/sda1"}, DISKS)["error"])

    def test_resize_needs_size_and_partition(self):
        self.assertIn("error", st.partition_plan("resize", {"disk": "/dev/sdb"}, DISKS))
        self.assertIn("error", st.partition_plan("resize",
            {"disk": "/dev/sdb", "partition": "/dev/sdb1", "size": "huge"}, DISKS))

class QueueTests(unittest.TestCase):
    def test_queue_undo_and_apply_guards(self):
        q = st.PlanQueue()
        plan = st.storage_plan("create-pool", {"name": "family", "profile": "mirror",
                               "disks": ["/dev/sdb", "/dev/sdc"]}, DISKS)
        item = q.add(plan)
        self.assertIn("undo", item["state"])
        self.assertEqual(q.remove(item["id"])["removed"], 1)
        item = q.add(plan)
        self.assertIn("ERASE", st.apply_plan(item, confirm="")["error"])
        self.assertIn("serial", st.apply_plan(item, confirm="ERASE")["error"].lower())
        self.assertIn("does not match", st.apply_plan(
            item, confirm="ERASE", serial="WRONG", expected_serial="WD123")["error"])
        ok = st.apply_plan(item, confirm="ERASE", serial="WD123", expected_serial="WD123",
                           _run_fn=lambda argv: (0, "created", ""))
        self.assertTrue(ok["ok"])

class UiMarkerTests(unittest.TestCase):
    def test_visual_dragdrop_beginner_markers(self):
        s = (pathlib.Path(__file__).parent.parent / "app.py").read_text()
        for marker in ["diskrail", "Detected HDD", "draggable=true", "dragDisk", "dropZone",
                       "dz-source", "dz-dest", "dz-browse", "dz-recover", "dz-image",
                       "dz-clone", "dz-restore", "dz-boot", "dz-pool", "diskMenu", "partMenu",
                       "Storage Pools", "Advanced mode", "guide(", "LISTVIEW",
                       "Plan queue", "undo", "partbar button", "selectDisk",
                       "/api/storage", "/api/partition/plan", "/api/queue"]:
            self.assertIn(marker, s, marker)
        js = re.search(r"<script>(.*)</script>", s, re.S).group(1)
        self.assertIn("ondrop", js)

if __name__ == "__main__":
    unittest.main()

class LoadingFixTest(unittest.TestCase):
    def test_shell_skeleton_timeout_cache(self):
        page = app.PAGE
        for marker in ("function skeleton", "AbortController", "Timed out after 12s",
                       "loadErr", "Detecting disks", "showInner"):
            self.assertIn(marker, page)
        # dashboard renders before preinstall check completes
        self.assertLess(page.index("show('dashboard')"), page.index("api('/api/preinstall').then"))
    def test_disk_cache(self):
        app._DISK_CACHE.update(t=__import__('time').time(), expert=False,
                               disks=[{"path": "/dev/sdz"}])
        self.assertEqual(app.list_disks()[0]["path"], "/dev/sdz")
        app._DISK_CACHE.update(t=0, disks=None)
