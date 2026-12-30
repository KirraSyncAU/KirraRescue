"""Portable = no login, local-only; optional lock; installed keeps login."""
import json, os, pathlib, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error
ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = "KIRRARESCUE"; PORT = 18772; PROTECTED = "/api/settings"
def req(path, port=PORT, data=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
class PortableNoLogin(unittest.TestCase):
    def run_server(self, extra_env, port):
        td = tempfile.mkdtemp()
        env = dict(os.environ, **{ENV + "_DATA": td}, **extra_env)
        p = subprocess.Popen([sys.executable, str(ROOT / "app.py"), "--port", str(port)],
                             cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.terminate)
        for _ in range(50):
            try:
                s, _d = req("/health", port); 
                if s == 200: return p
            except Exception: pass
            time.sleep(0.2)
        self.fail("server did not start")
    def test_portable_no_login_then_lock(self):
        self.run_server({ENV + "_PORTABLE": "1"}, PORT)
        s, me = req("/api/me"); self.assertEqual(s, 200)
        self.assertEqual(me["user"], "portable"); self.assertFalse(me["setup"])
        self.assertTrue(me["portable"]); self.assertTrue(me["no_login"])
        s, _ = req(PROTECTED); self.assertEqual(s, 200, "protected API open in portable no-login")
        s, d = req("/api/portable-lock", data={"lock": True}); self.assertEqual(s, 200)
        s, me = req("/api/me"); self.assertNotEqual(me.get("user"), "portable")
        self.assertTrue(me["portable_lock"]); self.assertFalse(me["no_login"])
        s, _ = req(PROTECTED); self.assertEqual(s, 401, "lock restores login")
    def test_installed_keeps_login(self):
        self.run_server({}, PORT + 1)
        s, me = req("/api/me", PORT + 1)
        self.assertFalse(me.get("portable")); self.assertFalse(me.get("no_login"))
        s, _ = req(PROTECTED, PORT + 1); self.assertEqual(s, 401)
    def test_markers(self):
        src = (ROOT / "app.py").read_text()
        for needle in ("portable_no_login", "portable_lock", "127.0.0.1", "portable.flag"):
            self.assertIn(needle, src)
if __name__ == "__main__": unittest.main()
