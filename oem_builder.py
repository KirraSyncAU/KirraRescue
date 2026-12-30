#!/usr/bin/env python3
"""KirraRescue OEM Builder tab core (Rasel 31 Dec 2026).

Rescue portable/installed can build a custom OEM Windows ISO from the
user's own official ISO, with the same Pre-Install customisation parity
as KirraDeploy OEM Builder (debloat/privacy/optimize/customize/wallpaper/
region/accounts/apps/drivers/branding/Essential Eight/KirraSecure).
KirraDeploy itself stays installed on a PC/server/NAS: it stores images
and deploys them (PXE/library) — it is not a portable tool.
Profiles never store passwords, hardware hashes, tokens or product keys.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""
import json, pathlib, re, time

SECRET_KEYS = {"password", "local_password", "local_password_confirm",
               "hardware_hash", "token", "kirrawatch_token", "product_key",
               "secret", "totp_secret", "recovery_codes"}

def _slug(name):
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(name or "").strip()).strip("-.")
    return (s[:64] or "oem-profile")

def sanitise(obj):
    if isinstance(obj, dict):
        return {k: sanitise(v) for k, v in obj.items()
                if str(k).lower() not in SECRET_KEYS}
    if isinstance(obj, list):
        return [sanitise(v) for v in obj]
    return obj

def _dir(data):
    d = pathlib.Path(data) / "oem-profiles"
    d.mkdir(parents=True, exist_ok=True)
    return d

def list_profiles(data):
    out = []
    for f in sorted(_dir(data).glob("*.json")):
        try:
            p = json.loads(f.read_text())
            out.append({"id": f.stem, "name": p.get("name", f.stem),
                        "edition": p.get("edition", ""),
                        "updated": p.get("updated", 0)})
        except Exception:
            continue
    return out

def save_profile(data, name, profile):
    name = str(name or "My OEM build").strip()[:80] or "My OEM build"
    pid = _slug(name)
    body = sanitise(dict(profile or {}))
    body.update({"name": name, "updated": int(time.time())})
    (_dir(data) / (pid + ".json")).write_text(json.dumps(body, indent=2))
    return {"ok": True, "id": pid, "name": name,
            "message": "OEM profile saved (no password/hash/token stored)."}

def load_profile(data, pid):
    f = _dir(data) / (_slug(pid) + ".json")
    if not f.exists():
        return {"ok": False, "error": "OEM profile not found"}
    return {"ok": True, "id": f.stem, "profile": json.loads(f.read_text())}

def delete_profile(data, pid):
    f = _dir(data) / (_slug(pid) + ".json")
    if f.exists():
        f.unlink()
    return {"ok": True, "deleted": f.stem}

def outputs(data):
    """Built OEM/custom ISOs in exports + oem-outputs (name/size/mtime)."""
    out = []
    for sub in ("exports", "oem-outputs"):
        d = pathlib.Path(data) / sub
        if d.exists():
            for f in sorted(d.glob("*.iso")):
                st = f.stat()
                out.append({"name": f.name, "path": str(f), "folder": sub,
                            "size": st.st_size,
                            "size_human": f"{st.st_size/1048576:.0f} MB",
                            "modified": int(st.st_mtime),
                            "download": "/api/preinstall/download?file=" + f.name
                            if sub == "exports" else ""})
    return sorted(out, key=lambda x: -x["modified"])

def overview(data, tools=None):
    return {"ok": True, "profiles": list_profiles(data),
            "outputs": outputs(data), "tools": tools or {},
            "deploy_note": ("KirraDeploy stays installed on a PC/server/NAS — "
                            "it stores images and deploys them (Image Library/PXE). "
                            "Only KirraRescue is portable; build the OEM ISO here, "
                            "then add it to KirraDeploy's Image Library to deploy."),
            "never_bundled": "Your own official Windows ISO only — Kirra never bundles or redistributes Windows, drivers or Microsoft ADK."}
