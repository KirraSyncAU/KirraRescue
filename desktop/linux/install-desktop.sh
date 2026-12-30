#!/usr/bin/env bash
# KirraRescue Linux tray install (per-user autostart + optional service).
set -euo pipefail
cd "$(dirname "$0")/../.."
echo "Tray needs GTK AppIndicator (GNOME/KDE):"
echo "  sudo apt install -y python3-gi gir1.2-ayatanaappindicator3-0.1 libnotify-bin"
install -d "$HOME/.config/autostart" "$HOME/.config/systemd/user" "$HOME/.local/share/icons"
cp assets/icon.png "$HOME/.local/share/icons/kirrarescue.png"
sed "s|/opt/kirrarescue|$PWD|g" desktop/linux/kirrarescue-tray.desktop > "$HOME/.config/autostart/kirrarescue-tray.desktop"
cp "$HOME/.config/autostart/kirrarescue-tray.desktop" "$HOME/.local/share/applications/kirrarescue.desktop" 2>/dev/null || { mkdir -p "$HOME/.local/share/applications"; cp "$HOME/.config/autostart/kirrarescue-tray.desktop" "$HOME/.local/share/applications/kirrarescue.desktop"; }
sed "s|/opt/kirrarescue|$PWD|g" desktop/linux/kirrarescue.service > "$HOME/.config/systemd/user/kirrarescue.service"
chmod +x desktop/linux/kirrarescue-tray.py
systemctl --user daemon-reload 2>/dev/null || true
echo "Installed. Start tray now:  ./desktop/linux/kirrarescue-tray.py"
echo "Local service (optional):   systemctl --user enable --now kirrarescue"
echo "Or connect to NAS Rescue from the tray menu. Opens http://127.0.0.1:8772 by default."
