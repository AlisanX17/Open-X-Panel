# shellcheck shell=bash
# BackPack installation and tunnel lifecycle.
BP_VERSION=v2.0.0

# A BackPack that was on the server before Open X (or another version) is removed.
# Order matters: the new one is downloaded and verified before anything is deleted.
install_backpack(){
  local old replace="" target="$R/usr/local/bin/backpack"
  old="$(command -v backpack || true)"
  if [[ -n "$old" ]]; then
    if [[ -z "$(state_get ROLE)" ]] || ! { backpack version --json 2>/dev/null || true; } | grep -qF "$BP_VERSION"; then replace=1; fi
  fi
  say "Installing BackPack $BP_VERSION"
  txn_backup "$target"; txn_backup "$R/etc/backpack"
  BACKPACK_REPLACE="$replace" bash "$SRC/backend/remote/install-backpack.sh" </dev/null \
    || die "BackPack $BP_VERSION could not be installed (see above). Nothing was removed. Offline: set BACKPACK_ASSETS."
  [[ -z "$replace" ]] || remove_old_backpack "$old" "$target"
  hash -r
}

remove_old_backpack(){ # remove_old_backpack OLD_BINARY NEW_BINARY
  local path unit keep="$STATE/backpack-old-$(date +%Y%m%d-%H%M%S)"
  warn "Removing the previous BackPack and its tunnels. A copy of its settings is kept in $keep"
  install -d -m 700 "$keep"
  if [[ -d "$TXN/files$R/etc/backpack" ]]; then cp -a "$TXN/files$R/etc/backpack" "$keep/etc-backpack"; fi
  : >"$TXN/bp.old"
  txn_post bp_restart_previous "$TXN/bp.old"
  while read -r path; do
    unit="$(basename "$path")"
    cp -a "$path" "$keep/"; txn_backup "$path"
    if systemctl is-active --quiet "$unit"; then echo "$unit" >>"$TXN/bp.old"; fi
    if systemctl is-enabled --quiet "$unit"; then txn_post systemctl enable "$unit"; fi
    systemctl disable --now "$unit" >/dev/null 2>&1 || true
    rm -f "$path"
  done < <(bp_units)
  systemctl stop 'backpack*' >/dev/null 2>&1 || true # instances of template units
  systemctl daemon-reload
  find "$R/etc/backpack" -mindepth 1 ! -name install_path -delete
  if [[ "$1" != "$2" ]]; then txn_backup "$1"; rm -f "$1"; fi
}

# BackPack names its own units, so snapshot the set instead of guessing names.
bp_units(){ find "$UNITS" -maxdepth 1 \( -iname '*backpack*' -o -name 'openx-tunnel.service' \) 2>/dev/null | sort; }
bp_drop_new_units(){
  local unit
  for unit in $(comm -13 "$1" <(bp_units)); do systemctl disable --now "$(basename "$unit")" || true; rm -f "$unit"; done
}
bp_restart_previous(){ local unit; systemctl daemon-reload; while read -r unit; do [[ -z "$unit" ]] || systemctl restart "$unit" || true; done <"$1"; }

bp_snapshot(){
  local path unit
  : >"$TXN/bp.active"
  bp_units >"$TXN/bp.units"
  txn_post bp_restart_previous "$TXN/bp.active"
  while read -r path; do
    unit="$(basename "$path")"
    if systemctl is-active --quiet "$unit"; then echo "$unit" >>"$TXN/bp.active"; fi
    txn_backup "$path"
  done <"$TXN/bp.units"
  txn_backup "$R/etc/backpack"
  txn_undo bp_drop_new_units "$TXN/bp.units"      # registered last: runs first, before files are restored
}

apply_tunnel(){ # apply_tunnel exit|relay   (spec JSON in $SPEC)
  local role="$1" mode
  bp_snapshot
  install -d -m 700 "$R/etc/backpack"
  mode="$(py pairing.py get mode <<<"$SPEC")"
  # switching from direct: stop our unit before BackPack takes the port
  if [[ "$mode" == reverse && -f "$UNITS/openx-tunnel.service" ]]; then
    systemctl disable --now openx-tunnel.service; rm -f "$UNITS/openx-tunnel.service" "$R/etc/backpack/openx.toml"
  fi
  # switching from reverse: retire BackPack's unit, whose config we are about to replace
  if [[ "$mode" == direct ]]; then
    local unit
    for unit in $(find "$UNITS" -maxdepth 1 -iname '*backpack*openx*'); do
      if systemctl is-enabled --quiet "$(basename "$unit")"; then txn_post systemctl enable "$(basename "$unit")"; fi
      systemctl disable --now "$(basename "$unit")"; rm -f "$unit"
    done
  fi
  py tunnel.py apply "$role" <<<"$SPEC" || die "Could not create the BackPack tunnel."
  if [[ "$mode" == reverse ]]; then
    sleep "${OPENX_SETTLE_SECONDS:-2}"
    systemctl is-active --quiet backpack-openx.service || die "backpack-openx.service did not stay up; see: journalctl -u backpack-openx -n 50"
  fi
  if [[ "$mode" == direct ]]; then
    write_file "$UNITS/openx-tunnel.service" 644 <"$SRC/installer/systemd/openx-tunnel.service"
    unit_start openx-tunnel.service
  fi
}

install_probe(){ # exit only: the responder used by the relay-side end-to-end check
  py tunnel.py probe-env <<<"$SPEC" | write_file "$ETC/probe.env" 600
  write_file "$UNITS/openx-probe.service" 644 <"$SRC/installer/systemd/openx-probe.service"
  unit_start openx-probe.service
}
