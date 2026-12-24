# shellcheck shell=bash
# Helpers shared by both roles.
forwards_port(){ # is port $1 one of the forwarded (listen) ports?
  local range
  for range in $(py pairing.py ranges <<<"$SPEC"); do
    if (($1 >= ${range%:*} && $1 <= ${range#*:})); then return 0; fi
  done
  return 1
}

check_reserved_ports(){ # check_reserved_ports TUNNEL_RESERVED FORWARD_RESERVED   (space separated)
  local p
  for p in $1; do [[ "$TUNNEL_PORT" != "$p" ]] || die "Tunnel port $p is reserved on this server."; done
  for p in $2; do
    if forwards_port "$p"; then die "Forwarded port $p is reserved on this server (SSH, web or panel API)."; fi
  done
}

tunnel_protos(){ # tunnel_protos TRANSPORT: what the accepting end really listens on
  case "$1" in
    udp) echo "tcp udp" ;; # TCP control channel plus UDP data: both must be free and open
    kcp|quic) echo udp ;;
    xdi) ;; # ICMP
    *) echo tcp ;;
  esac
}

# Listeners on PROTO/PORT that are not ours. OWN is a fixed string from our process command line
# (or, for OpenVPN, the process name shown by ss), so a re-install does not trip over itself.
foreign_listeners(){ # foreign_listeners tcp|udp PORT [OWN]
  local scan=-lntp line pid own="${3:-}" mine
  [[ "$1" != udp ]] || scan=-lunp
  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    mine=""
    if [[ -n "$own" ]]; then
      [[ "$line" != *"\"$own\""* ]] || mine=1
      for pid in $(grep -o 'pid=[0-9]*' <<<"$line" | cut -d= -f2); do
        if tr '\0' ' ' 2>/dev/null <"$R/proc/$pid/cmdline" | grep -qF -- "$own"; then mine=1; fi
      done
    fi
    [[ -n "$mine" ]] || printf '%s\n' "$line"
  done < <(ss -H "$scan" "sport = :$2" 2>/dev/null || true)
}

check_tunnel_listener_port(){ # check the host that accepts the tunnel before BackPack reports a vague bind error
  local transport="$1" port="$2" proto listeners
  for proto in $(tunnel_protos "$transport"); do
    listeners="$(foreign_listeners "$proto" "$port" /etc/backpack/openx.toml)"
    [[ -z "$listeners" ]] || die "Tunnel port $port/$proto is already used by another listener: ${listeners//$'\n'/; }. Choose a free tunnel port."
  done
}

tunnel_uses(){ # tunnel_uses PROTO PORT: does the relay accept the tunnel on it?
  [[ "$MODE" == reverse && "$2" == "$TUNNEL_PORT" && " $(tunnel_protos "$TRANSPORT") " == *" $1 "* ]]
}

vpn_port_problem(){ # vpn_port_problem PROTO PORT: prints why OpenVPN cannot use it
  local proto="$1" port="$2"
  if [[ "$proto" == tcp ]]; then
    case "$port" in
      22) echo "it is the SSH port" ; return ;;
      80) echo "TCP 80 is needed for the certificate" ; return ;;
      "$HTTPS_PORT") echo "it is the panel HTTPS port" ; return ;;
      "${OPENX_API_PORT:-8765}") echo "it is the panel API port" ; return ;;
      7505) echo "it is the OpenVPN management port" ; return ;;
    esac
  fi
  if tunnel_uses "$proto" "$port"; then echo "the BackPack tunnel listens on it"; return; fi
  [[ -z "$(foreign_listeners "$proto" "$port" openvpn)" ]] || echo "another program is listening on it"
}

# Decide (new server) or read (existing server) the OpenVPN endpoint before anything is installed.
plan_vpn_endpoint(){
  local conf="$R/etc/openvpn/server/server.conf" proto default="" p problem
  if [[ -f "$conf" ]]; then
    [[ -x "$R/etc/openvpn/server/easy-rsa/easyrsa" ]] \
      || die "This OpenVPN server was not set up by the supported installer (Easy-RSA is missing). Nothing was changed."
    if grep -qE '^management[[:space:]]' "$conf" && ! grep -qE '^management[[:space:]]+127\.0\.0\.1[[:space:]]' "$conf"; then
      die "OpenVPN management must listen on 127.0.0.1 only. Nothing was changed."
    fi
    read_openvpn_settings
    VPN_PROTO="$LOCAL_VPN_PROTO" VPN_PORT="$LOCAL_VPN_PORT"
  else
    ask VPN_PROTO "OpenVPN protocol (udp or tcp)" udp
    case "$VPN_PROTO" in 1|udp) VPN_PROTO=udp ;; 2|tcp) VPN_PROTO=tcp ;; *) die "OpenVPN protocol must be udp or tcp." ;; esac
    for p in 1194 1195 1196 1197 2194 3194; do
      if [[ -z "$(vpn_port_problem "$VPN_PROTO" "$p")" ]]; then default="$p"; break; fi
    done
    ask VPN_PORT "OpenVPN port" "$default"
    valid_port "$VPN_PORT" || die "Invalid OpenVPN port."
    VPN_PORT=$((10#$VPN_PORT))
  fi
  problem="$(vpn_port_problem "$VPN_PROTO" "$VPN_PORT")"
  [[ -z "$problem" ]] || die "OpenVPN cannot use $VPN_PROTO/$VPN_PORT: $problem. Nothing was changed."
}

ensure_probe_port(){ # ensure_probe_port FIELD OWN [AVOID]: move a private probe port off a busy one
  local field="$1" own="$2" avoid="${3:-0}" port protos=tcp try p
  [[ "$TRANSPORT" != udp ]] || protos=udp
  [[ "$field" != probe_port ]] || protos="tcp udp" # the responder binds both
  for try in {1..20}; do
    port="$(py pairing.py get "$field" <<<"$SPEC")"
    if [[ "$port" != "$avoid" ]] && [[ -z "$(for p in $protos; do foreign_listeners "$p" "$port" "$own"; done)" ]]; then return 0; fi
    SPEC="$(py pairing.py repick "$field" "$avoid" <<<"$SPEC")" || die "Could not choose a health probe port."
  done
  die "No free private port for the tunnel health probe."
}

ask_https_port(){ # 443, unless the forwarded services, the tunnel or OpenVPN need it
  local default p taken="" conf="$R/etc/openvpn/server/server.conf"
  default="$(state_get HTTPS_PORT)"
  if [[ -f "$conf" ]] && grep -qE '^proto[[:space:]]+tcp' "$conf"; then taken="$(awk '$1=="port" {print $2; exit}' "$conf")"; fi
  if [[ -z "$default" ]]; then
    for p in 443 8443 2443 9443 10443; do
      if ! forwards_port "$p" && ! [[ ",$PORTS," == *"=$p,"* ]] && ! tunnel_uses tcp "$p" && [[ "$p" != "$taken" ]]; then default="$p"; break; fi
    done
  fi
  ask HTTPS_PORT "HTTPS port of this server's website" "$default"
  valid_port "$HTTPS_PORT" || die "Invalid port."
  [[ "$HTTPS_PORT" != 80 ]] || die "HTTPS cannot use TCP port 80; HTTP-01 needs it for domain validation."
  [[ "$HTTPS_PORT" != 22 && "$HTTPS_PORT" != "${OPENX_API_PORT:-8765}" && "$HTTPS_PORT" != 7505 ]] \
    || die "HTTPS port $HTTPS_PORT is reserved (SSH, panel API or OpenVPN management)."
}

require_free_web_port(){ # a reload does not report a failed bind, so check first
  local p listeners foreign
  for p in 80 "$HTTPS_PORT"; do
    listeners="$(ss -H -lntp "sport = :$p" 2>/dev/null || true)"
    foreign="$(printf '%s\n' "$listeners" | grep -v '"nginx"' | grep -q . && printf yes || true)"
    [[ -n "$foreign" ]] || continue
    if [[ "$p" == 80 ]]; then
      say "Stopping the process occupying TCP port 80 so Certbot can validate the domain."
      for attempt in {1..10}; do
        listeners="$(ss -H -lntp 'sport = :80' 2>/dev/null || true)"
        foreign="$(printf '%s\n' "$listeners" | grep -v '"nginx"' | grep -q . && printf yes || true)"
        [[ -n "$foreign" ]] || break
        if ((attempt == 1)); then fuser -k -TERM 80/tcp >/dev/null 2>&1 || true; fi
        if ((attempt == 4)); then fuser -k -KILL 80/tcp >/dev/null 2>&1 || true; fi
        sleep 1
      done
      [[ -z "$foreign" ]] || die "TCP port 80 is still occupied after stopping its listener. Stop the service that restarts it, then retry."
    else
      die "HTTPS port $p is used by another program. Stop it or choose a free panel HTTPS port."
    fi
  done
}

fw_tunnel_port(){ # fw_tunnel_port PEER_IP   (xdi is ICMP: BackPack manages its own rule)
  local proto
  for proto in $(tunnel_protos "$TRANSPORT"); do
    fw_allow from "$1" to any port "$TUNNEL_PORT" proto "$proto"
  done
}

save_state(){
  [[ "$1" != relay ]] || state_set HTTPS_PORT "$HTTPS_PORT"
  state_set ROLE "$1"; state_set RELAY_IP "$RELAY_IP"; state_set EXIT_IP "$EXIT_IP"
  state_set TUNNEL_PORT "$TUNNEL_PORT"; state_set PORTS "$PORTS"
}

print_token(){
  [[ -f "$SPEC_FILE" ]] || die "No tunnel on this server."
  printf '\n  PAIRING TOKEN (valid 24h; it contains the tunnel secret, treat it like a password):\n\n' >&2
  py pairing.py encode <"$SPEC_FILE"
  printf '\n  On the relay run:  bash install.sh   (choose 1)\n' >&2
}
