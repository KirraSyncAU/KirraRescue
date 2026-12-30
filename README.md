# KirraRescue — bootable live rescue ISO

**Boot from USB, rescue the disk. No subscription, no limitations.**

KirraRescue is the bootable live ISO companion to
[KirraDisk](https://github.com/KirraSyncAU/KirraDisk), part of
[KirraSyncAU](https://github.com/KirraSyncAU). One engine, two delivery
forms: KirraDisk is the installed app (also bundled in KirraNAS OS),
KirraRescue is the standalone rescue USB/ISO you boot when a machine will
not start or a disk is failing.

> **Status: planning / Phase 4 of the KirraDisk roadmap.** The KirraDisk
> engine comes first (health, imaging and clone shipped in KirraDisk
> v0.2.0); this repo will package it in rescue mode. No ISO is published
> yet — nothing here is ready to download.

## What it will do

- Boot **BIOS + UEFI**, on **64-bit (amd64, full)** and **32-bit (i386,
  limited mode with warning/disclaimer)** hardware.
- Run from RAM/USB, **never auto-mount disks**, and open the KirraDisk
  graphical UI locally or over the LAN.
- **Disk health** — Good / Caution / Bad verdict with plain-English
  reasons, SMART/NVMe detail, temperature, power-on hours, self-tests,
  read-only surface scan with a visual sector map.
- **Imaging, cloning and restore** — whole-disk/partition capture,
  failing-disk rescue mode (readable areas first, resume, bad-area
  report), compression, checksums, verify, browse/extract, restore and
  disk-to-disk clone.
- **Partition studio** — create/delete/format/label, resize/move,
  split/merge, MBR ↔ GPT conversion with preflight, partition-table
  backup/restore, filesystem check/repair.
- **Boot repair** — detect BIOS/UEFI and EFI System Partition, repair
  GRUB/EFI/MBR boot, fix fstab UUIDs, back up boot sectors first.
- **Data recovery** — deleted-file and lost-partition recovery, file
  carving with preview. Golden rule: **image first, recover from the
  image, never write recovered files back to the source disk.**
- **Forensics mode** (later, explicit) — write-block acquisition,
  hashes, chain-of-custody log, signed reports. Use only on devices you
  own or are authorised to examine.

## Safety first

- Read-only by default; every destructive job shows source and
  destination identity (model + serial + size) and needs typed
  confirmation.
- Refuses source = destination, the live rescue USB itself, and mounted
  pool members.
- Software cannot physically repair bad sectors. KirraRescue maps them,
  rescues readable data first, and recommends replacement when errors
  grow — it never promises repair.
- Encrypted volumes open only with the owner's key/password/recovery
  key. No password bypass.

## Roadmap

See [docs/PLAN.md](docs/PLAN.md) for the phased plan shared with
KirraDisk.

## ⬇ Agent / ISO download

**Planning stage: no KirraRescue ISO or agent exists yet — there
is nothing to download, and no placeholder binary/ISO is
offered.**

When KirraRescue ships, downloads will follow the Kirra agent
download standard (see KirraNAS `docs/agent-download-standard.md`):
the Rescue boot ISO (and any deployment agent in it, which
auto-discovers deployment servers and connects by login or token)
listed with version, SHA-256 computed from the real built file,
size, and boot/install steps, in the portal's **Integrations →
Agent download** section and on GitHub releases. No ISO/binary is
committed to GitHub; a file is downloadable from a portal only
when the real built file is placed in `agent-downloads/`,
otherwise the build/source route is linked. Nothing is published
until it boots and works on real hardware.

## Help → About

KirraRescue is planning-stage: there is no ISO or UI yet. When the UI ships it will follow the Kirra standard: **❓ Help →
⭐ About** inside Help (no separate About tab), small version in the
header/footer clicking through to About, and Copy system info
(version + browser only, no passwords or tokens). Until then this section
is the About page:

- **Version/build:** no release yet (planning) — see
  [releases/updates](https://github.com/KirraSyncAU/KirraRescue/releases) and
  [changelog](https://github.com/KirraSyncAU/KirraRescue/blob/main/CHANGELOG.md)
- **Repository:** [github.com/KirraSyncAU/KirraRescue](https://github.com/KirraSyncAU/KirraRescue) ·
  **Organisation:** [github.com/KirraSyncAU](https://github.com/KirraSyncAU)
- **Report an issue:** [github.com/KirraSyncAU/KirraRescue/issues](https://github.com/KirraSyncAU/KirraRescue/issues)
  — include your OS/browser and what you expected; never include passwords or tokens
- **Credit:** concept, idea and project management — **Rasel Mahmud**
  (founder); developers **Ashi and Arizrah** on his team
- **Licence:** MIT · **Copyright contact:** KirraSyncAU@gmail.com

## About KirraSyncAU

KirraSyncAU builds open, secure, subscription-free software. KirraRescue
is led by founder **Rasel Mahmud** — concept, product vision and project
management — with development executed by **Ashi and Arizrah** as part of
the KirraSyncAU team.

Licence: MIT (see [LICENSE](LICENSE)). Upstream open-source tools are
credited and used unmodified where possible; they remain under their own
licences. Copyright contact: **KirraSyncAU@gmail.com**
(see [COPYRIGHT.md](COPYRIGHT.md)).
