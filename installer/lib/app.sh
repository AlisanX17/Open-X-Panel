# shellcheck shell=bash
# Versioned code releases: /opt/openx/current -> releases/<id>. Rollback restores the symlink.
RELEASE=""
install_code(){
  RELEASE="$APP/releases/$(date +%Y%m%d%H%M%S)-$$"
  txn_undo rm -rf -- "$RELEASE"
  install -d -m 755 "$APP" "$APP/releases" "$RELEASE" "$RELEASE/web"
  cp -R "$SRC/backend" "$SRC/agent" "$SRC/installer" "$RELEASE/"
  cp "$SRC/install.sh" "$SRC/uninstall.sh" "$RELEASE/"
  local web="$SRC"; [[ -f "$web/index.html" ]] || web="$SRC/web" # re-run from an installed release
  cp -R "$web/index.html" "$web/assets" "$RELEASE/web/"
  if [[ -f "$web/favicon.svg" ]]; then cp "$web/favicon.svg" "$RELEASE/web/"; fi
  find "$RELEASE" -name __pycache__ -prune -exec rm -rf {} +
  chmod -R u=rwX,go=rX "$RELEASE"
}
activate_code(){
  txn_backup "$APP/current"
  ln -sfn "$RELEASE" "$APP/current"
  SRC="$APP/current"
}
prune_releases(){ # after commit: keep the active release and the one before it
  local old
  ls -1dt "$APP"/releases/*/ | tail -n +3 | while read -r old; do [[ "${old%/}" == "$RELEASE" ]] || rm -rf "$old"; done
}
