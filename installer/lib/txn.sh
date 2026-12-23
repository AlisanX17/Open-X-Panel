# shellcheck shell=bash
# Journalled rollback: every change registers its inverse; a failed run replays them in reverse.
TXN=""

txn_begin(){
  install -d -m 700 "$STATE/rollback"
  TXN="$(mktemp -d "$STATE/rollback/$(date +%Y%m%d-%H%M%S).XXXX")"
  : >"$TXN/journal"; : >"$TXN/post"
  trap txn_end EXIT
  trap 'exit 130' INT TERM HUP
}

txn_undo(){ [[ -n "$TXN" ]] || return 0; { printf '%q ' "$@"; printf '\n'; } >>"$TXN/journal"; }

# Restarts and reloads must run after every file has been restored.
txn_post(){ [[ -n "$TXN" ]] || return 0; { printf '%q ' "$@"; printf '\n'; } >>"$TXN/post"; }

txn_backup(){ # snapshot a file or directory before the first change to it
  [[ -n "$TXN" ]] || return 0
  local path="$1" copy="$TXN/files$1"
  grep -qxF -- "$path" "$TXN/seen" 2>/dev/null && return 0
  printf '%s\n' "$path" >>"$TXN/seen"
  if [[ -e "$path" || -L "$path" ]]; then
    install -d "$(dirname "$copy")"; cp -a "$path" "$copy"; txn_undo txn_restore "$copy" "$path"
  else
    txn_undo rm -rf -- "$path"
  fi
}
txn_restore(){ rm -rf -- "$2"; cp -a "$1" "$2"; }

txn_end(){
  local rc=$? line
  trap - EXIT INT TERM HUP
  if [[ -n "$TXN" ]] && ((rc != 0)); then
    warn "Installation failed; restoring the previous state..."
    set +e
    while IFS= read -r line; do eval "$line" >/dev/null 2>&1 || warn "rollback step failed: $line"; done < <(tac "$TXN/journal"; cat "$TXN/post")
    rm -rf "$TXN"
    warn "Rollback finished. Installed OS packages and issued certificates were kept."
  fi
  exit "$rc"
}

txn_commit(){
  trap - EXIT INT TERM HUP; TXN=""
  # keep the three newest snapshots (they contain secrets; the directory is 0700)
  ls -1dt "$STATE"/rollback/*/ 2>/dev/null | tail -n +4 | xargs -r rm -rf
}

# Enable + (re)start a unit, remembering how it was before.
unit_start(){
  local unit="$1"
  if systemctl is-active --quiet "$unit"; then txn_post systemctl daemon-reload; txn_post systemctl restart "$unit"
  else txn_post systemctl daemon-reload; txn_undo systemctl stop "$unit"; fi
  systemctl is-enabled --quiet "$unit" || txn_undo systemctl disable "$unit"
  systemctl daemon-reload
  systemctl enable "$unit" >/dev/null
  systemctl restart "$unit"
  sleep "${OPENX_SETTLE_SECONDS:-2}"
  if ! systemctl is-active --quiet "$unit"; then
    warn "$unit did not start. Recent service log:"
    journalctl -u "$unit" -n 40 --no-pager >&2 || true
    die "$unit did not start; see: journalctl -u $unit -n 50"
  fi
}
