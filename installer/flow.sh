# The one installation flow. ROLE (relay|exit) only decides the steps that really differ.

ask_tunnel_settings(){ # exit: the tunnel is defined here
  local list default previous=""
  if [[ -f "$SPEC_FILE" && -z "${OPENX_ROTATE_TOKEN:-}" ]]; then previous="$(cat "$SPEC_FILE")"; fi

  default=reverse; [[ -z "$previous" ]] || default="$(py pairing.py get mode <<<"$previous")"
  ask MODE "Tunnel mode: reverse (exit dials relay) or direct (relay dials exit)" "$default"
  case "$MODE" in
    reverse) list="tcp tcpmux stealth pck ws wsmux kcp quic udp xdi"; default=tcp ;;
    direct)  list="pck xdi sni"; default=pck ;;
    *) die "Mode must be reverse or direct." ;;
  esac
  if [[ -n "$previous" && "$(py pairing.py get mode <<<"$previous")" == "$MODE" ]]; then default="$(py pairing.py get transport <<<"$previous")"; fi
  ask TRANSPORT "Transport ($list)" "$default"
  [[ " $list " == *" $TRANSPORT "* ]] || die "Unsupported transport."
  default="$(state_get TUNNEL_PORT)"
  ask TUNNEL_PORT "Tunnel port" "${default:-3080}"
  valid_port "$TUNNEL_PORT" || die "Invalid port."
  ask PORTS "Service ports to expose on the relay (e.g. 8443,2096)" "$(state_get PORTS)"
  UDP=no
  if [[ "$MODE" == reverse && "$TRANSPORT" != udp ]]; then
    default=n; [[ -z "$previous" || "$(py pairing.py get udp <<<"$previous")" != yes ]] || default=y
    ask UDP_PORTS "Forward UDP on these ports too? Needed for OpenVPN over UDP (y/N)" "$default"
    [[ ! "$UDP_PORTS" =~ ^([yY]|yes)$ ]] || UDP=yes
  fi
  SPEC="$(py pairing.py new "$MODE" "$TRANSPORT" "$RELAY_IP" "$EXIT_IP" "$TUNNEL_PORT" "$PORTS" "$UDP" <<<"$previous")" || die "Invalid tunnel settings."
}

read_pairing_token(){ # relay: the tunnel settings come from the token
  local token=""
  if [[ -n "${OPENX_TOKEN_FILE:-}" ]]; then token="$(cat "$OPENX_TOKEN_FILE")"
  else ask TOKEN "Pairing token from the exit server (hidden; empty = keep current tunnel)" "" secret; token="$TOKEN"; fi
  unset TOKEN OPENX_TOKEN
  if [[ -n "$token" ]]; then SPEC="$(py pairing.py decode <<<"$token")" || die "Pairing token rejected."
  elif [[ -f "$SPEC_FILE" ]]; then SPEC="$(cat "$SPEC_FILE")"
  else die "A pairing token is required. Install the exit server first."; fi
  [[ "$(py pairing.py get relay_ip <<<"$SPEC")" == "$RELAY_IP" && "$(py pairing.py get exit_ip <<<"$SPEC")" == "$EXIT_IP" ]] \
    || die "The IP addresses do not match the ones inside the token."
  MODE="$(py pairing.py get mode <<<"$SPEC")"; TRANSPORT="$(py pairing.py get transport <<<"$SPEC")"
  TUNNEL_PORT="$(py pairing.py get tunnel_port <<<"$SPEC")"; PORTS="$(py pairing.py get ports <<<"$SPEC")"
  say "Detected from token: $MODE / $TRANSPORT, tunnel port $TUNNEL_PORT, forwarded ports: $PORTS"
}

check_ports(){
  local web="22 80" api="${OPENX_API_PORT:-8765}"
  if [[ "$ROLE" == relay ]]; then
    ask_https_port
    check_reserved_ports "$web $HTTPS_PORT $api" "$web $HTTPS_PORT $api"
    return
  fi
  if [[ "$MODE" == direct ]]; then check_reserved_ports "$web" ""
  else check_reserved_ports "" ""; fi
}

open_firewall(){
  local range
  fw_setup
  if [[ "$ROLE" == relay ]]; then
    fw_allow 80/tcp
    fw_allow "$HTTPS_PORT/tcp"
    [[ "$MODE" == direct ]] || fw_tunnel_port "$EXIT_IP"
    for range in $(py pairing.py ranges <<<"$SPEC"); do
      fw_allow "$range/tcp"
      [[ "$(py pairing.py get udp <<<"$SPEC")" != yes ]] || fw_allow "$range/udp"
    done
  elif [[ "$MODE" == direct ]]; then
    fw_tunnel_port "$RELAY_IP"
    [[ "$TRANSPORT" == pck ]] || fw_allow in on bp0
  fi
}

verify_tunnel(){
  local seconds="${OPENX_VERIFY_SECONDS:-90}"
  say "Testing the tunnel end to end (up to ${seconds}s)"
  if py tunnel.py verify "$seconds" <<<"$SPEC"; then say "Tunnel connected: data crossed to the exit server and back."
  elif [[ -n "${OPENX_ALLOW_UNVERIFIED:-}" ]]; then warn "Tunnel NOT verified; continuing because OPENX_ALLOW_UNVERIFIED is set."
  else die "No answer through the tunnel. Check the exit server (openx-probe and BackPack logs) and both provider firewalls."; fi
}

finish_message(){
  local suffix=""
  if [[ "$ROLE" == exit ]]; then
    say "Exit server is ready. The tunnel itself is verified when you install the relay."
    print_token
    return
  fi
  [[ "$HTTPS_PORT" == 443 ]] || suffix=":$HTTPS_PORT"
  if [[ -f "$LEGACY/docker-compose.yml" ]]; then warn "The old containers were not touched. After checking the data, remove them yourself."; fi
  say "Installed. Panel: https://$DOMAIN$suffix"
  if [[ "${GENERATED:-no}" == yes ]]; then printf '  Admin: %s\n  Password (shown once): %s\n' "$ADMIN_USER" "$ADMIN_PASS" >&2; fi
}

run_install(){
  local -a packages=(ca-certificates curl openssl iproute2 iptables python3)
  ask_ips
  [[ "$ROLE" != relay ]] || read_pairing_token
  if [[ "$ROLE" == relay ]]; then ask_domain; else DOMAIN="" EMAIL=""; fi
  ask_bbr
  [[ "$ROLE" != exit ]] || ask_tunnel_settings
  check_ports
  if [[ "$ROLE" == relay ]]; then
    ask_admin
    packages+=(nginx certbot python3-venv)
  fi

  txn_begin
  apt_install "${packages[@]}"
  [[ "$ROLE" != relay ]] || require_free_web_port
  [[ "$ROLE" != relay ]] || check_dns
  install_backpack
  install_code
  apply_bbr
  open_firewall

  if [[ "$ROLE" == exit ]]; then
    activate_code
    install_probe
    apply_tunnel exit
  else
    SRC="$RELEASE"
    apply_tunnel relay
    verify_tunnel
    install_panel
    configure_site panel
  fi

  printf '%s\n' "$SPEC" | write_file "$SPEC_FILE" 600
  save_state "$ROLE"
  txn_commit
  prune_releases
  finish_message
}
