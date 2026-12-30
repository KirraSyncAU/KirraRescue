#!/usr/bin/env python3
"""Kirra account recovery standard — no backdoor, no default password.

Layers (any one, in order of convenience):
1. Recovery / backup codes: 10 one-use codes generated at first setup
   (and on regenerate), shown ONCE, stored only as salted hashes.
2. TOTP 2FA (authenticator app) + the same backup codes. Forgot
   password but still have the authenticator -> reset with TOTP.
3. KirraNAS SSO admin reset: NAS admin (integration token) resets the
   app user to a one-time temporary password, must-change on login.
4. Physical access: local console / SSH / Proxmox pct exec reset
   command (root on the host = proof), or a one-use timed reset file
   placed on USB/share (token created from console, expires 15 min).
5. Nothing set up + no physical access = no reset. That is deliberate:
   anyone on the network must not be able to take over the app.
   First-setup wizard is only re-enabled from local console.

All attempts audit-logged by caller; lockout after repeated failures.
Concept/founder: Rasel Mahmud. Developers: Ashi, Arizrah. MIT.
"""
import base64, hashlib, hmac, pathlib, secrets, struct, time

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
RESET_FILENAME = "KIRRA-ADMIN-RESET.txt"
LOCKOUT_AFTER = 5          # failures before lock
LOCKOUT_SECONDS = 900      # 15 min, doubles each further lock (cap 4h)
RESET_TOKEN_MINUTES = 15

def _hash(secret, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", secret.encode(), bytes.fromhex(salt), 120000)
    return salt + "$" + dk.hex()

def _check(secret, stored):
    try:
        return hmac.compare_digest(_hash(secret, stored.split("$")[0]), stored)
    except Exception:
        return False

def normalise_code(code):
    return "".join(c for c in (code or "").upper() if c in CODE_ALPHABET)

def generate_recovery_codes(rec, count=10):
    """Replace rec['recovery_hashes']; return plain codes (show ONCE)."""
    codes = []
    for _ in range(count):
        raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
        codes.append("-".join(raw[i:i+4] for i in range(0, 12, 4)))
    rec["recovery_hashes"] = [_hash(normalise_code(c)) for c in codes]
    rec["recovery_created"] = int(time.time())
    return codes

def consume_recovery_code(rec, code):
    """One-use: matching hash is removed. Returns True if accepted."""
    code = normalise_code(code)
    if len(code) != 12:
        return False
    for h in list(rec.get("recovery_hashes") or []):
        if _check(code, h):
            rec["recovery_hashes"].remove(h)
            return True
    return False

def recovery_codes_left(rec):
    return len(rec.get("recovery_hashes") or [])

# ---------------------------------------------------------------- TOTP
def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")

def totp_uri(secret, user, issuer):
    return (f"otpauth://totp/{issuer}:{user}?secret={secret}"
            f"&issuer={issuer}&digits=6&period=30")

def _totp_at(secret, counter):
    pad = "=" * (-len(secret) % 8)
    key = base64.b32decode(secret.upper() + pad)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[off:off+4])[0] & 0x7FFFFFFF
    return f"{code % 1000000:06d}"

def verify_totp(secret, code, now=None, window=1):
    code = "".join(c for c in (code or "") if c.isdigit())
    if not secret or len(code) != 6:
        return False
    counter = int((now or time.time()) // 30)
    return any(hmac.compare_digest(_totp_at(secret, counter + d), code)
               for d in range(-window, window + 1))

# -------------------------------------------------------------- lockout
def lockout_left(rec, now=None):
    return max(0, int(rec.get("locked_until", 0) - (now or time.time())))

def record_failure(rec, now=None):
    now = now or time.time()
    rec["fail_count"] = int(rec.get("fail_count", 0)) + 1
    if rec["fail_count"] >= LOCKOUT_AFTER:
        locks = int(rec.get("lock_count", 0)) + 1
        rec["lock_count"] = locks
        rec["locked_until"] = int(now + min(LOCKOUT_SECONDS * (2 ** (locks - 1)), 14400))
        rec["fail_count"] = 0
    return lockout_left(rec, now)

def record_success(rec):
    rec["fail_count"] = 0
    rec["lock_count"] = 0
    rec["locked_until"] = 0

# ------------------------------------------- physical reset file/token
def create_reset_token(cfg, user, minutes=RESET_TOKEN_MINUTES):
    """Console-only: returns plain token; cfg stores hash+expiry only.
    Put the token in KIRRA-ADMIN-RESET.txt on USB/share, or type it in
    the Forgot-password box. One use, expires, then dead."""
    token = "-".join("".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
                      for _ in range(4))
    cfg["admin_reset"] = {"user": user, "hash": _hash(normalise_code(token)),
                          "expires": int(time.time() + minutes * 60)}
    return token

def consume_reset_token(cfg, user, token, now=None):
    r = cfg.get("admin_reset") or {}
    if not r or r.get("user") != user:
        return False
    if int(r.get("expires", 0)) < (now or time.time()):
        cfg.pop("admin_reset", None)
        return False
    if _check(normalise_code(token), r.get("hash", "")):
        cfg.pop("admin_reset", None)   # one use
        return True
    return False

def find_reset_file(dirs):
    """Scan USB/share mount dirs for the reset file; return token text."""
    for d in dirs or []:
        try:
            for p in [pathlib.Path(d) / RESET_FILENAME,
                      *pathlib.Path(d).glob("*/" + RESET_FILENAME)]:
                if p.is_file():
                    txt = p.read_text(errors="ignore").strip().splitlines()
                    if txt:
                        return txt[0].strip(), str(p)
        except Exception:
            continue
    return "", ""

def reset_file_instructions(app, user):
    return [
        f"On the {app} host console / SSH / Proxmox (pct exec <ctid> -- bash), run:",
        f"  python3 app.py --create-reset-file {user} /media/usb   (or a share folder)",
        f"That writes {RESET_FILENAME} (one-use, expires in {RESET_TOKEN_MINUTES} min) "
        "to the USB/share. Plug/share it back, open Forgot password, "
        "choose 'Reset file on USB/share', set a new password.",
        "Or reset directly on the console:  python3 app.py --reset-admin " + user,
        "Or re-enable first-setup wizard (console only):  "
        "python3 app.py --enable-first-setup",
    ]

GUIDE = [
    "Forgot password? Use a recovery/backup code (given at setup, shown once).",
    "2FA on? Reset with your authenticator (TOTP) code, or a backup code.",
    "Installed from KirraNAS? A KirraNAS admin can reset this app user (SSO).",
    "No codes? Physical access: console/SSH reset command, or one-use "
    "reset file on USB/share created from the console (15 min expiry).",
    "Nothing set up and no physical access = no reset, by design. "
    "There is no backdoor or default password in any Kirra app.",
]
