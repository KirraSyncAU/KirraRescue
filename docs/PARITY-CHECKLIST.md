# KirraRescue v1 parity checklist
Included: SOP dashboard/tabs/starred submenu/dock/task bar; Log Viewer journal
(what/actioned/by whom/result); disk detection internal SATA/SAS/NVMe + USB HDD/SSD/flash/enclosure + SD/MMC + virtual (loop/ram expert), badges/protection, rescan+hotplug auto-refresh+journal, USB SMART SAT fallback, surface scan entry;
SMART verdict plain English; partition view; read-only browse/extract;
image job (ddrescue when present) + clone job with progress/log, typed ERASE,
source!=destination/system/mounted/smaller refused; own login, SSO token,
ACL allow/deny; Help→About; icon branding; NAS catalog + gate; ISO variant.
Data recovery scan v1 included (carver + lost-partition candidates, live
results/preview/pause/resume/session, recover-to-different-disk + report;
no partition-table write yet). Windows native engine included v0.2.0 (detection/SMART/browse/recovery
raw/VSS plan+clone/partition plans/benchmark/TRIM/wipe cert; hardware
test pending). KirraBoot drag-and-drop multiboot USB included v0.3.0 (visible
KIRRA_ISOS + /ISO folder + README by default, drag ISOs in Explorer/
Finder, GRUB boot-time auto-scan of /ISO incl subfolders/spaces, app
hotplug detect + saved-menu sync fallback preserving ISOs, drag-drop
upload progress/checksum, free space, persistence sidecar, create-write
apply Linux verified + Windows admin honest-partial; signed Secure Boot
shim + wimboot + hardware boot proof deferred/pending Rasel).
Deferred (labelled, not faked): Linux partition studio write ops; boot
repair apply; virtual RAID; sector editor; multicast deploy (KirraDeploy).

- ISO slim base: basic NAS + storage, Rescue default, heavy defaults App Store choice only (Rasel, 30 Dec 2026).

- Desktop tray Windows (EXE/MSI scripts, build pending Windows) + Linux (.deb built, tray GUI desktop test pending); browser-open, connect-server remembered, local start/stop, About.

- [x] Pre-Install Checklist (name/agent/Intune hash/apps) v0.4.0 — guide docs/PREINSTALL.md; Windows hardware proof pending Rasel test.

Architecture focus (Rasel, 30 Dec 2026): **64-bit only** for KirraRescue/KirraDeploy/KirraCloud/OEM/Windows apps; KirraNAS 32-bit i386 is the sole exception for now. No i386 Rescue/Deploy ISO work; Rescue ISO future amd64 build on hub5 when Rasel says.
- [x] Image & Clone Restore from all disk images (0.4.7): IMG/raw/dd, ISO, VHD/VHDX, VMDK, VDI, QCOW/QCOW2, WIM/ESD/SWM, gzip/xz/zstd, split parts, Kirra manifest; library browse local/USB/NAS/Deploy, inspect partitions/filesystems, preview contents, destination model/serial/size, typed ERASE, expand larger, shrink-if-used-fits ack, boot-fix plan, checksum/progress/ETA/log, source untouched, system/pool/mounted/source-on-dest refused, convert between formats (qemu-img/wimlib where needed, plain message if tool missing).
