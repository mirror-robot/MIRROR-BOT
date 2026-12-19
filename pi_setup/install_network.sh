#!/bin/sh
# Run once on the Pi:  sudo sh pi_setup/install_network.sh
set -e
here=$(dirname "$0")
install -m 755 "$here/90-mirror-network" /etc/NetworkManager/dispatcher.d/90-mirror-network
echo "Installed. Reconnect the Wi-Fi (or reboot) and check:  hostname -I   (it should list an address ending in .11)"
