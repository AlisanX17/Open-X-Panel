#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
OVPN_DIR="/etc/openvpn/server/openx"
STATE_DIR="/var/lib/openx-agent/remote"
AGENT_HOME="/opt/openx-remote-agent"
TOKEN_FILE="/etc/openx-agent/remote-token"
[[ $EUID -eq 0 ]] || { echo "Run as root."; exit 1; }
[[ -d "$OVPN_DIR" && -f "$OVPN_DIR/server.conf" ]] || { echo "Dedicated Open-X remote VPN installation not found."; exit 1; }
read -r -p "Type REMOVE-OPENX-REMOTE-VPN to remove only the dedicated Open-X VPN instance: " CONFIRM
[[ "$CONFIRM" == "REMOVE-OPENX-REMOTE-VPN" ]] || { echo "Cancelled."; exit 0; }
PORT="$(awk '$1=="port"{print $2;exit}' "$OVPN_DIR/server.conf")"
PROTO="$(awk '$1=="proto"{print $2;exit}' "$OVPN_DIR/server.conf")"
SUBNET="$(awk '$1=="server"{print $2;exit}' "$OVPN_DIR/server.conf")"
case "$PROTO" in tcp-server) PROTO=tcp;; udp) PROTO=udp;; *) echo "Unknown protocol; refusing firewall cleanup."; exit 1;; esac
systemctl disable --now openx-remote-agent.service openx-remote-openvpn.service openx-remote-vpn-firewall.service 2>/dev/null || true
iptables -D INPUT -p "$PROTO" --dport "$PORT" -j ACCEPT 2>/dev/null || true
MASK="$(awk '$1=="server"{print $3;exit}' "$OVPN_DIR/server.conf")"
NETWORK="$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_network(sys.argv[1]+"/"+sys.argv[2]))' "$SUBNET" "$MASK" 2>/dev/null || echo "$SUBNET")"
iptables -D FORWARD -s "$NETWORK" -j ACCEPT 2>/dev/null || true
iptables -D FORWARD -d "$NETWORK" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || true
iptables -t nat -D POSTROUTING -s "$NETWORK" ! -d "$NETWORK" -j MASQUERADE 2>/dev/null || true
rm -f /etc/systemd/system/openx-remote-agent.service /etc/systemd/system/openx-remote-openvpn.service /etc/systemd/system/openx-remote-vpn-firewall.service
rm -f /etc/sysctl.d/99-openx-remote-vpn.conf "$TOKEN_FILE"
rm -rf "$OVPN_DIR" "$STATE_DIR" "$AGENT_HOME"
systemctl daemon-reload
systemctl reset-failed openx-remote-agent.service openx-remote-openvpn.service openx-remote-vpn-firewall.service 2>/dev/null || true
echo "OPENX_REMOTE_VPN_REMOVED"
echo "OpenVPN packages and all unrelated OpenVPN/BackPack services were left installed and untouched."
