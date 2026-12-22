# BackPack installation and tunnel lifecycle.
BP_VERSION=v2.0.0

install_backpack(){
  local had=yes
  command -v backpack >/dev/null || had=no
  say "Installing BackPack $BP_VERSION"
  [[ "$had" == yes ]] || txn_undo rm -f -- "$R/usr/local/bin/backpack"
  bash "$SRC/backend/remote/install-backpack.sh" </dev/null || die "BackPack $BP_VERSION could not be installed (see above). Offline: set BACKPACK_ASSETS."
  hash -r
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
