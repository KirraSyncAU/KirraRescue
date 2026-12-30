import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
class HelpDocs(unittest.TestCase):
    def test_help_images_exist(self):
        s = (ROOT/"docs/HELP.md").read_text()
        imgs = re.findall(r"!\[[^\]]*\]\((screenshots/[^)]+)\)", s)
        self.assertGreaterEqual(len(imgs), 30)
        for i in imgs: self.assertTrue((ROOT/"docs"/i).is_file(), i)
    def test_small_icon_header_and_inapp_link(self):
        self.assertIn('width="32"', (ROOT/"README.md").read_text())
        self.assertIn('width="32"', (ROOT/"docs/HELP.md").read_text())
        app = (ROOT/"app.py").read_text()
        self.assertIn("docs/HELP.md", app); self.assertIn("hashRoute", app)
if __name__ == "__main__": unittest.main()
