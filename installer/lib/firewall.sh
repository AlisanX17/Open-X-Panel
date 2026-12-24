# shellcheck shell=bash
# UFW rules owned by Open X. Only rules we added are recorded and ever removed.
FW_RULES="$ETC/firewall.rules"
FW_ON=no

fw_setup(){
  if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then FW_ON=yes
  else
    warn "UFW is inactive; it was left unchanged. Allow the displayed service ports in the provider firewall."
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
