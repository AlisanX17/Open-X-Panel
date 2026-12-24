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

ask_https_port(){ # 443, unless the forwarded services need it
  local default p; default="$(state_get HTTPS_PORT)"
  if [[ -z "$default" ]]; then
    for p in 443 8443 2443 9443 10443; do
      if ! forwards_port "$p" && ! [[ ",$PORTS," == *"=$p,"* ]]; then default="$p"; break; fi
    done
  fi
  ask HTTPS_PORT "HTTPS port of this server's website" "$default"
  valid_port "$HTTPS_PORT" || die "Invalid port."
}

require_free_web_port(){ # a reload does not report a failed bind, so check first
  local p
  for p in 80 "$HTTPS_PORT"; do
    if ss -H -lntp "sport = :$p" 2>/dev/null | grep -v '"nginx"' | grep -q .; then die "Port $p is used by another program."; fi
  done
}

fw_tunnel_port(){ # fw_tunnel_port PEER_IP
  local proto=tcp
  case "$TRANSPORT" in
    udp|kcp|quic) proto=udp ;;
    xdi) return 0 ;; # ICMP: BackPack manages its own rule
  esac
  fw_allow from "$1" to any port "$TUNNEL_PORT" proto "$proto"
}

save_state(){
  [[ -z "${HTTPS_PORT:-}" ]] || state_set HTTPS_PORT "$HTTPS_PORT"
  state_set ROLE "$1"; state_set RELAY_IP "$RELAY_IP"; state_set EXIT_IP "$EXIT_IP"
  state_set TUNNEL_PORT "$TUNNEL_PORT"; state_set PORTS "$PORTS"
}

print_token(){
  [[ -f "$SPEC_FILE" ]] || die "No tunnel on this server."
  printf '\n  PAIRING TOKEN (valid 24h; it contains the tunnel secret, treat it like a password):\n\n' >&2
  py pairing.py encode <"$SPEC_FILE"
  printf '\n  On the relay run:  bash install.sh   (choose 1)\n' >&2
}
