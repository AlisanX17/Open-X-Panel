# shellcheck shell=bash
# UFW rules owned by Open X. Only rules we added are recorded and ever removed.
FW_RULES="$ETC/firewall.rules"
FW_ON=no

fw_setup(){
  local ssh_ports p
  if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then FW_ON=yes
  elif confirm ENABLE_FIREWALL "UFW is not active. Enable it? SSH stays open; other listening services get blocked"; then
    command -v ufw >/dev/null || apt_install ufw
    ssh_ports="$(ss -H -lntp 2>/dev/null | awk '/"sshd?"/ {n=split($4,a,":"); print a[n]}' | sort -u || true)"
    [[ -z "${SSH_CONNECTION:-}" ]] || ssh_ports="$ssh_ports ${SSH_CONNECTION##* }"
    # with socket activation ss shows systemd as the owner, so also ask sshd itself
    ssh_ports="$ssh_ports $(sshd -T 2>/dev/null | awk '$1=="port"{print $2}' || true)"
    [[ "$ssh_ports" =~ [0-9] ]] || ssh_ports=22
    for p in $ssh_ports; do ufw allow "$p/tcp" >/dev/null; done
    txn_undo ufw --force disable
    ufw --force enable >/dev/null
    FW_ON=yes
  else
    warn "Firewall left unchanged. Open the required ports yourself (and in the provider's security group)."
    return 0
  fi
  fw_remove_all # re-install: drop our old rules; the caller adds the new set
}

fw_allow(){ # ufw "allow" arguments
  [[ "$FW_ON" == yes ]] || return 0
  ufw show added | grep -qxF "ufw allow $*" && return 0
  ufw allow "$@" >/dev/null
  txn_undo ufw delete allow "$@"
  txn_backup "$FW_RULES"; printf '%s\n' "$*" >>"$FW_RULES"
}

fw_remove_all(){
  [[ -f "$FW_RULES" ]] || return 0
  local -a rule
  txn_backup "$FW_RULES"
  while read -r -a rule; do
    ((${#rule[@]})) || continue
    if ufw delete allow "${rule[@]}" >/dev/null 2>&1; then txn_undo ufw allow "${rule[@]}"; fi
  done <"$FW_RULES"
  : >"$FW_RULES"
}
