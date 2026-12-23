# shellcheck shell=bash
# Run the upstream installer interactively so its prompts use the operator's terminal.
install_openvpn_from_repo(){
  local ovpn="$R/etc/openvpn/server" script_dir script input=/dev/null
  if [[ -f "$ovpn/server.conf" && -x "$ovpn/easy-rsa/easyrsa" ]]; then
    say "OpenVPN from the upstream installer is already present."
    return 0
  fi
  txn_backup "$ovpn"
  if systemctl is-active --quiet openvpn-server@server.service; then
    txn_post systemctl restart openvpn-server@server.service
  else
    txn_undo systemctl stop openvpn-server@server.service
  fi
  script_dir="$(mktemp -d "${TMPDIR:-/tmp}/openx-openvpn.XXXXXX")" || die "Could not create a temporary directory for the OpenVPN installer."
  chmod 700 "$script_dir"
  txn_undo rm -rf -- "$script_dir"
  script="$script_dir/openvpn-install.sh"
  if [[ -n "${OPENX_OPENVPN_INSTALLER:-}" ]]; then
    cp -- "$OPENX_OPENVPN_INSTALLER" "$script" || die "Could not stage the test OpenVPN installer."
  else
    curl -fsSL --proto '=https' --retry 3 \
      "https://raw.githubusercontent.com/aminiyt1/openvpn-install/master/openvpn-install.sh" -o "$script" \
      || die "Could not download the OpenVPN installer from aminiyt1/openvpn-install."
  fi
  [[ "$(head -n 1 "$script")" == '#!/bin/bash' ]] || die "The downloaded OpenVPN installer is not a Bash script."
  chmod 700 "$script"
  if { : </dev/tty; } 2>/dev/null; then input=/dev/tty; fi
  say "Starting aminiyt1/openvpn-install. Follow its prompts to choose the VPN settings and first client."
  (umask 077; bash "$script" <"$input") || die "The upstream OpenVPN installer failed."
  [[ -f "$ovpn/server.conf" && -x "$ovpn/easy-rsa/easyrsa" ]] || die "The upstream installer finished without creating /etc/openvpn/server/server.conf and Easy-RSA."
  systemctl is-active --quiet openvpn-server@server.service || {
    warn "openvpn-server@server.service did not start. Recent service log:"
    journalctl -u openvpn-server@server.service -n 40 --no-pager >&2 || true
    die "The upstream OpenVPN installer did not leave its server service active."
  }
  rm -rf -- "$script_dir"
}

configure_openx_management(){
  local dir="$R/etc/openvpn/server" conf="$R/etc/openvpn/server/server.conf" mgmt_port=7505
  [[ -f "$conf" ]] || die "OpenVPN server.conf is missing after upstream installation."
  txn_backup "$conf"
  install -d -m 755 "$dir/ccd"
  if grep -qE '^management[[:space:]]' "$conf"; then
    mgmt_port="$(awk '$1=="management" {print $3; exit}' "$conf")"
    [[ "$mgmt_port" =~ ^[0-9]+$ ]] || die "OpenVPN management port is invalid."
    grep -qE '^management[[:space:]]+127\.0\.0\.1[[:space:]]' "$conf" || die "OpenVPN management must listen on 127.0.0.1 only."
    [[ -s "$dir/mgmt.pw" ]] || die "OpenVPN has a management directive but its expected mgmt.pw file is missing."
  else
    txn_backup "$dir/mgmt.pw"
    if [[ ! -s "$dir/mgmt.pw" ]]; then
      (umask 077; openssl rand -hex 32 >"$dir/mgmt.pw") || die "Could not create the OpenVPN management password."
    fi
    chmod 600 "$dir/mgmt.pw"
    printf '\nmanagement 127.0.0.1 %s %s/mgmt.pw\n' "$mgmt_port" "$dir" >>"$conf"
  fi
  grep -qE '^client-config-dir[[:space:]]' "$conf" || printf 'client-config-dir %s/ccd\n' "$dir" >>"$conf"
  LOCAL_MGMT_PORT="$mgmt_port"
  systemctl restart openvpn-server@server.service || die "Could not restart OpenVPN after enabling its local management interface."
  systemctl is-active --quiet openvpn-server@server.service || die "OpenVPN is not active after enabling its local management interface."
}

read_openvpn_settings(){
  local conf="$R/etc/openvpn/server/server.conf" address mask proto port
  read -r port proto < <(awk '$1=="port" {p=$2} $1=="proto" {t=$2} END {print p,t}' "$conf")
  read -r address mask < <(awk '$1=="server" {print $2,$3; exit}' "$conf")
  [[ "$port" =~ ^[0-9]+$ && "$port" -ge 1 && "$port" -le 65535 ]] || die "Could not read a valid OpenVPN port from server.conf."
  case "$proto" in udp|udp4|udp6) LOCAL_VPN_PROTO=udp ;; tcp-server|tcp|tcp4-server|tcp6-server) LOCAL_VPN_PROTO=tcp ;; *) die "Unsupported OpenVPN protocol in server.conf: $proto" ;; esac
  LOCAL_VPN_PORT="$port"
  LOCAL_VPN_SUBNET="$(python3 - "$address" "$mask" <<'PY'
import ipaddress,sys
try: print(ipaddress.ip_network(f"{sys.argv[1]}/{sys.argv[2]}", strict=False))
except ValueError: raise SystemExit(1)
PY
)" || die "Could not read the OpenVPN subnet from server.conf."
}
