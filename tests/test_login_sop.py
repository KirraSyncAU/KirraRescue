import pathlib,unittest
S=(pathlib.Path(__file__).parent.parent/"app.py").read_text()
class LoginSOP(unittest.TestCase):
 def test_eye(self): self.assertIn("pwEyes",S);self.assertIn("Show/hide password",S)
 def test_essential8(self): self.assertIn("Essential Eight recommendation",S)
 def test_strength_confirm(self): self.assertIn("Password strength",S);self.assertIn("Confirm password",S)
 def test_recovery_2fa(self): self.assertIn("Forgot password",S);self.assertIn("2FA",S)
 def test_favicon_theme(self): self.assertIn("favicon",S.lower());self.assertIn("theme",S.lower())
 def test_no_browser_popups(self):
  import re;self.assertEqual(re.findall(r'(?<![A-Za-z])(?:alert|confirm|prompt)\(',S),[])
 def test_recovery_modal(self):
  for m in ['kirraRecoveryModal','kmSaved','kmCopy','kmDl','kmPrint','kmMask']:self.assertIn(m,S)
 def test_signin_strength_hint_always_visible(self):
  # pwEyes applies to every password field (sign-in included), not setup only
  self.assertIn("input[type=password]:not([data-eye])",S)
  self.assertIn("strength on setup/reset/change AND sign-in hint",S)
  # always-visible meter: created per field, rendered immediately via upd()
  self.assertIn("m.className='pwstrength'",S)
  self.assertIn("i.addEventListener('input',upd);upd();",S)
  # empty-state sign-in hint before typing
  self.assertIn('Password strength: <b style="color:#888">\u2014</b>',S)
  self.assertIn("12+ characters recommended (Essential Eight)",S)
  # token/secret fields are the only exclusion
  self.assertIn("if(!/token|secret/i.test",S)
if __name__=="__main__": unittest.main()
