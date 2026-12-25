# KirraDisk expansion + KirraRescue live ISO — plan

**Concept, idea and project management:** Rasel Mahmud
**Developers:** Ashi and Arizrah, AI assistants on Rasel's team
**Contact:** KirraSyncAU@gmail.com
**Status:** approved 25 Dec 2026. KirraDisk is clean-room/original; no
third-party code, branding, icons, text or UI copying. Upstream
open-source tools are credited and used unmodified where possible.

## Shape

1. **KirraDisk** (existing repo) is the complete disk-management app:
   disk/partition basics, format/mount/fsck, SMART health, wipe,
   ZFS/Btrfs managers, system-disk protection, and now health +
   imaging/clone.
2. **KirraRescue** (this repo) is the bootable live ISO: it packages
   KirraDisk in rescue mode, boots BIOS + UEFI on amd64 and i386, runs
   from RAM/USB, does not auto-mount disks, and opens the same graphical
   UI locally or over the LAN.
3. KirraNAS bundles KirraDisk; KirraRescue is the standalone rescue
   USB/ISO. One engine, two delivery forms.

## Phases

- **Phase 1 — Health + imaging core (KirraDisk v0.2.0, shipped):**
  health dashboard/history/alerts, surface scan map, disk/partition
  image capture/restore/clone with failing-disk rescue mode and
  used-block imaging, verify, browse/extract, network destinations.
- **Phase 2 — Partition studio:** queued resize/move/split/merge/
  allocate, MBR ↔ GPT, partition-table backup/restore, LVM/mdadm/LUKS,
  filesystem check/repair preflight.
- **Phase 3 — Recovery:** lost partition, deleted/formatted/RAW
  recovery, carving with preview, RAID virtual reconstruction,
  recovery reports.
- **Phase 4 — Boot + rescue ISO (this repo):** BIOS/UEFI amd64+i386
  ISO, GRUB/EFI/MBR repair, USB creator, RAM mode, LAN UI.
- **Phase 5 — Forensics:** case management, write-block acquisition,
  hashes/chain of custody, timeline/artefacts, signed reports.
- **Later:** incremental image chains, deeper Storage Spaces/APFS
  support, fleet management.

## Safety architecture (non-negotiable)

- Read-only by default; every destructive job starts with source and
  destination identity: model + serial + size + transport + layout.
- Refuse source = destination, live/rescue USB, system disk (unless
  booted from rescue media and explicitly selected), mounted pool
  members and disks with open files.
- Typed confirmation using disk serial or `ERASE /dev/<disk>`.
- Preflight: backup exists, destination capacity, power warning, SMART
  verdict, filesystem shrink limits, boot-mode impact.
- Automatic partition-table + boot-sector backup before partition/boot
  changes; operation journal for interrupted jobs.
- Progress bar, stage, speed, ETA, log, pause/cancel semantics per
  operation; no silent long jobs.
- Normal-user mode hides sector editor/raw commands; Expert mode is
  explicit and audit-logged.
- 64-bit is the full base. The 32-bit rescue ISO gets health,
  partition, imaging/clone, boot repair and basic recovery the hardware
  can handle, with a warning/disclaimer for heavy carving, forensics
  and large-image compression.

## Honest wording

Software cannot repair physically damaged sectors. KirraDisk/KirraRescue
identify and map unreadable/slow sectors, rescue readable data first,
run drive self-tests, and — only on a disk the user accepts erasing —
write-test so firmware can reallocate pending sectors, then re-check
SMART. Replacement is recommended when pending/reallocated/uncorrectable
counts grow. Encrypted volumes open only with the owner's key; there is
no password bypass feature.

Every release states its tested scope honestly: QEMU/loop-device tests
are not real-disk proof; destructive paths need spare-disk hardware
tests before they are called ready.
