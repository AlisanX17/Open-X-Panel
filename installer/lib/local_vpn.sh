# shellcheck shell=bash
# First-party provisioning of the relay's primary OpenVPN server.
local_mgmt_free_port(){
  local candidate
  if ! ss -H -lnt | awk '{print $5}' | grep -Eq "[:.]${LOCAL_MGMT_PORT}$"; then return 0; fi
  for candidate in $(seq 7506 7605); do
    if ! ss -H -lnt | awk '{print $5}' | grep -Eq "[:.]${candidate}$"; then LOCAL_MGMT_PORT="$candidate"; return 0; fi
  done
  die "No free local OpenVPN management port was found."
}

setup_local_vpn(){
  local ovpn="$R/etc/openvpn/server" conf="$R/etc/openvpn/server/server.conf"
  local mgmt_pw="$R/etc/openvpn/server/mgmt.pw" service iface changed=no mgmt_host candidate old_forward
  LOCAL_VPN_PORT=1194 LOCAL_VPN_PROTO=udp LOCAL_VPN_SUBNET=10.8.0.0/24 LOCAL_MGMT_PORT=7505
  LOCAL_MGMT_PW="$mgmt_pw"
  txn_backup "$R/var/lib/openx-agent"
  install -d -m 755 "$R/var/lib/openx-agent"
  if [[ -z "$R" && ! -c /dev/net/tun ]]; then
    modprobe tun >/dev/null 2>&1 || true
    [[ -c /dev/net/tun ]] || die "The kernel TUN device is unavailable; OpenVPN cannot start on this VPS."
  fi
  if [[ -e "$conf" || -e "$ovpn/easy-rsa/easyrsa" ]]; then
    [[ -f "$conf" && -x "$ovpn/easy-rsa/easyrsa" ]] || die "An incomplete local OpenVPN install exists at $ovpn; repair it before installing Open X."
    if [[ -f "$UNITS/openx-local-openvpn.service" ]]; then
      service=openx-local-openvpn.service
    else
      service=openvpn-server@server.service
      systemctl cat "$service" >/dev/null 2>&1 || service=openvpn@server.service
      systemctl cat "$service" >/dev/null 2>&1 || die "OpenVPN config exists but its systemd service was not found; refusing to start a competing server."
    fi
    LOCAL_VPN_PORT="$(awk '$1=="port" {print $2; exit}' "$conf")"; LOCAL_VPN_PORT="${LOCAL_VPN_PORT:-1194}"
    LOCAL_VPN_PROTO="$(awk '$1=="proto" {print $2; exit}' "$conf")"; LOCAL_VPN_PROTO="${LOCAL_VPN_PROTO:-udp}"
    [[ "$LOCAL_VPN_PROTO" == tcp-server ]] && LOCAL_VPN_PROTO=tcp
    LOCAL_VPN_SUBNET="$(awk '$1=="server" && $3=="255.255.255.0" {print $2 "/24"; exit}' "$conf")"
    valid_port "$LOCAL_VPN_PORT" && [[ "$LOCAL_VPN_PROTO" =~ ^(udp|tcp)$ && "$LOCAL_VPN_SUBNET" =~ ^10\.[0-9]+\.0\.0/24$ ]] || die "Existing OpenVPN settings are not supported by the panel (expected a valid UDP/TCP port and a 10.x.0.0/24 subnet)."
    txn_backup "$conf"
    install -d -m 755 "$ovpn/ccd"
    if ! grep -qE '^management[[:space:]]' "$conf"; then
      local_mgmt_free_port
      [[ -s "$mgmt_pw" ]] || openssl rand -hex 32 | write_file "$mgmt_pw" 600
      printf '\nmanagement 127.0.0.1 %s %s\nmanagement-client-user root\nmanagement-client-group root\n' "$LOCAL_MGMT_PORT" "$mgmt_pw" >>"$conf"
      changed=yes
    else
      mgmt_host="$(awk '$1=="management" {print $2; exit}' "$conf")"
      [[ "$mgmt_host" == 127.0.0.1 || "$mgmt_host" == localhost ]] || die "Existing OpenVPN management listener is not limited to localhost; secure it before installing the panel agent."
      LOCAL_MGMT_PORT="$(awk '$1=="management" {print $3; exit}' "$conf")"
      valid_port "$LOCAL_MGMT_PORT" || die "Existing OpenVPN management listener must use a valid TCP port."
      LOCAL_MGMT_PW="$(awk '$1=="management" {print $4; exit}' "$conf")"
      [[ "$LOCAL_MGMT_PW" =~ ^/[A-Za-z0-9_./-]+$ && -s "$LOCAL_MGMT_PW" ]] || die "Existing OpenVPN management password file is missing or has an unsupported path."
      chmod 600 "$LOCAL_MGMT_PW"
      if ! grep -qE '^management-client-user[[:space:]]+root([[:space:]]|$)' "$conf"; then printf '\nmanagement-client-user root\n' >>"$conf"; changed=yes; fi
      if ! grep -qE '^management-client-group[[:space:]]+root([[:space:]]|$)' "$conf"; then printf 'management-client-group root\n' >>"$conf"; changed=yes; fi
    fi
    "$PYTHON" -c 'import ipaddress,sys; n=ipaddress.ip_network(sys.argv[1], strict=True); assert n.version == 4 and n.prefixlen == 24 and str(n.network_address) == sys.argv[1].split("/")[0]' "$LOCAL_VPN_SUBNET" \
      || die "Existing OpenVPN subnet is not a valid IPv4 /24 network."
    if [[ "$changed" == yes ]]; then
      txn_post systemctl restart "$service"
      systemctl restart "$service" || die "Could not restart $service after enabling its local management interface."
      systemctl is-active --quiet "$service" || die "$service is not active after enabling the local management interface."
    fi
    say "Using existing local OpenVPN on $LOCAL_VPN_PORT/$LOCAL_VPN_PROTO; preserving its server configuration."
  else
    if ss -H -lntu | awk '{print $5}' | grep -Eq '[:.]1194$'; then
      LOCAL_VPN_PORT=""
      for candidate in $(seq 1195 1210) 443 8443 10443 $(seq 20000 20100); do
        if ! ss -H -lntu | awk '{print $5}' | grep -Eq "[:.]${candidate}$"; then LOCAL_VPN_PORT="$candidate"; break; fi
      done
      [[ -n "$LOCAL_VPN_PORT" ]] || die "No free OpenVPN listening port was found on this server."
      warn "UDP/1194 is occupied; selected free OpenVPN port $LOCAL_VPN_PORT/udp."
    fi
    local_mgmt_free_port
    [[ -x "$R/usr/share/easy-rsa/easyrsa" ]] || die "easy-rsa is missing after package installation."
    txn_backup "$ovpn"
    install -d -m 700 "$ovpn"
    cp -a "$R/usr/share/easy-rsa" "$ovpn/easy-rsa"
    (cd "$ovpn/easy-rsa" && ./easyrsa init-pki && EASYRSA_BATCH=1 ./easyrsa build-ca nopass && EASYRSA_BATCH=1 ./easyrsa build-server-full server nopass && ./easyrsa gen-dh && ./easyrsa gen-crl)
    openvpn --genkey secret "$ovpn/tc.key"
    install -m 644 "$ovpn/easy-rsa/pki/crl.pem" "$ovpn/crl.pem"
    install -d -m 755 "$ovpn/ccd"
    [[ -s "$mgmt_pw" ]] || openssl rand -hex 32 | write_file "$mgmt_pw" 600
    write_file "$conf" 600 <<CONF
port $LOCAL_VPN_PORT
proto udp
dev tun
topology subnet
server 10.8.0.0 255.255.255.0
push "redirect-gateway def1 bypass-dhcp"
push "dhcp-option DNS 1.1.1.1"
ca $ovpn/easy-rsa/pki/ca.crt
cert $ovpn/easy-rsa/pki/issued/server.crt
key $ovpn/easy-rsa/pki/private/server.key
dh $ovpn/easy-rsa/pki/dh.pem
tls-crypt $ovpn/tc.key
crl-verify $ovpn/crl.pem
keepalive 10 120
persist-key
persist-tun
user nobody
group nogroup
management 127.0.0.1 7505 $mgmt_pw
management-client-user root
management-client-group root
client-config-dir $ovpn/ccd
verb 3
CONF
    service=openx-local-openvpn.service
    write_file "$UNITS/$service" 644 <<UNIT
[Unit]
Description=Open X Panel local OpenVPN server
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
ExecStart=/usr/sbin/openvpn --config $conf
Restart=on-failure
RestartSec=3
CapabilityBoundingSet=CAP_NET_ADMIN CAP_SETUID CAP_SETGID CAP_SETPCAP
AmbientCapabilities=CAP_NET_ADMIN
NoNewPrivileges=true
[Install]
WantedBy=multi-user.target
UNIT
  fi
  if [[ ! -s "$ovpn/client-common.txt" ]]; then
    local client_proto=udp
    [[ "$LOCAL_VPN_PROTO" != tcp ]] || client_proto=tcp-client
    write_file "$ovpn/client-common.txt" 644 <<CLIENT
client
dev tun
proto $client_proto
remote $SELF_IP $LOCAL_VPN_PORT
resolv-retry infinite
nobind
persist-key
persist-tun
remote-cert-tls server
auth-nocache
verb 3
CLIENT
  fi
  iface="$(ip -4 route show default | awk 'NR==1 {for(i=1;i<=NF;i++) if($i=="dev") {print $(i+1); exit}}')"
  [[ "$iface" =~ ^[A-Za-z0-9_.:-]+$ ]] || die "Could not determine the default network interface for VPN forwarding."
  txn_backup "$R/etc/sysctl.d/99-openx-local-vpn.conf"
  printf 'net.ipv4.ip_forward=1\n' | write_file "$R/etc/sysctl.d/99-openx-local-vpn.conf" 644
  old_forward="$(sysctl -n net.ipv4.ip_forward 2>/dev/null || echo 0)"
  [[ "$old_forward" == 1 ]] || txn_undo sysctl -w "net.ipv4.ip_forward=$old_forward"
  sysctl -w net.ipv4.ip_forward=1 >/dev/null
  txn_backup "$UNITS/openx-local-vpn-firewall.service"
  write_file "$UNITS/openx-local-vpn-firewall.service" 644 <<UNIT
[Unit]
Description=Open X Panel local VPN firewall rules
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c '/usr/sbin/iptables -C INPUT -p $LOCAL_VPN_PROTO --dport $LOCAL_VPN_PORT -m comment --comment openx-local-vpn -j ACCEPT 2>/dev/null || /usr/sbin/iptables -I INPUT 1 -p $LOCAL_VPN_PROTO --dport $LOCAL_VPN_PORT -m comment --comment openx-local-vpn -j ACCEPT'
ExecStart=/bin/sh -c '/usr/sbin/iptables -C FORWARD -s $LOCAL_VPN_SUBNET -m comment --comment openx-local-vpn -j ACCEPT 2>/dev/null || /usr/sbin/iptables -I FORWARD 1 -s $LOCAL_VPN_SUBNET -m comment --comment openx-local-vpn -j ACCEPT'
ExecStart=/bin/sh -c '/usr/sbin/iptables -t nat -C POSTROUTING -s $LOCAL_VPN_SUBNET -o $iface ! -d $LOCAL_VPN_SUBNET -m comment --comment openx-local-vpn -j MASQUERADE 2>/dev/null || /usr/sbin/iptables -t nat -A POSTROUTING -s $LOCAL_VPN_SUBNET -o $iface ! -d $LOCAL_VPN_SUBNET -m comment --comment openx-local-vpn -j MASQUERADE'
ExecStop=/bin/sh -c '/usr/sbin/iptables -D INPUT -p $LOCAL_VPN_PROTO --dport $LOCAL_VPN_PORT -m comment --comment openx-local-vpn -j ACCEPT 2>/dev/null || true'
ExecStop=/bin/sh -c '/usr/sbin/iptables -D FORWARD -s $LOCAL_VPN_SUBNET -m comment --comment openx-local-vpn -j ACCEPT 2>/dev/null || true'
ExecStop=/bin/sh -c '/usr/sbin/iptables -t nat -D POSTROUTING -s $LOCAL_VPN_SUBNET -o $iface ! -d $LOCAL_VPN_SUBNET -m comment --comment openx-local-vpn -j MASQUERADE 2>/dev/null || true'
[Install]
WantedBy=multi-user.target
UNIT
  fw_allow "$LOCAL_VPN_PORT/$LOCAL_VPN_PROTO"
  unit_start openx-local-vpn-firewall.service
  [[ "$service" != openx-local-openvpn.service ]] || unit_start "$service"
  say "Local OpenVPN is configured on $LOCAL_VPN_PROTO/$LOCAL_VPN_PORT. Open this port in the provider firewall."
}
