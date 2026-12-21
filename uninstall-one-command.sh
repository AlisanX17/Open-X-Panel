#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
if [[ $EUID -ne 0 ]]; then echo "Run as root."; exit 1; fi
if [[ -f /opt/open-x-panel/uninstall-panel.sh && -f /opt/open-x-panel/docker-compose.yml ]]; then
  exec bash /opt/open-x-panel/uninstall-panel.sh
elif [[ -x /opt/openx-remote-agent/uninstall-remote-openvpn.sh ]]; then
  exec bash /opt/openx-remote-agent/uninstall-remote-openvpn.sh
else
  echo "No Open-X Panel or dedicated Open-X Remote VPN installation was found."
  exit 1
fi
