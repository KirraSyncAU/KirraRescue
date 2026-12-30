import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
class Theme(unittest.TestCase):
    def test_selector_persist_and_status(self):
        s = (ROOT / "app.py").read_text()
        for n in ("id=themesel", "setTheme", "kirra-theme", "localStorage",
                  "[data-theme=light]", "[data-theme=midnight]", "[data-theme=teal]",
                  "--status-good:#16a34a", "--status-caution:#eab308",
                  "--status-bad:#dc2626", "--status-info:#2563eb",
                  ".st-caution", "Kirra Purple"):
            self.assertIn(n, s)
        # status vars defined once, not per-theme (fixed in every theme)
        self.assertEqual(s.count("--status-good:#"), 1)
        self.assertEqual(s.count("--status-bad:#"), 1)
if __name__ == "__main__":
    unittest.main()
class LocalAdmin(unittest.TestCase):
    def test_password_fields_visible(self):
        s=(ROOT/"app.py").read_text()
        for n in ("localpw","Confirm password","Generate temporary password","Must change password at first login","never stored"):
            self.assertIn(n,s)
