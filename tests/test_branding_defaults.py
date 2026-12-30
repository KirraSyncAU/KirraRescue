import pathlib,struct,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
import preinstall_images as pi
class T(unittest.TestCase):
 def test_defaults_logo(self):
  self.assertEqual(pi.BRANDING_DEFAULTS["manufacturer"],"KirraSyncAU")
  self.assertEqual(pi.BRANDING_DEFAULTS["support_email"],"KirraSyncAU@gmail.com")
  rows=[bytes((30,13,64))*400 for _ in range(400)]; png=pi._png_encode_rgb(400,400,rows)
  out=pi.process_oem_logo(png,"logo.png",force_pure=True)
  self.assertTrue(out["bmp"].startswith(b"BM")); self.assertEqual(struct.unpack("<ii",out["bmp"][18:26]),(256,256))
  with tempfile.TemporaryDirectory() as d:
   st=pi.save_oem_logo(d,out); self.assertTrue(st["oemlogo"]["set"])
   self.assertIn("sources/$OEM$/$$/System32/oem-logo.bmp",pi.bundle_files(d))
 def test_ui_defaults(self):
  s=(pathlib.Path(__file__).parent.parent/"app.py").read_text()
  for x in ("KirraSyncAU","https://github.com/KirraSyncAU","KirraSyncAU@gmail.com","oemlogo","auto"): self.assertIn(x,s)
if __name__=="__main__": unittest.main()
