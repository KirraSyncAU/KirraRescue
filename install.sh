#!/usr/bin/env bash
# KirraRescue native install (Debian/Ubuntu). Data: /srv/kirra-apps/kirrarescue
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run as root: sudo ./install.sh"; exit 1; }
apt-get update && apt-get install -y python3 python3-pil smartmontools gddrescue testdisk parted gdisk ntfs-3g exfatprogs dosfstools grub-efi-amd64-bin grub-pc-bin rclone
install -d /opt/kirrarescue/assets /srv/kirra-apps/kirrarescue
cp app.py recovery.py windows_engine.py boot_usb.py preinstall.py preinstall_images.py preinstall_drivers.py preinstall_kirraapps.py preinstall_essential8.py preinstall_kirrasecure.py postinstall.py oem_builder.py storage_module.py image_restore.py browse_sources.py windows_iso.py portable_package.py VERSION README.md LICENSE /opt/kirrarescue/; cp assets/icon.png assets/boot-icon.png /opt/kirrarescue/assets/
cat > /etc/systemd/system/kirrarescue.service <<'UNIT'
[Unit]
Description=KirraRescue storage rescue
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
User=root
Environment=KIRRARESCUE_DATA=/srv/kirra-apps/kirrarescue
ExecStart=/usr/bin/python3 /opt/kirrarescue/app.py --port 8772
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload; systemctl enable --now kirrarescue
echo "KirraRescue: http://$(hostname -I | awk '{print $1}'):8772 — create admin on first open."
