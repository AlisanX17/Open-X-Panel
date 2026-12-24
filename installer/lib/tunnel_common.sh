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

check_tunnel_listener_port(){ # check the host that accepts the tunnel before BackPack reports a vague bind error
  local transport="$1" port="$2" scan="-lntp" listeners
  case "$transport" in udp|kcp|quic) scan="-lunp" ;; xdi) return 0 ;; esac
  listeners="$(ss -H "$scan" "sport = :$port" 2>/dev/null || true)"
  [[ -z "$listeners" ]] || die "Tunnel port $port is already used by another listener: ${listeners//$'\n'/; }. Choose a free tunnel port."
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
  [[ "$HTTPS_PORT" != 80 ]] || die "HTTPS cannot use TCP port 80; HTTP-01 needs it for domain validation."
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

fw_tunnel_port(){ # fw_tunnel_port PEER_IP
  local proto=tcp
  case "$TRANSPORT" in
    udp|kcp|quic) proto=udp ;;
    xdi) return 0 ;; # ICMP: BackPack manages its own rule
  esac
  fw_allow from "$1" to any port "$TUNNEL_PORT" proto "$proto"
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
