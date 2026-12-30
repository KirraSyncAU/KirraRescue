import re, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class BuildKitAudit(unittest.TestCase):
 def test_installer_sources_exist(self):
  for f in sorted((ROOT/"desktop").rglob("*")):
   if f.suffix not in (".iss",".wxs"): continue
   pat=r'Source:\s*"([^"]+)"' if f.suffix==".iss" else r'Source(?:File)?="([^"]+)"'
   for ref in re.findall(pat,f.read_text()):
    if ref.startswith("{"): continue
    self.assertTrue((f.parent/ref.replace("\\","/")).resolve().exists(),f"{f.name} missing {ref}")
 def test_account_recovery_packaged(self):
  # app.py imports account_recovery; every installer/portable must ship it
  for f in sorted((ROOT/"desktop").rglob("*")):
   if f.suffix in (".iss",".wxs") or f.name=="Build-Portable.ps1":
    self.assertIn("account_recovery.py",f.read_text(),str(f))
 def test_version_aligned(self):
  v=(ROOT/"VERSION").read_text().strip()
  for f in sorted((ROOT/"desktop").rglob("*")):
   if f.suffix in (".iss",".wxs") or f.name=="Build-All.cmd":
    self.assertIn(v,f.read_text(),str(f))
 def test_wix_explicit_guid_one_file_per_component(self):
  # WIX0367: Guid="*" cannot be used with multiple files
  for f in sorted((ROOT/"desktop").rglob("*.wxs")):
   txt=f.read_text(); self.assertNotIn('Guid="*"',txt,str(f))
   for m in re.finditer(r'<Component Id="([^"]+)"[^>]*>(.*?)</Component>',txt,re.S):
    self.assertLessEqual(m.group(2).count("<File "),1,f"{f} {m.group(1)}")
   ids=re.findall(r'<Component Id="([^"]+)"',txt)
   refs=re.findall(r'<ComponentRef Id="([^"]+)"',txt)
   self.assertEqual(sorted(ids),sorted(refs),str(f))
if __name__=="__main__": unittest.main()
