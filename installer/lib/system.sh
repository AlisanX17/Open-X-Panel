# shellcheck shell=bash
# OS checks, packages, addresses and BBR.
preflight(){
  local id="" version="" line
  [[ -n "${OPENX_ROOT:-}" || $EUID -eq 0 ]] || die "Run as root."
  while IFS= read -r line; do
    case "$line" in ID=*) id="${line#ID=}";; VERSION_ID=*) version="${line#VERSION_ID=}";; esac
  done <"$R/etc/os-release"
  id="${id//\"/}"; version="${version//\"/}"
  [[ "$id" == ubuntu && ( "$version" == 22.04 || "$version" == 24.04 ) ]] || die "Only Ubuntu 22.04 and 24.04 are supported."
  [[ -d "$R/run/systemd/system" ]] || die "systemd is not running."
}

apt_install(){
  say "Installing packages: $*"
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 update -qq
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 install -y -qq "$@" >/dev/null
}

ask_ips(){
  ask RELAY_IP "relay server public IPv4" "$(state_get RELAY_IP)"
  ask EXIT_IP "Exit server public IPv4" "$(state_get EXIT_IP)"
  valid_ip "$RELAY_IP" && valid_ip "$EXIT_IP" || die "Invalid IPv4 address."
  [[ "$RELAY_IP" != "$EXIT_IP" ]] || die "The two server addresses must differ."
  if [[ "$ROLE" == exit ]]; then SELF_IP="$EXIT_IP"; else SELF_IP="$RELAY_IP"; fi
  ip -4 -o addr show 2>/dev/null | grep -qF " $SELF_IP/" || warn "$SELF_IP is not on a local interface (fine behind 1:1 NAT)."
}

ask_bbr(){ WANT_BBR=no; if confirm BBR "Enable BBR congestion control?"; then WANT_BBR=yes; fi; }

apply_bbr(){
  [[ "$WANT_BBR" == yes ]] || return 0
  local old_cc old_qd
  old_cc="$(sysctl -n net.ipv4.tcp_congestion_control)"; old_qd="$(sysctl -n net.core.default_qdisc)"
  modprobe tcp_bbr 2>/dev/null || true
  if ! sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr; then
    warn "This kernel has no BBR; skipped."; return 0
  fi
  txn_undo sysctl -w "net.core.default_qdisc=$old_qd"
  txn_undo sysctl -w "net.ipv4.tcp_congestion_control=$old_cc"
  printf 'tcp_bbr\n' | write_file "$R/etc/modules-load.d/openx-bbr.conf" 644
  printf 'net.core.default_qdisc=fq\nnet.ipv4.tcp_congestion_control=bbr\n' | write_file "$R/etc/sysctl.d/99-openx-bbr.conf" 644
  sysctl -q -p "$R/etc/sysctl.d/99-openx-bbr.conf"
  say "BBR enabled."
}
