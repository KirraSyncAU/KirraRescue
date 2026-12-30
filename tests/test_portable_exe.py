"""Portable EXE: PyInstaller spec, requireAdministrator, no login."""
import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
INST = ROOT / "desktop/windows-installer"

class PortableExe(unittest.TestCase):
    def test_spec_onefile_uac_admin(self):
        s = (INST / "KirraRescue-Portable.spec").read_text()
        self.assertIn('name="KirraRescue-Portable"', s)
        self.assertIn("uac_admin=True", s)  # requireAdministrator
        self.assertIn("portable_exe.py", s)
        self.assertIn("portable.flag", s)
    def test_manifest_require_administrator(self):
        m = (INST / "KirraRescue-Portable.manifest").read_text()
        self.assertIn('level="requireAdministrator"', m)
    def test_entry_no_login_tray_browser(self):
        e = (ROOT / "portable_exe.py").read_text()
        self.assertIn("_PORTABLE", e); self.assertIn("127.0.0.1", e)
        self.assertIn("webbrowser.open", e); self.assertIn("start_tray", e)
        self.assertIn("NO login", e); self.assertIn(str(8772), e)
    def test_buildall_outputs_portable_exe(self):
        b = (INST / "Build-All.cmd").read_text()
        self.assertIn("Build-PortableExe.ps1", b)
        self.assertIn("KirraRescue-Portable.exe", b)
        ps = (INST / "Build-PortableExe.ps1").read_text()
        self.assertIn("PyInstaller", ps); self.assertIn("KirraRescue-Portable.spec", ps)
    def test_readme_start_cmd(self):
        r = (INST / "portable/README.txt").read_text()
        self.assertIn("KirraRescue-Portable.exe", r); self.assertIn("requireAdministrator", r)
        self.assertIn("NO login", r)
        s = (INST / "portable/Start-KirraRescue.cmd").read_text()
        self.assertIn("NO login", s)

if __name__ == "__main__":
    unittest.main()
