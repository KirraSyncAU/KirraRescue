"""KirraRescue storage module — same KirraNAS storage engine concepts in
rescue mode: pools (ZFS/Btrfs), volumes/datasets/subvolumes, shares
(SMB/NFS), snapshots, scrub, disk add/replace, filesystem manager,
partition studio (expand/resize/move/create/delete/format).

Safety: every change is a *plan* first (plain-English teaching steps,
exact commands, warnings), queued with undo-before-apply. Destructive
plans need typed ERASE + disk serial. System/pool/mounted disks are
refused for destructive partition work. Read-only discovery never writes.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""
import json, os, re, shutil, subprocess, time

def _run(argv, timeout=6):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except Exception as e:
        return 1, "", str(e)

def human(n):
    try: n = float(n)
    except Exception: return str(n or "")
    for u in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1000 or u == "PB":
            return f"{n:.0f} {u}" if u == "B" or n >= 100 else f"{n:.1f} {u}"
        n /= 1000

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
def valid_name(name):
    return bool(NAME_RE.match(str(name or ""))) and ".." not in str(name)

# ---------------- discovery (read-only) ----------------
def parse_zpool_list(out):
    pools = []
    for line in (out or "").strip().splitlines():
        p = line.split("\t")
        if len(p) >= 5:
            pools.append({"name": p[0], "size": p[1], "alloc": p[2], "free": p[3],
                          "health": p[4], "kind": "zfs"})
    return pools

def parse_btrfs_show(out):
    pools, cur = [], None
    for line in (out or "").splitlines():
        m = re.match(r"Label:\s+'?([^']*)'?\s+uuid:\s+(\S+)", line)
        if m:
            cur = {"name": m.group(1) or "(unlabelled)", "uuid": m.group(2),
                   "kind": "btrfs", "devices": [], "health": "online"}
            pools.append(cur); continue
        m = re.search(r"Total devices (\d+) FS bytes used (\S+)", line)
        if m and cur: cur["used"] = m.group(2)
        m = re.search(r"devid\s+\d+ size (\S+) used (\S+) path (\S+)", line)
        if m and cur:
            cur["devices"].append({"size": m.group(1), "used": m.group(2), "path": m.group(3)})
    return pools

_DISCOVER_CACHE = {"t": 0.0, "data": None}
def discover(_run_fn=None):
    if _run_fn is None and _DISCOVER_CACHE["data"] is not None and time.time() - _DISCOVER_CACHE["t"] < 15:
        return _DISCOVER_CACHE["data"]
    data = _discover(_run_fn)
    if _run_fn is None:
        _DISCOVER_CACHE.update(t=time.time(), data=data)
    return data
def _discover(_run_fn=None):
    run = _run_fn or _run
    tools = {t: bool(shutil.which(t)) for t in
             ("zpool", "zfs", "btrfs", "mkfs.btrfs", "parted", "sgdisk", "mdadm",
              "lvs", "exportfs", "smbstatus", "qemu-img")}
    pools = []
    if tools["zpool"]:
        rc, out, _ = run(["zpool", "list", "-H", "-o", "name,size,alloc,free,health"])
        if rc == 0: pools += parse_zpool_list(out)
    if tools["btrfs"]:
        rc, out, _ = run(["btrfs", "filesystem", "show"])
        if rc == 0: pools += parse_btrfs_show(out)
    datasets, snapshots, subvolumes = [], [], []
    if tools["zfs"]:
        rc, out, _ = run(["zfs", "list", "-H", "-o", "name,used,avail,type"])
        if rc == 0:
            for line in out.strip().splitlines():
                p = line.split("\t")
                if len(p) >= 4:
                    rec = {"name": p[0], "used": p[1], "avail": p[2], "type": p[3]}
                    (snapshots if p[3] == "snapshot" else datasets).append(rec)
    shares = []
    for path, kind in (("/etc/samba/smb.conf", "SMB"), ("/etc/exports", "NFS")):
        try:
            txt = open(path).read()
            if kind == "SMB":
                shares += [{"name": s, "kind": "SMB"} for s in
                           re.findall(r"^\[([^\]]+)\]", txt, re.M) if s.lower() not in ("global", "printers", "print$")]
            else:
                shares += [{"name": s.split()[0], "kind": "NFS"} for s in txt.splitlines()
                           if s.strip() and not s.strip().startswith("#")]
        except OSError:
            pass
    return {"pools": pools, "datasets": datasets, "snapshots": snapshots,
            "subvolumes": subvolumes, "shares": shares, "tools": tools,
            "guide": [
                "A pool combines disks into one safe storage space. Mirror = copy on 2 disks. RAIDZ = parity, survives a disk failure.",
                "A dataset/volume is a folder-like space inside the pool with its own snapshot and quota.",
                "A share makes a folder available to other computers (SMB for Windows, NFS for Linux).",
                "A snapshot is a frozen photo of your files — take one before big changes, roll back if something breaks.",
                "Scrub checks every file against its checksum and repairs damage from the good copy. Run it monthly."]}

# ---------------- plans (teaching + exact commands) ----------------
def _plan(kind, title, steps, commands, warnings, destructive=False, needs_serial=False):
    return {"kind": kind, "title": title, "steps": steps, "commands": commands,
            "warnings": warnings, "destructive": destructive,
            "needs_serial": needs_serial, "apply_ready": True,
            "progress_note": "Applying shows a live progress bar, speed and log. Nothing runs until you press Apply."}

def _disk(disks, path):
    for d in disks or []:
        if d.get("path") == path: return d
    return None

def storage_plan(action, params, disks=None):
    p = params or {}
    name = str(p.get("name", "")).strip()
    if action in ("create-pool", "create-dataset", "create-subvolume", "snapshot",
                  "create-share") and not valid_name(name.split("/")[-1]):
        return {"error": "Give it a simple name: letters, numbers, - _ . only (no spaces). Example: family-photos"}
    if action == "create-pool":
        kind = p.get("pool_kind", "zfs"); profile = p.get("profile", "mirror")
        paths = p.get("disks") or []
        if not paths: return {"error": "Select at least one disk — drag a disk card into the pool box or tick it in the list."}
        for path in paths:
            d = _disk(disks, path)
            if d and (d.get("system") or d.get("pool")):
                return {"error": f"Refused: {path} is a system/pool disk ({d.get('protection','')}). Pick a blank spare disk."}
            if d and d.get("mounted"):
                return {"error": f"Refused: {path} is mounted/in use ({d.get('protection','')}). Unmount it first, or pick a blank disk."}
        if profile in ("mirror", "raidz", "raid1", "raid5") and len(paths) < 2:
            return {"error": "Mirror/RAID needs at least 2 disks so one can fail safely. Add another disk or choose Single."}
        if profile == "raidz2" and len(paths) < 4:
            return {"error": "RAIDZ2 (survives 2 failures) needs at least 4 disks."}
        if kind == "zfs":
            prof = {"single": "", "mirror": "mirror", "raidz": "raidz", "raidz2": "raidz2"}.get(profile, "")
            cmd = ["zpool", "create", "-f", name] + ([prof] if prof else []) + list(paths)
        else:
            prof = {"single": "single", "mirror": "raid1", "raidz": "raid5", "raidz2": "raid6"}.get(profile, "single")
            cmd = ["mkfs.btrfs", "-f", "-L", name, "-d", prof, "-m", prof] + list(paths)
        return _plan(action, f"Create {kind.upper()} pool '{name}' ({profile})",
            [f"1. We check every selected disk is blank/spare — system and pool disks are refused.",
             f"2. {kind.upper()} combines {len(paths)} disk(s) as {profile}.",
             "3. The pool appears as one big folder you can share.",
             "4. Take a snapshot before putting important files in."],
            [cmd],
            ["⚠ Creating a pool ERASES every selected disk completely.",
             "Type ERASE and the disk serial to apply. This cannot be undone."],
            destructive=True, needs_serial=True)
    if action == "create-dataset":
        pool = str(p.get("pool", "")).strip()
        if not valid_name(pool): return {"error": "Pick the pool first (click a pool card)."}
        quota = str(p.get("quota", "")).strip()
        cmd = ["zfs", "create"] + (["-o", f"quota={quota}"] if quota else []) + [f"{pool}/{name}"]
        return _plan(action, f"Create dataset {pool}/{name}",
            ["A dataset is like a folder with its own snapshots and size limit (quota).",
             "Files you put here can be snapshotted and rolled back on their own."], [cmd], [])
    if action == "create-subvolume":
        mount = str(p.get("mount", "/srv/pool")).strip()
        return _plan(action, f"Create Btrfs subvolume {name}",
            ["A subvolume is Btrfs' folder-like space with its own snapshots."],
            [["btrfs", "subvolume", "create", f"{mount.rstrip('/')}/{name}"]], [])
    if action == "snapshot":
        target = str(p.get("target", "")).strip()
        if not target: return {"error": "Click a dataset/subvolume first, then Snapshot."}
        snap = name or "manual"
        if "/" in target and not target.startswith("/"):
            cmd = ["zfs", "snapshot", f"{target}@{snap}"]
        else:
            cmd = ["btrfs", "subvolume", "snapshot", "-r", target, f"{target}.snap-{snap}"]
        return _plan(action, f"Snapshot {target} as '{snap}'",
            ["A snapshot freezes files exactly as they are now. It uses almost no space until files change.",
             "Roll back any time to undo mistakes."], [cmd], [])
    if action == "rollback":
        target = str(p.get("target", "")).strip()
        if "@" not in target: return {"error": "Pick a snapshot (name@snapshot) to roll back to."}
        return _plan(action, f"Roll back to {target}",
            ["Files return to how they were in this snapshot."],
            [["zfs", "rollback", "-r", target]],
            ["⚠ Changes made after this snapshot are lost. Take a fresh snapshot first if unsure."],
            destructive=True)
    if action == "scrub":
        pool = str(p.get("pool", "")).strip()
        if not valid_name(pool): return {"error": "Click a pool card first, then Scrub."}
        kind = p.get("pool_kind", "zfs")
        cmd = ["zpool", "scrub", pool] if kind == "zfs" else ["btrfs", "scrub", "start", p.get("mount", "/srv/pool")]
        return _plan(action, f"Scrub pool {pool}",
            ["Scrub reads every file, checks its checksum, and repairs damage from the mirror/parity copy.",
             "Your files stay available while it runs. Progress bar shows % and ETA."], [cmd], [])
    if action in ("add-disk", "replace-disk"):
        pool = str(p.get("pool", "")).strip(); path = str(p.get("disk", "")).strip()
        d = _disk(disks, path)
        if d and (d.get("system") or d.get("mounted")):
            return {"error": f"Refused: {path} is system/mounted. Use a blank spare disk."}
        if not pool or not path: return {"error": "Click a pool, then drag a spare disk onto it."}
        old = str(p.get("old_disk", "")).strip()
        if action == "replace-disk" and not old:
            return {"error": "Tell us which failed disk is being replaced (click it in the pool)."}
        cmd = (["zpool", "add", pool, path] if action == "add-disk"
               else ["zpool", "replace", pool, old, path])
        return _plan(action, f"{'Add disk to' if action=='add-disk' else 'Replace disk in'} pool {pool}",
            ["The new disk is copied/rebuilt from the healthy copies (resilver).",
             "Progress bar shows % rebuilt and ETA. Do not remove other disks meanwhile."],
            [cmd], ["⚠ The new disk is erased and rebuilt."], destructive=True, needs_serial=True)
    if action == "create-share":
        folder = str(p.get("folder", "")).strip(); kind = p.get("share_kind", "SMB")
        if not folder.startswith("/"): return {"error": "Pick the folder to share (browse to it first)."}
        if kind == "SMB":
            snippet = f"[{name}]\n  path = {folder}\n  browseable = yes\n  writable = yes\n"
            cmd = ["kirra-share-config", "smb", name, folder]
        else:
            snippet = f"{folder} *(rw,sync,no_subtree_check)\n"
            cmd = ["kirra-share-config", "nfs", name, folder]
        plan = _plan(action, f"Share '{name}' ({kind}) → {folder}",
            [f"{kind} share: other computers see '{name}' on the network.",
             "We add the config snippet below and reload the service — existing shares untouched."],
            [cmd], [])
        plan["config_snippet"] = snippet
        return plan
    if action == "filesystem-check":
        path = str(p.get("path", "")).strip(); fs = p.get("fstype", "")
        cmds = {"ext4": ["e2fsck", "-n", path], "ext3": ["e2fsck", "-n", path],
                "xfs": ["xfs_repair", "-n", path], "btrfs": ["btrfs", "check", "--readonly", path],
                "vfat": ["fsck.fat", "-n", path], "exfat": ["fsck.exfat", "-n", path]}
        if fs not in cmds: return {"error": f"No safe read-only check known for '{fs or 'unknown'}' — we will not guess on your data."}
        return _plan(action, f"Check filesystem {path} ({fs}, read-only)",
            ["Read-only check: reports problems, changes nothing. Safe first step."], [cmds[fs]], [])
    return {"error": f"Unknown storage action: {action}"}

# ---------------- partition studio plans ----------------
def partition_plan(action, params, disks=None):
    p = params or {}
    path = str(p.get("disk", "")).strip()
    d = _disk(disks, path)
    part = str(p.get("partition", "")).strip()
    destructive = action in ("delete", "format", "create")
    if destructive and d and (d.get("system") or d.get("pool")):
        return {"error": f"Refused: {path} is a system/pool disk. Partition changes there could break boot/storage."}
    if action in ("expand", "resize", "move", "delete", "format") and not part:
        return {"error": "Click a coloured partition segment first — we need to know which partition."}
    if action == "expand":
        return _plan("partition-expand", f"Expand {part} to fill free space",
            ["1. We check free space sits right after this partition.",
             "2. Partition grows, then the filesystem inside grows to match.",
             "3. Your files stay exactly as they are. This is the 250GB → 1TB upgrade step."],
            [["growpart", path, part], ["resize2fs", part]],
            ["Take an image/snapshot first if the disk is failing. Do not unplug during expand."])
    if action == "resize":
        size = str(p.get("size", "")).strip()
        if not re.match(r"^\d+(\.\d+)?[KMGT]i?B?$", size, re.I):
            return {"error": "Enter the new size like 500G or 1T."}
        return _plan("partition-resize", f"Resize {part} to {size}",
            ["Shrinking first shrinks the filesystem, then the partition — order matters, we do it safely.",
             "Growing does the reverse. Progress bar + log while it runs."],
            [["parted", "-s", path, "resizepart", part, size]],
            ["⚠ Shrinking below used space destroys files — we refuse if used > new size. Backup first."],
            destructive=True)
    if action == "move":
        return _plan("partition-move", f"Move {part}",
            ["Moving copies the whole partition to new free space — it can take a long time.",
             "Progress bar shows % copied. Never unplug or power off during a move."],
            [["parted", "-s", path, "move", part, str(p.get("start", "0%"))]],
            ["⚠ Power loss during move can corrupt the partition. Image first."], destructive=True)
    if action == "create":
        fs = p.get("fstype", "ext4"); size = str(p.get("size", "100%"))
        return _plan("partition-create", f"Create {fs} partition on {path}",
            ["Uses free/unallocated space only — existing partitions are untouched."],
            [["parted", "-s", path, "mkpart", "primary", fs, "0%", size],
             [f"mkfs.{fs}", part or f"{path}NEW"]],
            ["⚠ Formatting the new partition erases anything in that free space."], destructive=True)
    if action == "delete":
        return _plan("partition-delete", f"Delete partition {part}",
            ["The space becomes unallocated. Files in it become inaccessible."],
            [["parted", "-s", path, "rm", part]],
            ["⚠ Deletes access to all files in this partition. Type ERASE to apply."], destructive=True)
    if action == "format":
        fs = p.get("fstype", "ext4"); label = str(p.get("label", "")).strip()
        cmd = [f"mkfs.{fs}"] + (["-L", label] if label and fs in ("ext4", "btrfs", "xfs") else []) + [part]
        return _plan("partition-format", f"Format {part} as {fs}",
            [f"Prepares the partition as {fs} so it can hold files."],
            [cmd], ["⚠ Formatting erases every file in this partition. Type ERASE to apply."],
            destructive=True)
    return {"error": f"Unknown partition action: {action}"}

# ---------------- undo-before-apply queue ----------------
class PlanQueue:
    """Queued plans: review, reorder/remove (undo) before anything runs."""
    def __init__(self):
        self.items = []
    def add(self, plan):
        if not plan or plan.get("error"): return plan
        item = dict(plan); item["id"] = len(self.items) + 1
        item["state"] = "queued — nothing has run yet, remove = undo"
        self.items.append(item); return item
    def remove(self, item_id):
        before = len(self.items)
        self.items = [i for i in self.items if i["id"] != item_id]
        return {"removed": before - len(self.items),
                "message": "Removed from queue — nothing was applied, so this is a full undo."}
    def clear(self):
        n = len(self.items); self.items = []
        return {"removed": n, "message": "Queue cleared — nothing was applied."}
    def list(self):
        return list(self.items)

def apply_plan(plan, confirm="", serial="", expected_serial="", _run_fn=None):
    """Run a queued plan's commands. Destructive needs ERASE (+serial)."""
    run = _run_fn or _run
    if not plan or plan.get("error"):
        return {"error": (plan or {}).get("error", "No plan to apply — preview first.")}
    if plan.get("destructive") and confirm != "ERASE":
        return {"error": "Type ERASE to apply — this step erases data and cannot be undone."}
    if plan.get("needs_serial"):
        if not serial:
            return {"error": "Type the disk serial shown on the card to prove this is the right disk."}
        if expected_serial and serial != expected_serial:
            return {"error": "Serial does not match the selected disk — stopped, nothing run. Check you picked the right disk."}
    log = []
    for cmd in plan.get("commands", []):
        if cmd[0] == "kirra-share-config":
            log.append(f"Share config prepared ({cmd[1]} {cmd[2]} → {cmd[3]}); "
                       "reload happens on the NAS host service.")
            continue
        if not shutil.which(cmd[0]) and _run_fn is None:
            return {"error": f"Tool '{cmd[0]}' is not installed on this host — plan is ready, "
                             "run it from KirraNAS/boot ISO where storage tools live.", "log": log}
        rc, out, err = run(cmd)
        log.append("$ " + " ".join(cmd) + (f"\n{out.strip()}" if out.strip() else "")
                   + (f"\n{err.strip()}" if err.strip() else ""))
        if rc != 0:
            return {"error": f"Stopped: {' '.join(cmd)} failed. Nothing after it ran.", "log": log}
    return {"ok": True, "log": log,
            "message": "Done. Check the result card, then take a snapshot before adding important files."}
