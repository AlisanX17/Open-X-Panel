# shellcheck shell=bash
# The one installation flow. ROLE (relay|exit) only decides the steps that really differ.

installer_header(){
  printf '\n\033[1;36m╭──────────────────────────────────────────╮\n│       Open X Panel  ·  guided setup       │\n╰──────────────────────────────────────────╯\033[0m\n\n' >&2
}

ask_tunnel_settings(){ # exit: the tunnel is defined here
  local list default previous=""
  if [[ -f "$SPEC_FILE" && -z "${OPENX_ROTATE_TOKEN:-}" ]]; then previous="$(cat "$SPEC_FILE")"; fi

  default=1; [[ -z "$previous" || "$(py pairing.py get mode <<<"$previous")" != direct ]] || default=2
  printf '\nTunnel direction:\n  1) Reverse — Exit connects to Relay (recommended behind NAT)\n  2) Direct — Relay connects to Exit\n' >&2
  ask MODE "Choose 1 or 2" "$default"
  case "$MODE" in
    1|reverse) MODE=reverse; list="1 tcp (recommended)  2 tcpmux  3 stealth  4 udp  5 pck  6 ws  7 wsmux  8 kcp  9 quic  10 xdi" ;;
    2|direct) MODE=direct; list="1 pck (recommended)  2 xdi  3 sni" ;;
    *) die "Choose 1 or 2." ;;
  esac
  default=1
  if [[ -n "$previous" && "$(py pairing.py get mode <<<"$previous")" == "$MODE" ]]; then
    case "$(py pairing.py get transport <<<"$previous")" in
      tcp) default=1 ;; tcpmux) default=2 ;; stealth) default=3 ;; udp) default=4 ;;
      pck) [[ "$MODE" == direct ]] && default=1 || default=5 ;;
      ws) default=6 ;; wsmux) default=7 ;; kcp) default=8 ;; quic) default=9 ;; xdi) [[ "$MODE" == direct ]] && default=2 || default=10 ;;
      sni) default=3 ;;
    esac
  fi
  printf '\nTransport:\n  %s\n' "$list" >&2
  ask TRANSPORT "Choose a number" "$default"
  if [[ "$MODE" == reverse ]]; then
    case "$TRANSPORT" in 1|tcp) TRANSPORT=tcp ;; 2|tcpmux) TRANSPORT=tcpmux ;; 3|stealth) TRANSPORT=stealth ;; 4|udp) TRANSPORT=udp ;; 5|pck) TRANSPORT=pck ;; 6|ws) TRANSPORT=ws ;; 7|wsmux) TRANSPORT=wsmux ;; 8|kcp) TRANSPORT=kcp ;; 9|quic) TRANSPORT=quic ;; 10|xdi) TRANSPORT=xdi ;; *) die "Choose a listed transport number." ;; esac
  else
    case "$TRANSPORT" in 1|pck) TRANSPORT=pck ;; 2|xdi) TRANSPORT=xdi ;; 3|sni) TRANSPORT=sni ;; *) die "Choose a listed transport number." ;; esac
  fi
  default="$(state_get TUNNEL_PORT)"
  ask TUNNEL_PORT "Tunnel port" "${default:-3080}"
  valid_port "$TUNNEL_PORT" || die "Invalid port."
  # OpenVPN runs locally on the relay. Do not ask BackPack to bind that same service port;
  # its built-in probe mapping is enough to verify the tunnel end to end.
  PORTS=""
  SPEC="$(py pairing.py new "$MODE" "$TRANSPORT" "$RELAY_IP" "$EXIT_IP" "$TUNNEL_PORT" "" <<<"$previous")" || die "Invalid tunnel settings."
}

read_pairing_token(){ # relay: the tunnel settings come from the token
  local token=""
  if [[ -n "${OPENX_TOKEN_FILE:-}" ]]; then token="$(cat "$OPENX_TOKEN_FILE")"
  else ask TOKEN "Pairing token from the exit server (hidden; empty = keep current tunnel)" "" secret; token="$TOKEN"; fi
  unset TOKEN OPENX_TOKEN
  if [[ -n "$token" ]]; then SPEC="$(py pairing.py decode <<<"$token")" || die "Pairing token rejected."
  elif [[ -f "$SPEC_FILE" ]]; then SPEC="$(cat "$SPEC_FILE")"
  else die "A pairing token is required. Install the exit server first."; fi
  # Older pairing tokens carried arbitrary service forwards. Drop them on the relay:
  # local OpenVPN owns its listener and BackPack uses only the private health probe.
  SPEC="$(py pairing.py relay <<<"$SPEC")" || die "Pairing settings are invalid."
  [[ "$(py pairing.py get relay_ip <<<"$SPEC")" == "$RELAY_IP" && "$(py pairing.py get exit_ip <<<"$SPEC")" == "$EXIT_IP" ]] \
    || die "The IP addresses do not match the ones inside the token."
  MODE="$(py pairing.py get mode <<<"$SPEC")"; TRANSPORT="$(py pairing.py get transport <<<"$SPEC")"
  TUNNEL_PORT="$(py pairing.py get tunnel_port <<<"$SPEC")"; PORTS="$(py pairing.py get ports <<<"$SPEC")"
  say "Detected from token: $MODE / $TRANSPORT, tunnel port $TUNNEL_PORT"
}

check_ports(){
  local web="22 80" api="${OPENX_API_PORT:-8765}"
  if [[ "$ROLE" == relay ]]; then
    ask_https_port
    check_reserved_ports "$web $HTTPS_PORT $api 7505" "$web $HTTPS_PORT $api"
    [[ "$MODE" != reverse ]] || check_tunnel_listener_port "$TRANSPORT" "$TUNNEL_PORT"
    [[ -z "$(foreign_listeners tcp "$api" app.main:app)" ]] || die "The panel API port $api is used by another program."
    plan_vpn_endpoint
    ensure_probe_port probe_local /etc/backpack/openx.toml "$VPN_PORT"
    return
  fi
  if [[ "$MODE" == direct ]]; then
    check_reserved_ports "$web" ""
    check_tunnel_listener_port "$TRANSPORT" "$TUNNEL_PORT"
  else
    # the relay will listen on this port: refuse now what the relay would refuse later
    check_reserved_ports "$web $api 7505" ""
  fi
  ensure_probe_port probe_port installer/py/probe.py
}

open_firewall(){
  local range
  fw_setup
  if [[ "$ROLE" == relay ]]; then
    fw_allow 80/tcp
    fw_allow "$HTTPS_PORT/tcp"
    [[ "$MODE" == direct ]] || fw_tunnel_port "$EXIT_IP"
    for range in $(py pairing.py ranges <<<"$SPEC"); do fw_allow "$range/tcp"; done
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
  else
    command -v journalctl >/dev/null && journalctl -u "$(tunnel_unit)" -n 20 --no-pager >&2 2>/dev/null || true
    die "No answer through the tunnel ($TRANSPORT, port $TUNNEL_PORT). Check the exit server (install.sh check) and both provider firewalls."
  fi
}

tunnel_unit(){ if [[ "$MODE" == direct ]]; then echo openx-tunnel.service; else echo backpack-openx.service; fi; }

run_check(){ # install.sh check: re-run the health test on an installed server, changing nothing
  ROLE="$(state_get ROLE)"
  [[ -n "$ROLE" && -f "$SPEC_FILE" ]] || die "Open X is not installed here."
  SPEC="$(cat "$SPEC_FILE")"
  MODE="$(py pairing.py get mode <<<"$SPEC")"; TRANSPORT="$(py pairing.py get transport <<<"$SPEC")"
  TUNNEL_PORT="$(py pairing.py get tunnel_port <<<"$SPEC")"
  systemctl is-active --quiet "$(tunnel_unit)" || die "$(tunnel_unit) is not running; see: journalctl -u $(tunnel_unit) -n 50"
  if [[ "$ROLE" == relay ]]; then verify_tunnel
  else
    systemctl is-active --quiet openx-probe.service || die "openx-probe.service is not running."
    say "Exit services are running. The end-to-end test runs on the relay: install.sh check"
  fi
}

finish_message(){
  local suffix=""
  if [[ "$ROLE" == exit ]]; then
    say "Exit server is ready. Relay must accept $TRANSPORT/$TUNNEL_PORT; the end-to-end check runs during Relay setup."
    print_token
    return
  fi
  [[ "$HTTPS_PORT" == 443 ]] || suffix=":$HTTPS_PORT"
  if [[ -f "$LEGACY/docker-compose.yml" ]]; then warn "The old containers were not touched. After checking the data, remove them yourself."; fi
  say "Installed. Panel: https://$DOMAIN$suffix"
  say "BackPack tunnel: $TRANSPORT/$TUNNEL_PORT. OpenVPN client port: $LOCAL_VPN_PROTO/$LOCAL_VPN_PORT."
  say "Allow $LOCAL_VPN_PROTO/$LOCAL_VPN_PORT in the provider firewall too (an active UFW was updated automatically)."
  warn "VPN users leave the internet from the RELAY address. For exit-IP egress, add the exit as a VPN server in the panel."
  if [[ "${GENERATED:-no}" == yes ]]; then printf '  Admin: %s\n  Password (shown once): %s\n' "$ADMIN_USER" "$ADMIN_PASS" >&2; fi
}

run_install(){
  local -a packages=(ca-certificates curl openssl iproute2 iptables python3)
  installer_header
  ask_ips
  [[ "$ROLE" != relay ]] || read_pairing_token
  if [[ "$ROLE" == relay ]]; then ask_domain; else DOMAIN="" EMAIL=""; fi
  ask_bbr
  [[ "$ROLE" != exit ]] || ask_tunnel_settings
  check_ports
  if [[ "$ROLE" == relay ]]; then
    ask_admin
    packages+=(nginx certbot psmisc python3-venv)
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
