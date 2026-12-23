#!/usr/bin/env bash
# Remove Open X services, web site, firewall rules and its tunnel. Data is kept unless --purge.
set -Eeuo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd -P)"
for lib in common txn firewall nginx; do source "$SRC/installer/lib/$lib.sh"; done
[[ "${OPENX_ROOT:-}" || $EUID -eq 0 ]] || die "Run as root."
[[ -f "$STATE_ENV" ]] || die "Open X is not installed here."
confirm REMOVE "Remove Open X from this server (the tunnel will go down)?" || die "Cancelled."

for unit in openx-panel openx-agent openx-local-openvpn openx-local-vpn-firewall openx-probe openx-tunnel; do
  systemctl disable --now "$unit.service" 2>/dev/null || true
  rm -f "$UNITS/$unit.service"
done
mode="$(sed -n 's/.*"mode": *"\([a-z]*\)".*/\1/p' "$SPEC_FILE" 2>/dev/null || true)"
if [[ "$mode" == reverse ]] && command -v backpack >/dev/null; then
  # BackPack's node API has no delete: stop the tunnel, then remove its config.
  "${OPENX_PYTHON:-python3}" -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import tunnel; tunnel.node("stop", {"name": tunnel.NAME})' \
    "$SRC/installer/py" || warn "Could not stop the tunnel; remove 'openx' from the BackPack menu."
  find "$UNITS" -maxdepth 1 -iname '*backpack*openx*' -print | while read -r unit; do
    systemctl disable --now "$(basename "$unit")" || true; rm -f "$unit"
  done
fi
rm -f "$R/etc/backpack/openx.toml" "$R/etc/sysctl.d/99-openx-local-vpn.conf"
rm -f "$SITE_LINK" "$SITE" "$R/usr/local/sbin/openx-cli" "$R/etc/letsencrypt/renewal-hooks/deploy/openx-reload.sh" \
      "$R/etc/sysctl.d/99-openx-bbr.conf" "$R/etc/modules-load.d/openx-bbr.conf"
if command -v nginx >/dev/null && nginx -t >/dev/null 2>&1; then systemctl reload nginx || true; fi
command -v ufw >/dev/null && fw_remove_all || true
systemctl daemon-reload
rm -rf "$APP" "$R/opt/openx-agent" "$ETC/probe.env" "$SPEC_FILE" "$STATE/rollback"
if [[ "${1:-}" == --purge ]] && confirm PURGE "PERMANENTLY delete the database, keys and settings?"; then
  rm -rf "$ETC" "$STATE"
  say "Removed, including all data."
else
  rm -f "$STATE_ENV"
  say "Removed. Kept: $STATE/panel (database) and $ETC (secrets and keys)."
fi
