import pathlib, sys, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
import oem_builder as ob
class Oem(unittest.TestCase):
 def test_profile_secrets_stripped(self):
  with tempfile.TemporaryDirectory() as d:
   r=ob.save_profile(d,"My Build",{"edition":"Pro","password":"x","nested":{"token":"y","keep":1}})
   p=ob.load_profile(d,r["id"])["profile"]
   self.assertNotIn("password",p); self.assertNotIn("token",p["nested"]); self.assertEqual(p["nested"]["keep"],1)
   self.assertEqual(ob.list_profiles(d)[0]["edition"],"Pro")
   ob.delete_profile(d,r["id"]); self.assertEqual(ob.list_profiles(d),[])
 def test_overview_deploy_installed_note(self):
  with tempfile.TemporaryDirectory() as d:
   o=ob.overview(d); self.assertIn("Only KirraRescue is portable",o["deploy_note"]); self.assertIn("never bundles",o["never_bundled"])
 def test_ui_and_packaging(self):
  app=(ROOT/"app.py").read_text()
  for m in ["🏭 OEM Builder","/api/oem","sec-oem-build","Build OEM ISO","oemIsoUpload"]: self.assertIn(m,app)
  for rel in ["desktop/windows-installer/KirraRescue.iss","desktop/windows-installer/KirraRescue.wxs","desktop/windows-installer/Build-Portable.ps1","desktop/windows-installer/KirraRescue-Portable.spec","desktop/linux/build-deb.sh","install.sh"]:
   self.assertIn("oem_builder", (ROOT/rel).read_text(), rel)
  self.assertEqual((ROOT/"VERSION").read_text().strip(),"0.6.11")
  spec=(ROOT/"desktop/windows-installer/KirraRescue-Portable.spec").read_text()
  self.assertIn("uac_admin=True",spec)
if __name__=="__main__": unittest.main()
