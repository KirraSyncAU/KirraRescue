import os, sys, tempfile, pathlib, unittest
os.environ["KIRRARESCUE_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import app

DISKS = [
 {"path":"/dev/sda","size_bytes":250_000_000_000,"system":True,"mounted":True},
 {"path":"/dev/sdb","size_bytes":1_000_000_000_000,"system":False,"mounted":False},
 {"path":"/dev/sdc","size_bytes":100_000_000_000,"system":False,"mounted":False},
]
class T(unittest.TestCase):
 def test_clone_safety(self):
  self.assertIn("ERASE", app.validate_clone("/dev/sda","/dev/sdb","",DISKS))
  self.assertIn("same", app.validate_clone("/dev/sdb","/dev/sdb","ERASE",DISKS))
  self.assertIn("system", app.validate_clone("/dev/sdb","/dev/sda","ERASE",DISKS))
  self.assertIn("smaller", app.validate_clone("/dev/sda","/dev/sdc","ERASE",DISKS))
  self.assertEqual("", app.validate_clone("/dev/sda","/dev/sdb","ERASE",DISKS))  # 250GB -> 1TB
 def test_parse_lsblk(self):
  d = app.parse_lsblk({"blockdevices":[{"name":"sda","path":"/dev/sda","type":"disk","size":"250G","model":"SSD","serial":"ABC","tran":"sata","rota":False,"mountpoints":[None],"children":[{"name":"sda1","path":"/dev/sda1","type":"part","size":"249G","fstype":"ext4","label":"root","mountpoints":["/"]}]}]})
  self.assertTrue(d[0]["system"]); self.assertEqual(d[0]["serial"],"ABC")
 def test_browse_traversal_refused(self):
  with tempfile.TemporaryDirectory() as td:
   pathlib.Path(td,"a.txt").write_text("hi")
   self.assertEqual(app.safe_browse(td)["items"][0]["name"],"a.txt")
   with self.assertRaises(ValueError): app.safe_browse(td,"../")
 def test_password_and_journal(self):
  rec = app.hash_pw("correct horse"); self.assertTrue(app.check_pw("correct horse",rec))
  self.assertFalse(app.check_pw("wrong",rec))
  app.journal("Test action","detail","rasel"); self.assertEqual(app.read_journal()[0]["action"],"Test action")
 def test_page_sop(self):
  for s in ["Dashboard","Log Viewer","Agent Actions","Help","About","Rasel Mahmud","taskbar"]:
   self.assertIn(s, app.PAGE)
if __name__ == "__main__": unittest.main()

class TestPageJs(unittest.TestCase):
    def test_rendered_js_syntax(self):
        import re, shutil, subprocess, tempfile, os
        node = shutil.which("node")
        if not node: self.skipTest("node not available")
        js = re.findall(r"<script>(.*?)</script>", app.PAGE, re.S)[-1]
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js); path = f.name
        try:
            r = subprocess.run([node, "--check", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        finally: os.unlink(path)
    def test_setup_form_in_page(self):
        self.assertIn("Create admin account", app.PAGE)
        self.assertIn("/api/me", app.PAGE)

class TestSopVisualUi(unittest.TestCase):
    def test_sop_markers(self):
        for m in ['rel="icon"','/favicon.ico','id=submenu','const SUB=','goSec',
                  'diskcard','partbar','donut','Serial:','SMART:',
                  'progBar','taskprog','jobSpeed','logchart','filegrid','gauges',
                  '⭐ Restore from image','⭐ Data Recovery']:
            self.assertIn(m, app.PAGE)
    def test_no_horizontal_drag_nav(self):
        # desktop: no horizontal drag; mobile chips may swipe (Rasel 23:18)
        desktop = app.PAGE.split('@media(max-width:760px)')[0]
        self.assertNotIn('overflow-x:auto', desktop)
    def test_top_menu_and_sticky_columns(self):
        for m in ['id=topmenu','aria-label="Main menu"','#topmenu{','#topmenu button.on',
                  'id=submenu','aria-label="Section submenu"','#submenu{display:flex;flex-direction:column',
                  '#diskrail{','overscroll-behavior:contain','position:sticky;top:112px',
                  'RAIL_TABS','no-rail','subhead']:
            self.assertIn(m, app.PAGE)

class TestSopAudit(unittest.TestCase):
    def test_sop_every_tab(self):
        # beginner guide on every tab (14 tabs, guide calls >= 12)
        self.assertGreaterEqual(app.PAGE.count("guide('"), 12)
        for m in ['id=topmenu','id=submenu','id=dock','id=taskbar','taskprog',
                  'logchart','logFilter','Agent token panel','Agent URL',
                  'auto-hides in 60s','tokCopy','tokHide','copySysInfo',
                  'Releases / updates','Report an issue','skeleton(',
                  'AbortController','dropZone','Advanced mode']:
            self.assertIn(m, app.PAGE)
    def test_sop_checklist_doc(self):
        import pathlib
        doc = pathlib.Path(__file__).parent.parent / "docs" / "SOP-CHECKLIST.md"
        self.assertTrue(doc.exists())
        self.assertIn("left column = submenu", doc.read_text().lower())
