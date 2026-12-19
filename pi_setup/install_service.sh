#!/bin/sh
# Run once on the Pi:  sudo sh pi_setup/install_service.sh
# Edit User= and the two paths in mirror-server.service first if your username or folder differ.
set -e
here=$(dirname "$0")
install -m 644 "$here/mirror-server.service" /etc/systemd/system/mirror-server.service
systemctl daemon-reload
systemctl enable --now mirror-server.service
echo "Installed. Check it:  systemctl status mirror-server   |   logs:  journalctl -u mirror-server -f"
