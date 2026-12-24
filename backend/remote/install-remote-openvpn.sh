#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

NAME="${1:?name required}"
REQUESTED_PORT="${2:?port required}"
PROTO="${3:?protocol required}"
SUBNET="${4:?subnet required}"
PUBLIC_IP="${5:-}"
BLOCKED_PORTS="${6:-}"
STAGE_DIR="${7:-}"
OVPN_DIR="/etc/openvpn/server/openx"
EASYRSA_DIR="$OVPN_DIR/easy-rsa"
STATE_DIR="/var/lib/openx-agent/remote"
MGMT_PW="$OVPN_DIR/mgmt.pw"
TOKEN_FILE="/etc/openx-agent/remote-token"
AGENT_HOME="/opt/openx-remote-agent"
CREATED=0
OLD_FORWARD="$(sysctl -n net.ipv4.ip_forward 2>/dev/null || echo 0)"

cleanup_on_error() {
  rc=$?
  if [[ $rc -ne 0 && $CREATED -eq 1 ]]; then
    systemctl disable --now openx-remote-agent.service openx-remote-openvpn.service openx-remote-vpn-firewall.service >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/openx-remote-agent.service /etc/systemd/system/openx-remote-openvpn.service /etc/systemd/system/openx-remote-vpn-firewall.service
    systemctl daemon-reload >/dev/null 2>&1 || true
    if [[ -n "${PORT:-}" ]]; then iptables -D INPUT -p "$PROTO" --dport "$PORT" -j ACCEPT 2>/dev/null || true; fi
    if [[ -n "${SUBNET:-}" ]]; then
      iptables -D FORWARD -s "$SUBNET" -j ACCEPT 2>/dev/null || true
      iptables -t nat -D POSTROUTING -s "$SUBNET" ! -d "$SUBNET" -j MASQUERADE 2>/dev/null || true
    fi
    rm -rf "$OVPN_DIR" "$STATE_DIR" "$AGENT_HOME" "$STAGE_DIR"
    rm -f "$TOKEN_FILE" /etc/sysctl.d/99-openx-remote-vpn.conf
    sysctl -w "net.ipv4.ip_forward=$OLD_FORWARD" >/dev/null 2>&1 || true
    
  fi
  exit "$rc"
}
trap cleanup_on_error EXIT
trap 'exit 130' HUP INT TERM
trap '' PIPE

[[ "$NAME" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,40}$ ]] || { echo "invalid name"; exit 2; }
[[ "$REQUESTED_PORT" =~ ^[0-9]{1,5}$ ]] && ((REQUESTED_PORT>=1024 && REQUESTED_PORT<=65535)) || { echo "invalid port"; exit 2; }
[[ "$PROTO" == udp || "$PROTO" == tcp ]] || { echo "invalid protocol"; exit 2; }
python3 - "$SUBNET" <<'PY'
import ipaddress,sys
n=ipaddress.ip_network(sys.argv[1], strict=True)
assert n.version == 4 and 16 <= n.prefixlen <= 28
assert not n.overlaps(ipaddress.ip_network("10.8.0.0/24"))
PY
[[ -c /dev/net/tun ]] || { echo "کارت شبکه TUN روی این سرور فعال نیست؛ آن را از پنل ارائه‌دهنده سرور فعال کنید." >&2; exit 3; }
[[ "$STAGE_DIR" == /tmp/openx-remote-stage-* && -s "$STAGE_DIR/openx-agent.py" && -s "$STAGE_DIR/remote-rpc.py" && -s "$STAGE_DIR/uninstall-remote-openvpn.sh" ]] || { echo "Agent staging files missing."; exit 3; }

# Leftovers of an earlier installation: back them up and remove them, unless that VPN is serving users.
remove_leftovers() {
  local issued port proto subnet backup
  issued=0  # a half-finished installation may not have a PKI yet
  [[ ! -d "$EASYRSA_DIR/pki/issued" ]] || issued="$(find "$EASYRSA_DIR/pki/issued" -name '*.crt' ! -name server.crt | wc -l)"
  if ((issued > 0)) && systemctl is-active --quiet openx-remote-openvpn.service; then
    echo "روی این سرور یک VPN فعال با $issued کاربر از قبل نصب است و برای حفظ کاربران دست‌نخورده ماند. اگر آن را نمی‌خواهید، روی سرور خارج دستور systemctl stop openx-remote-openvpn را اجرا کنید و دوباره نصب بزنید (از آن بکاپ گرفته می‌شود)." >&2
    exit 3
  fi
  if [[ -d "$OVPN_DIR" ]]; then
    backup="/root/openx-vpn-backup-$(date +%Y%m%d-%H%M%S).tar.gz"
    tar -czf "$backup" -C / "${OVPN_DIR#/}" || { echo "گرفتن بکاپ از نصب قبلی ناموفق بود." >&2; exit 3; }
    echo "previous installation saved to $backup"
  fi
  systemctl disable --now openx-remote-agent.service openx-remote-openvpn.service openx-remote-vpn-firewall.service >/dev/null 2>&1 || true
  if [[ -f "$OVPN_DIR/server.conf" ]]; then
    port="$(awk '$1=="port"{print $2;exit}' "$OVPN_DIR/server.conf")"
    proto="$(awk '$1=="proto"{print $2;exit}' "$OVPN_DIR/server.conf")"; proto="${proto%-server}"
    subnet="$(awk '$1=="server"{print $2"/"$3;exit}' "$OVPN_DIR/server.conf")"
    iptables -D INPUT -p "$proto" --dport "$port" -j ACCEPT 2>/dev/null || true
    iptables -D FORWARD -s "$subnet" -j ACCEPT 2>/dev/null || true
    iptables -t nat -D POSTROUTING -s "$subnet" ! -d "$subnet" -j MASQUERADE 2>/dev/null || true
  fi
  rm -f /etc/systemd/system/openx-remote-{agent,openvpn,vpn-firewall}.service /etc/sysctl.d/99-openx-remote-vpn.conf "$TOKEN_FILE"
  rm -rf "$OVPN_DIR" "$STATE_DIR" "$AGENT_HOME"
  systemctl daemon-reload >/dev/null 2>&1 || true
  systemctl reset-failed openx-remote-agent.service openx-remote-openvpn.service openx-remote-vpn-firewall.service >/dev/null 2>&1 || true
}
for path in "$OVPN_DIR" "$STATE_DIR" "$AGENT_HOME" "$TOKEN_FILE" /etc/sysctl.d/99-openx-remote-vpn.conf /etc/systemd/system/openx-remote-{agent,openvpn,vpn-firewall}.service; do
  if [[ -e "$path" ]]; then remove_leftovers; break; fi
done
export DEBIAN_FRONTEND=noninteractive
dpkg --configure -a || true  # finish an interrupted earlier package installation
apt-get -o DPkg::Lock::Timeout=300 update || echo "apt update reported errors; continuing with the known package lists"
apt-get -o DPkg::Lock::Timeout=300 install -y openvpn easy-rsa iptables python3 iproute2 curl openssl
if [[ -z "$PUBLIC_IP" ]]; then PUBLIC_IP="$(curl -4fsS --connect-timeout 5 --max-time 10 https://api.ipify.org)"; fi
[[ "$PUBLIC_IP" =~ ^[0-9.]+$ ]] || { echo "public IPv4 detection failed"; exit 5; }

port_free() {
  [[ ",$BLOCKED_PORTS," != *",$1,"* ]] &&
  ! ss -H -lntu | awk '{print $5}' | grep -Eq "[:.]$1$"
}
PORT="$REQUESTED_PORT"
if ! port_free "$PORT"; then
  PORT=""
  for candidate in 1195 1196 1197 443 8443 10443 2083 2087 2096 2053 8448 2194 3194 $(seq 20000 20100); do
    if port_free "$candidate"; then PORT="$candidate"; break; fi
  done
  [[ -n "$PORT" ]] || { echo "No available OpenVPN port found."; exit 4; }
fi
MGMT_PORT=""
for candidate in $(seq 27505 27605); do
  if ! ss -H -lnt | awk '{print $4}' | grep -Eq "[:.]${candidate}$"; then MGMT_PORT="$candidate"; break; fi
done
[[ -n "$MGMT_PORT" ]] || { echo "No free management port found."; exit 6; }
echo "OPENX_SELECTED_PORT=$PORT"
echo "OPENX_SELECTED_MGMT_PORT=$MGMT_PORT"

CREATED=1
install -d -m 700 "$OVPN_DIR"
install -d -m 755 "$STATE_DIR/run" "$AGENT_HOME"
install -m 755 "$STAGE_DIR/openx-agent.py" "$AGENT_HOME/openx-agent.py"
install -m 755 "$STAGE_DIR/remote-rpc.py" "$AGENT_HOME/remote-rpc.py"
install -m 755 "$STAGE_DIR/uninstall-remote-openvpn.sh" "$AGENT_HOME/uninstall-remote-openvpn.sh"
cp -a /usr/share/easy-rsa "$EASYRSA_DIR"
cd "$EASYRSA_DIR"
./easyrsa init-pki
EASYRSA_BATCH=1 ./easyrsa build-ca nopass
EASYRSA_BATCH=1 ./easyrsa build-server-full server nopass
./easyrsa gen-dh
./easyrsa gen-crl
openvpn --genkey secret "$OVPN_DIR/tc.key"
cp "$EASYRSA_DIR/pki/crl.pem" "$OVPN_DIR/crl.pem"
chmod 644 "$OVPN_DIR/crl.pem"
printf '%s\n' "$(openssl rand -hex 32)" > "$MGMT_PW"
chmod 600 "$MGMT_PW"

CLIENT_PROTO="$PROTO"
SERVER_PROTO="$PROTO"
if [[ "$PROTO" == tcp ]]; then CLIENT_PROTO="tcp-client"; SERVER_PROTO="tcp-server"; fi
cat > "$OVPN_DIR/client-common.txt" <<EOF
client
dev tun
proto ${CLIENT_PROTO}
remote ${PUBLIC_IP} ${PORT}
resolv-retry infinite
nobind
persist-key
persist-tun
remote-cert-tls server
auth-nocache
verb 3
EOF
NET="$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_network(sys.argv[1]).network_address)' "$SUBNET")"
MASK="$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_network(sys.argv[1]).netmask)' "$SUBNET")"
cat > "$OVPN_DIR/server.conf" <<EOF
port ${PORT}
proto ${SERVER_PROTO}
dev tun
topology subnet
server ${NET} ${MASK}
push "redirect-gateway def1 bypass-dhcp"
push "dhcp-option DNS 1.1.1.1"
ca ${EASYRSA_DIR}/pki/ca.crt
cert ${EASYRSA_DIR}/pki/issued/server.crt
key ${EASYRSA_DIR}/pki/private/server.key
dh ${EASYRSA_DIR}/pki/dh.pem
tls-crypt ${OVPN_DIR}/tc.key
crl-verify ${OVPN_DIR}/crl.pem
keepalive 10 120
persist-key
persist-tun
user nobody
group nogroup
management 127.0.0.1 ${MGMT_PORT} ${MGMT_PW}
client-config-dir ${OVPN_DIR}/ccd
status ${STATE_DIR}/status.log
verb 3
EOF
install -d -m 755 "$OVPN_DIR/ccd"
chmod 600 "$OVPN_DIR/server.conf"
# OpenVPN runs as nobody after start: it must still reach crl.pem and ccd/ (revoke, disable)
chmod 711 "$OVPN_DIR"
chmod 755 "$OVPN_DIR/ccd"
chmod o+x /etc/openvpn /etc/openvpn/server
sysctl -w net.ipv4.ip_forward=1 >/dev/null
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-openx-remote-vpn.conf
# Insert our own copies even if identical rules pre-exist; the uninstaller removes
# exactly one copy, leaving any pre-existing rule intact.
iptables -I INPUT 1 -p "$PROTO" --dport "$PORT" -j ACCEPT
iptables -I FORWARD 1 -s "$SUBNET" -j ACCEPT
iptables -t nat -I POSTROUTING 1 -s "$SUBNET" ! -d "$SUBNET" -j MASQUERADE

cat > /etc/systemd/system/openx-remote-openvpn.service <<EOF
[Unit]
Description=Open X Panel dedicated OpenVPN server
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
ExecStart=/usr/sbin/openvpn --config ${OVPN_DIR}/server.conf
Restart=on-failure
RestartSec=3
CapabilityBoundingSet=CAP_IPC_LOCK CAP_NET_ADMIN CAP_NET_BIND_SERVICE CAP_NET_RAW CAP_SETGID CAP_SETUID CAP_SETPCAP CAP_SYS_CHROOT CAP_DAC_OVERRIDE CAP_AUDIT_WRITE
NoNewPrivileges=true
[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/openx-remote-vpn-firewall.service <<EOF
[Unit]
Description=Open X Panel VPN firewall rules
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c '/usr/sbin/iptables -C INPUT -p ${PROTO} --dport ${PORT} -j ACCEPT 2>/dev/null || /usr/sbin/iptables -I INPUT 1 -p ${PROTO} --dport ${PORT} -j ACCEPT'
ExecStart=/bin/sh -c '/usr/sbin/iptables -C FORWARD -s ${SUBNET} -j ACCEPT 2>/dev/null || /usr/sbin/iptables -I FORWARD 1 -s ${SUBNET} -j ACCEPT'
ExecStart=/bin/sh -c '/usr/sbin/iptables -t nat -C POSTROUTING -s ${SUBNET} ! -d ${SUBNET} -j MASQUERADE 2>/dev/null || /usr/sbin/iptables -t nat -A POSTROUTING -s ${SUBNET} ! -d ${SUBNET} -j MASQUERADE'
[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/openx-remote-agent.service <<EOF
[Unit]
Description=Open X Panel Remote OpenVPN Agent
After=network-online.target openx-remote-openvpn.service
Wants=network-online.target
[Service]
Type=simple
Environment=OPENX_OVPN_DIR=${OVPN_DIR}
Environment=OPENX_EASYRSA_DIR=${EASYRSA_DIR}
Environment=OPENX_STATE_DIR=${STATE_DIR}
Environment=OPENX_SOCKET=${STATE_DIR}/run/agent.sock
Environment=OPENX_TOKEN_FILE=${TOKEN_FILE}
Environment=OPENX_MGMT_PORT=${MGMT_PORT}
Environment=OPENX_MGMT_PW_FILE=${MGMT_PW}
ExecStart=/usr/bin/python3 ${AGENT_HOME}/openx-agent.py
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectHome=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=${OVPN_DIR} ${STATE_DIR}
[Install]
WantedBy=multi-user.target
EOF
install -d -m 700 /etc/openx-agent
python3 - <<'PY'
import secrets,pathlib
p=pathlib.Path('/etc/openx-agent/remote-token')
if not p.exists(): p.write_text(secrets.token_hex(32)+'\n')
p.chmod(0o600)
PY
systemctl daemon-reload
systemctl enable --now openx-remote-vpn-firewall.service openx-remote-openvpn.service openx-remote-agent.service
sleep 4  # a bad start shows up a moment later, not immediately
for unit in openx-remote-openvpn.service openx-remote-agent.service; do
  systemctl is-active --quiet "$unit" || { journalctl -u "$unit" -n 15 --no-pager >&2 || true; echo "$unit did not stay running" >&2; exit 7; }
done
echo "OPENX_REMOTE_VPN_READY"
rm -rf "$STAGE_DIR"
CREATED=0
trap - EXIT
