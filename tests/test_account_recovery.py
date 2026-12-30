import pathlib, sys, tempfile, time, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import account_recovery as a

class Recovery(unittest.TestCase):
    def test_codes_one_use_hashed(self):
        rec = {}; codes = a.generate_recovery_codes(rec)
        self.assertEqual(len(codes), 10)
        self.assertNotIn(codes[0].replace("-", ""), str(rec))  # hashed only
        self.assertTrue(a.consume_recovery_code(rec, codes[0].lower()))
        self.assertFalse(a.consume_recovery_code(rec, codes[0]))  # one use
        self.assertEqual(a.recovery_codes_left(rec), 9)
        self.assertFalse(a.consume_recovery_code(rec, "AAAA-AAAA-AAAA"))

    def test_totp(self):
        secret = a.new_totp_secret(); now = 1700000000
        code = a._totp_at(secret, now // 30)
        self.assertTrue(a.verify_totp(secret, code, now=now))
        self.assertFalse(a.verify_totp(secret, "000000" if code != "000000" else "111111", now=now))
        self.assertIn("otpauth://totp/KirraRescue:rasel", a.totp_uri(secret, "rasel", "KirraRescue"))

    def test_lockout(self):
        rec = {}
        for _ in range(a.LOCKOUT_AFTER):
            left = a.record_failure(rec, now=1000)
        self.assertGreater(left, 0)
        a.record_success(rec)
        self.assertEqual(a.lockout_left(rec, now=1000), 0)

    def test_reset_token_timed_one_use(self):
        cfg = {}; token = a.create_reset_token(cfg, "rasel")
        self.assertNotIn(token.replace("-", ""), str(cfg))
        self.assertFalse(a.consume_reset_token(cfg, "other", token))
        self.assertTrue(a.consume_reset_token(cfg, "rasel", token))
        self.assertFalse(a.consume_reset_token(cfg, "rasel", token))  # used
        cfg = {}; token = a.create_reset_token(cfg, "rasel")
        self.assertFalse(a.consume_reset_token(cfg, "rasel", token,
                                               now=time.time() + 16 * 60))  # expired

    def test_reset_file_scan(self):
        with tempfile.TemporaryDirectory() as d:
            sub = pathlib.Path(d) / "usb"; sub.mkdir()
            (sub / a.RESET_FILENAME).write_text("ABCD-EFGH-JKLM-NPQR\n")
            token, where = a.find_reset_file([d])
            self.assertEqual(token, "ABCD-EFGH-JKLM-NPQR")
            self.assertTrue(where.endswith(a.RESET_FILENAME))

    def test_ui_and_docs_markers(self):
        app = (pathlib.Path(__file__).parent.parent / "app.py").read_text()
        for marker in ("Forgot password", "/api/forgot-password",
                       "/api/admin-reset-sso", "--reset-admin",
                       "--create-reset-file", "--enable-first-setup",
                       "Account security", "recovery_codes"):
            self.assertIn(marker, app)
        doc = (pathlib.Path(__file__).parent.parent /
               "docs/ACCOUNT-RECOVERY.md").read_text()
        self.assertIn("No backdoor", doc)
        self.assertIn("Nothing set up", doc)

if __name__ == "__main__":
    unittest.main()
