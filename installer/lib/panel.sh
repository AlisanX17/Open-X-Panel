# shellcheck shell=bash
# Panel backend (venv + systemd) and, when OpenVPN exists on this host, the local agent.
API_PORT="${OPENX_API_PORT:-8765}"
PANEL_ENV="$ETC/panel.env"
DATA="$STATE/panel"
KEY="$ETC/keys/node-encryption.key"
LEGACY="$R/opt/open-x-panel"
LEGACY_DB="$R/var/lib/docker/volumes/open-x-panel_openx-data/_data/openx.db"
LEGACY_KEY="$R/etc/openx-backpack/node-encryption.key"

env_quote(){ local v="${1//\\/\\\\}"; printf '"%s"' "${v//\"/\\\"}"; }

ask_admin(){
  ADMIN_USER="" ADMIN_PASS="" GENERATED=no
  [[ -f "$PANEL_ENV" || -f "$LEGACY/.env" ]] && return 0
  ask ADMIN_USER "Panel admin username" admin
  [[ "$ADMIN_USER" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die "Username must be 3-32 characters."
  ask ADMIN_PASS "Admin password (empty = generate)" "" secret
  if [[ -z "$ADMIN_PASS" ]]; then ADMIN_PASS="$(openssl rand -hex 14)"; GENERATED=yes; fi
  ((${#ADMIN_PASS}>=14)) || die "Password must be at least 14 characters."
}

ensure_user(){
  if ! id openx >/dev/null 2>&1; then
    # uid/gid 10001 matches ownership used by existing agent instances
    if ! getent passwd 10001 >/dev/null && ! getent group 10001 >/dev/null; then
      groupadd --system --gid 10001 openx
      useradd --system --uid 10001 --gid openx --home-dir "$DATA" --no-create-home --shell /usr/sbin/nologin openx
    else
      useradd --system --user-group --home-dir "$DATA" --no-create-home --shell /usr/sbin/nologin openx
    fi
  fi
  PANEL_UID="$(id -u openx)"
}

sqlite_copy(){
  "$PYTHON" -c 'import sqlite3,sys; a=sqlite3.connect(sys.argv[1]); b=sqlite3.connect(sys.argv[2]); a.backup(b); b.close(); a.close()' "$1" "$2"
}

# One-time import from the former Docker installation (files are only copied, never removed).
import_legacy(){
  [[ ! -e "$DATA/openx.db" && -f "$LEGACY_DB" ]] || return 0
  [[ -s "$LEGACY_KEY" || -s "$KEY" ]] || warn "Old encryption key not found; stored node SSH passwords must be re-entered."
  say "Importing the database of the previous Docker installation"
  txn_undo rm -f -- "$DATA/openx.db"
  sqlite_copy "$LEGACY_DB" "$DATA/openx.db"
}

backup_db(){ # migrations run on start, so keep a consistent copy to roll back to
  [[ -f "$DATA/openx.db" ]] || return 0
  sqlite_copy "$DATA/openx.db" "$TXN/openx.db"
  txn_undo restore_db "$TXN/openx.db"
}
restore_db(){ rm -f "$DATA/openx.db-wal" "$DATA/openx.db-shm"; cp "$1" "$DATA/openx.db"; chown openx:openx "$DATA/openx.db"; }

write_panel_env(){
  local secret="" user="$ADMIN_USER" pass="$ADMIN_PASS" key value
  if [[ -f "$PANEL_ENV" ]]; then
    # keep secrets and operator settings; refresh only the domain
    { grep -v '^ALLOWED_HOSTS=' "$PANEL_ENV"; printf 'ALLOWED_HOSTS=%s,localhost,127.0.0.1\n' "$DOMAIN"; } | write_file "$PANEL_ENV" 600
    return 0
  fi
  if [[ -f "$LEGACY/.env" ]]; then
    for key in ADMIN_USERNAME ADMIN_PASSWORD SESSION_SECRET; do
      value="$(sed -n "s/^$key=//p" "$LEGACY/.env" | tail -n1)"
      if [[ "$value" == \'*\' ]]; then value="${value:1:${#value}-2}"; value="${value//\\\'/\'}"; value="${value//\\\\/\\}"; fi
      case "$key" in ADMIN_USERNAME) user="$value";; ADMIN_PASSWORD) pass="$value";; SESSION_SECRET) secret="$value";; esac
    done
  fi
  [[ -n "$secret" ]] || secret="$(openssl rand -hex 32)"
  write_file "$PANEL_ENV" 600 <<ENV
ADMIN_USERNAME=$(env_quote "$user")
ADMIN_PASSWORD=$(env_quote "$pass")
SESSION_SECRET=$(env_quote "$secret")
COOKIE_SECURE=true
TRUST_CF_HEADER=false
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
ENV
}

install_agent(){
  local ovpn="$R/etc/openvpn/server" token="$R/etc/openx-agent/token"
  setup_local_vpn
  txn_backup "$R/var/lib/openx-agent"
  install -d -m 700 "$R/etc/openx-agent"
  install -d -m 755 "$R/var/lib/openx-agent" "$R/var/lib/openx-agent/run" "$R/var/lib/openx-agent/instances" "$R/etc/openx-agent/instances"
  [[ -s "$token" ]] || openssl rand -hex 32 | write_file "$token" 600
  chmod 600 "$token"
  write_file "$R/opt/openx-agent/openx-agent.py" 755 <"$SRC/backend/remote/openx-agent.py"
  write_file "$R/opt/openx-agent/multi_server.py" 644 <"$SRC/agent/multi_server.py"
  sed -e "s/@PANEL_UID@/$PANEL_UID/" -e "s/@PUBLIC_IP@/$SELF_IP/" \
      -e "s|@MGMT_PORT@|$LOCAL_MGMT_PORT|" -e "s|@MGMT_PW@|$LOCAL_MGMT_PW|" \
      -e "s|@PRIMARY_SUBNET@|$LOCAL_VPN_SUBNET|" \
      "$SRC/installer/systemd/openx-agent.service" | write_file "$UNITS/openx-agent.service" 644
  { grep -v '^AGENT_TOKEN=' "$PANEL_ENV"; printf 'AGENT_TOKEN=%s\n' "$(cat "$token")"; } | write_file "$PANEL_ENV" 600
  unit_start openx-agent.service
}

install_panel(){
  local i ok=no
  ensure_user
  install -d -m 755 "$STATE" "$ETC"
  install -d -m 750 "$DATA" "$ETC/keys"
  say "Creating the Python environment"
  "$PYTHON" -m venv "$RELEASE/venv"
  "$RELEASE/venv/bin/pip" install --quiet --disable-pip-version-check -r "$RELEASE/backend/requirements.txt" \
    || die "pip install failed. Behind a blocked PyPI set PIP_INDEX_URL to a mirror and run again."
  chmod -R go+rX "$RELEASE/venv"
  if [[ ! -s "$KEY" ]]; then
    if [[ -s "$LEGACY_KEY" ]]; then write_file "$KEY" 640 <"$LEGACY_KEY"; else openssl rand 32 | write_file "$KEY" 640; fi
  fi
  chown root:openx "$ETC/keys" "$KEY"
  # stop the running panel so the database copy is final
  if systemctl is-active --quiet openx-panel.service; then txn_post systemctl restart openx-panel.service; systemctl stop openx-panel.service; fi
  backup_db
  import_legacy
  chown -R openx:openx "$DATA"
  write_panel_env
  SRC="$RELEASE"
  install_agent
  sed "s/@API_PORT@/$API_PORT/" "$SRC/installer/systemd/openx-panel.service" | write_file "$UNITS/openx-panel.service" 644
  printf '#!/bin/sh\ncd %s/current/backend && exec runuser -u openx -- env DATA_DIR=%s %s/current/venv/bin/python -B -m app.cli "$@"\n' \
    "$APP" "$DATA" "$APP" | write_file "$R/usr/local/sbin/openx-cli" 755
  activate_code
  PYTHONPATH="$RELEASE/backend" DATA_DIR="$DATA" "$PYTHON" -c 'from app.db import migrate; migrate()' \
    || die "The panel database migration failed; see the installer output and restore the database backup if needed."
  unit_start openx-panel.service
  for ((i=0; i<${OPENX_HEALTH_TRIES:-40}; i++)); do
    if curl -fsS -H "Host: $DOMAIN" "http://127.0.0.1:$API_PORT/api/health" 2>/dev/null | grep -q '"status":"ok"'; then ok=yes; break; fi
    sleep 2
  done
  [[ "$ok" == yes ]] || die "The panel did not become healthy; see: journalctl -u openx-panel -n 50"
  "$PYTHON" -c 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); r=c.execute("UPDATE vpn_servers SET port=?,protocol=?,subnet=?,management_port=? WHERE id=1", sys.argv[2:]).rowcount; c.commit(); c.close(); sys.exit(0 if r==1 else 1)' \
    "$DATA/openx.db" "$LOCAL_VPN_PORT" "$LOCAL_VPN_PROTO" "$LOCAL_VPN_SUBNET" "$LOCAL_MGMT_PORT" \
    || die "Could not synchronize the primary VPN server settings into the panel database."
}
