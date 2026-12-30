#!/usr/bin/env bash
# Build kirrarescue_<version>_all.deb (app + tray). Run from repo root.
set -euo pipefail
cd "$(dirname "$0")/../.."
VER=$(cat VERSION); PKG=$(mktemp -d)/kirrarescue
install -d "$PKG/DEBIAN" "$PKG/opt/kirrarescue/assets" "$PKG/opt/kirrarescue/desktop/linux" \
  "$PKG/usr/share/applications" "$PKG/etc/xdg/autostart" "$PKG/usr/lib/systemd/user" "$PKG/usr/bin"
cp app.py recovery.py windows_engine.py boot_usb.py preinstall.py preinstall_images.py preinstall_drivers.py preinstall_kirraapps.py preinstall_essential8.py preinstall_kirrasecure.py postinstall.py oem_builder.py storage_module.py image_restore.py browse_sources.py windows_iso.py portable_package.py VERSION README.md LICENSE "$PKG/opt/kirrarescue/"
cp assets/icon.png assets/boot-icon.png "$PKG/opt/kirrarescue/assets/"
cp desktop/tray_core.py "$PKG/opt/kirrarescue/desktop/"
cp desktop/linux/kirrarescue-tray.py "$PKG/opt/kirrarescue/desktop/linux/"
cp desktop/linux/kirrarescue-tray.desktop "$PKG/etc/xdg/autostart/"
cp desktop/linux/kirrarescue-tray.desktop "$PKG/usr/share/applications/kirrarescue.desktop"
cp desktop/linux/kirrarescue.service "$PKG/usr/lib/systemd/user/"
ln -s /opt/kirrarescue/desktop/linux/kirrarescue-tray.py "$PKG/usr/bin/kirrarescue-tray"
chmod +x "$PKG/opt/kirrarescue/desktop/linux/kirrarescue-tray.py"
cat > "$PKG/DEBIAN/control" <<CTL
Package: kirrarescue
Version: $VER
Section: admin
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-ayatanaappindicator3-0.1, libnotify-bin
Recommends: smartmontools, gddrescue, testdisk, python3-pil
Maintainer: Rasel Mahmud <KirraSyncAU@gmail.com>
Description: KirraRescue storage rescue with tray icon
 Tray icon opens KirraRescue in the browser (local service or
 connected KirraNAS/Rescue server). Concept/founder/project
 management: Rasel Mahmud. Developers: Ashi and Arizrah. MIT.
CTL
mkdir -p downloads
dpkg-deb --build --root-owner-group "$PKG" "downloads/kirrarescue_${VER}_all.deb"
sha256sum "downloads/kirrarescue_${VER}_all.deb"
