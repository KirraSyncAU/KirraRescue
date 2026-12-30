# Account recovery — forgot admin password (all Kirra apps)

**No backdoor. No default password.** If a network stranger could reset
your admin, so could anyone. Recovery needs one of these proofs:

| # | Proof | How |
|---|-------|-----|
| 1 | **Recovery / backup code** | 10 one-use codes generated at first setup, shown **once**, stored only as salted hashes. Login → Forgot password → enter code + new password. New codes are issued, old ones die. |
| 2 | **2FA authenticator (TOTP)** | Enable in Settings → Account security. Forgot password + authenticator code = reset. Lost phone → use a backup code (same 10 codes). |
| 3 | **KirraNAS admin (SSO)** | App installed from KirraNAS: NAS admin resets the app user (`POST /api/admin-reset-sso`, integration token). One-time temporary password shown once to the NAS admin; user must change at login. |
| 4 | **Physical access — console/SSH** | Root on the host is proof. `python3 app.py --reset-admin <user>` (Proxmox: `pct exec <ctid> -- bash`, then same command in the app folder). Prints new recovery codes once. |
| 5 | **Physical access — reset file USB/share** | From console: `python3 app.py --create-reset-file <user> --reset-dir /media/usb` writes `KIRRA-ADMIN-RESET.txt` (one-use token, hashed in config, **expires 15 min**). Plug/share it back → Forgot password → tick “Reset file on USB/share” → new password. External drive access works the same: mount the disk on another machine, run the console command against its data folder, or drop the reset file in the app data `reset-inbox/` folder. |
| 6 | **First-setup wizard again** | Console only: `python3 app.py --enable-first-setup` clears users and re-opens setup. Never enabled from the web. |

**Nothing set up + no physical access = no reset.** That is deliberate.
Keep recovery codes in a password manager / printed in a safe place.

## Safety
- Codes/tokens: shown once, salted-hash storage, one-use, reset token 15-min expiry.
- Lockout: 5 failures → 15 min lock, doubling (cap 4 h), for login and reset.
- Every reset/failure/lockout is audit-logged (Log Viewer / journal) with method + actor.
- After any reset: all sessions cleared, new recovery codes issued.
- 2FA disable needs current password + a valid 2FA/backup code.

## Per app
- **KirraRescue / KirraDeploy / OEM Builder**: implemented (setup codes,
  Forgot password, Settings → Account security, console commands above).
- **KirraSecure**: no own login — Windows admin (UAC) controls the agent;
  server policy token is reset/rotated from KirraWatch. Forgot Windows
  admin = Windows recovery, KirraSecure adds no backdoor.
- **KirraNAS**: same standard — NAS admin recovery codes + TOTP at setup,
  console/SSH reset, reset file on USB/share, first-setup only from
  console; NAS admin can then reset any app user via SSO (row 3).
  NAS-side implementation is Workshop work; apps already accept it.
- **Windows local admin (Pre-Install)**: temporary password must-change
  at first login; forgot it = another admin / LAPS / Intune / physical
  Windows recovery — not a Kirra backdoor.

Concept/founder/project management: Rasel Mahmud. Developers: Ashi,
Arizrah. MIT. KirraSyncAU@gmail.com
