#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO="https://github.com/AlisanX17/Open-X-Panel.git"
BRANCH="release/v2.0.0-one-command"
APP_DIR="/opt/open-x-panel"
NGINX_SITE="/etc/nginx/sites-available/open-x-panel"
NGINX_LINK="/etc/nginx/sites-enabled/open-x-panel"
STEP=0
DOMAIN=""
ADMIN_USER=""
ADMIN_PASS=""
SERVER_IP=""
EMAIL=""
WEB_PORT=""
API_HOST_PORT=""
WEB_HOST_PORT=""
TLS_AVAILABLE=false

log(){ printf '\n\033[1;36m[ %02d ]\033[0m %s\n' "$((++STEP))" "$*"; }
info(){ printf '      %s\n' "$*"; }
warn(){ printf '\033[1;33m[WARNING]\033[0m %s\n' "$*" >&2; }
die(){ printf '\n\033[1;31m[ERROR]\033[0m %s\n' "$*" >&2; exit 1; }
cleanup(){ unset ADMIN_PASS ADMIN_PASS2 SESSION_SECRET 2>/dev/null || true; }
trap cleanup EXIT

syscheck(){
  local os ram disk ip port holder bad=0
  . /etc/os-release
  printf '\n  Initial server checks\n'
  if [[ "$ID" == ubuntu && ( "$VERSION_ID" == "22.04" || "$VERSION_ID" == "24.04" ) ]]; then
    info "OK: Operating system: $PRETTY_NAME"
  else
    warn "This installer supports Ubuntu 22.04 and 24.04 only."
    bad=1
  fi
  [[ -d /run/systemd/system ]] && info "✓ systemd is active" || { warn "systemd is not available."; bad=1; }
  [[ $EUID -eq 0 ]] && info "✓ root access" || { warn "Run this script as root."; bad=1; }
  ram="$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)"
  disk="$(df -Pm / | awk 'NR==2 {print $4}')"
  info "RAM: ${ram} MB"
  info "Root free space: ${disk} MB"
  (( ram >= 1024 )) || warn "RAM is below 1 GB; the panel build may run out of memory."
  (( disk >= 3000 )) || warn "Less than 3 GB of free disk space is available."
  ip="$(curl -4fsS --connect-timeout 5 --max-time 8 https://api.ipify.org 2>/dev/null || true)"
  if [[ -n "$ip" ]]; then
    info "Public IP: $ip"
  else
    warn "Public IP detection failed; domain DNS will be checked without an IP comparison."
  fi
  SERVER_IP="$ip"

  # Docker publishes only loopback ports. Pick two free host ports instead of
  # failing when another service already uses the defaults.
  local candidate
  for candidate in $(seq 18000 18999); do
    if ! ss -H -lntup "sport = :$candidate" 2>/dev/null | grep -q .; then API_HOST_PORT="$candidate"; break; fi
  done
  for candidate in $(seq 19000 19999); do
    if ! ss -H -lntup "sport = :$candidate" 2>/dev/null | grep -q .; then WEB_HOST_PORT="$candidate"; break; fi
  done
  [[ -n "$API_HOST_PORT" ]] || { warn "No free API host port found."; bad=1; }
  [[ -n "$WEB_HOST_PORT" ]] || { warn "No free Web host port found."; bad=1; }
  [[ -z "$API_HOST_PORT" ]] || info "Selected API loopback port: $API_HOST_PORT"
  [[ -z "$WEB_HOST_PORT" ]] || info "Selected Web loopback port: $WEB_HOST_PORT"

  # Reuse an existing Nginx listener for a domain-based virtual host.
  nginx_or_free(){ local out; out="$(ss -Hltnp "sport = :$1" 2>/dev/null)"; [[ -z "$out" ]] || ! grep -v '"nginx"' <<<"$out" | grep -q .; }
  WEB_PORT=""
  if nginx_or_free 80 && nginx_or_free 443; then WEB_PORT=80; TLS_AVAILABLE=true; fi
  [[ -n "$WEB_PORT" ]] || for port in $(seq 8080 8190) 8443 8888 9000 10080 $(seq 20080 20100); do
    if ! ss -Hltun "sport = :$port" 2>/dev/null | grep -q .; then
      WEB_PORT="$port"
      break
    fi
  done
  [[ -n "$WEB_PORT" ]] || { warn "No available web port found in the automatic port list."; bad=1; }
  if [[ -n "$WEB_PORT" ]]; then
    info "Selected web port automatically: $WEB_PORT"
    if [[ "$TLS_AVAILABLE" == true ]]; then
      info "Ports 80/443 are free or served by Nginx; HTTPS will be configured."
    else
      warn "Using alternate web port $WEB_PORT. Automatic Let's Encrypt HTTPS will be skipped."
      warn "Open TCP port $WEB_PORT in the provider firewall/security group."
    fi
  fi

  [[ $bad -eq 0 ]] || die "Initial checks failed. Resolve the issues above before installing."
}

ask_settings(){
  printf '\n  Panel configuration\n'
  read -r -p "  Panel domain (e.g. panel.example.com): " DOMAIN
  [[ "$DOMAIN" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] || die "Invalid domain."
  if [[ -e "$APP_DIR" ]]; then
    [[ -d "$APP_DIR/.git" ]] || die "$APP_DIR exists but is not a Git checkout; it was left untouched."
    local existing_remote existing_branch
    existing_remote="$(git -C "$APP_DIR" remote get-url origin 2>/dev/null || true)"
    existing_branch="$(git -C "$APP_DIR" branch --show-current 2>/dev/null || true)"
    [[ "$existing_remote" == "$REPO" && "$existing_branch" == "$BRANCH" ]] || die "$APP_DIR is not the expected Open-X-Panel checkout/branch; it was left untouched."
    info "Existing Open-X-Panel checkout detected; will resume without deleting or overwriting its files."
  fi
  [[ ! -e "$NGINX_SITE" && ! -L "$NGINX_SITE" ]] || die "Nginx configuration already exists; stopping to avoid overwriting it."
  [[ ! -e "$NGINX_LINK" && ! -L "$NGINX_LINK" ]] || die "Nginx site link already exists; stopping to protect other sites."
  if command -v nginx >/dev/null 2>&1 && nginx -T 2>/dev/null | grep -Fq "server_name $DOMAIN;"; then
    die "Domain $DOMAIN is already used in the current Nginx configuration."
  fi
  read -r -p "  Certificate notification email (optional, press Enter to skip): " EMAIL
  if [[ -n "$EMAIL" && ! "$EMAIL" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]]; then die "Invalid email address."; fi
  read -r -p "  Admin username [admin]: " ADMIN_USER
  ADMIN_USER="${ADMIN_USER:-admin}"
  [[ "$ADMIN_USER" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die "Username must be 3 to 32 characters."
  printf '  Admin password (press Enter to generate a strong random password): '
  read -r -s ADMIN_PASS; printf '\n'
  if [[ -z "$ADMIN_PASS" ]]; then
    ADMIN_PASS="$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)"
    info "A random password was generated; it will be displayed once at the end."
  else
    [[ ${#ADMIN_PASS} -ge 14 ]] || die "Password must be at least 14 characters."
    printf '  Repeat admin password: '
    read -r -s ADMIN_PASS2; printf '\n'
    [[ "$ADMIN_PASS" == "$ADMIN_PASS2" ]] || die "Passwords do not match."
  fi
}

check_dns(){
  log "Checking domain DNS"
  local resolved="" i
  for i in {1..12}; do
    resolved="$(getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u | tr '\n' ' ' || true)"
    [[ -n "$resolved" ]] && break
    info "A record not found yet; attempt $i of 12"
    sleep 5
  done
  [[ -n "$resolved" ]] || die "Domain A record was not found."
  if [[ -n "$SERVER_IP" ]]; then
    if ! grep -qw "$SERVER_IP" <<< "$resolved"; then
      die "Domain A record ($resolved) does not include this server IP ($SERVER_IP). Fix DNS and retry."
    fi
    info "OK: Domain resolves to this server IP: $SERVER_IP"
  else
    warn "Public IP could not be verified automatically. Confirm that the domain A record points to this server."
    info "Domain A record found: $resolved"
  fi
}

install_packages(){
  log "Installing prerequisites"
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl gnupg nginx certbot python3-certbot-nginx openssl git openssh-client

  if ! docker compose version >/dev/null 2>&1; then
    local docker_repo_ok=false
    install -m 0755 -d /etc/apt/keyrings
    if curl -fsSL --connect-timeout 8 --max-time 20 https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc; then
      chmod a+r /etc/apt/keyrings/docker.asc
      . /etc/os-release
      echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" > /etc/apt/sources.list.d/docker.list
      if apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin; then
        docker_repo_ok=true
      else
        warn "Docker's official repository could not be used; falling back to Ubuntu packages."
        rm -f /etc/apt/sources.list.d/docker.list /etc/apt/keyrings/docker.asc
        apt-get update
      fi
    else
      warn "Docker's official download endpoint is unavailable (for example HTTP 403); using Ubuntu packages instead."
      rm -f /etc/apt/keyrings/docker.asc /etc/apt/sources.list.d/docker.list
    fi

    if [[ "$docker_repo_ok" != true ]]; then
      apt-get update
      DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2
    fi
  fi

  systemctl enable --now docker nginx
  systemctl is-active --quiet docker || die "Docker service did not start. Check: journalctl -u docker -n 80 --no-pager"
  docker info >/dev/null 2>&1 || die "Docker daemon is not responding. Check: systemctl status docker"
  docker compose version >/dev/null 2>&1 || die "Docker Compose is unavailable after installation."
  nginx -t >/dev/null 2>&1 || die "Existing Nginx configuration has an error. No existing Nginx files were changed; inspect with: nginx -t"
  info "OK: Docker daemon, Docker Compose, and existing Nginx configuration passed checks."
}

preflight_network(){
  log "Checking external services and pulling panel images before configuration"
  local code
  curl -fsSIL --connect-timeout 8 --max-time 20 https://github.com/ >/dev/null || die "Cannot reach GitHub. Check server DNS, routing, or outbound HTTPS."
  curl -fsSIL --connect-timeout 8 --max-time 20 https://raw.githubusercontent.com/ >/dev/null || die "Cannot reach raw.githubusercontent.com; installer files cannot be downloaded."
  git ls-remote --exit-code --heads "$REPO" "$BRANCH" >/dev/null 2>&1 || die "Cannot read the Open-X-Panel branch from GitHub: $BRANCH"
  code="$(curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 8 --max-time 20 https://ghcr.io/v2/ || true)"
  [[ "$code" == "401" || "$code" == "200" ]] || die "GitHub Container Registry is unreachable (HTTP ${code:-no response})."
  curl -fsSIL --connect-timeout 8 --max-time 20 https://pypi.org/simple/ >/dev/null || die "PyPI is unreachable; Python package builds or updates may fail."
  info "Downloading and verifying the exact panel images from GHCR..."
  docker pull ghcr.io/alisanx17/open-x-panel-api:latest || die "Cannot pull the API image from GHCR. Confirm GitHub Actions finished and the package is public."
  docker pull ghcr.io/alisanx17/open-x-panel-web:latest || die "Cannot pull the Web image from GHCR. Confirm GitHub Actions finished and the package is public."
  info "OK: GitHub, GHCR, PyPI, repository branch, and both panel images are reachable."
}

create_runtime_env(){
  # Compose requires env_file before it can validate the project.
  # Create it atomically when missing; never overwrite operator settings.
  if [[ ! -s "$APP_DIR/.env" ]]; then
    local session_secret env_admin_pass tmp_env
    session_secret="$(openssl rand -hex 32)"
    env_admin_pass=${ADMIN_PASS//\\/\\\\}
    env_admin_pass=${env_admin_pass//\'/\\\'}
    tmp_env="$(mktemp "$APP_DIR/.env.XXXXXX")"
    cat > "$tmp_env" <<EOF
ADMIN_USERNAME='$ADMIN_USER'
ADMIN_PASSWORD='$env_admin_pass'
SESSION_SECRET='$session_secret'
COOKIE_SECURE=auto
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
TRUST_CF_HEADER=false
API_HOST_PORT=$API_HOST_PORT
WEB_HOST_PORT=$WEB_HOST_PORT
EOF
    chmod 600 "$tmp_env"
    mv -f "$tmp_env" "$APP_DIR/.env"
    info "Created secure .env automatically."
  else
    chmod 600 "$APP_DIR/.env"
    if ! grep -q '^API_HOST_PORT=' "$APP_DIR/.env"; then printf '\nAPI_HOST_PORT=%s\n' "$API_HOST_PORT" >> "$APP_DIR/.env"; fi
    if ! grep -q '^WEB_HOST_PORT=' "$APP_DIR/.env"; then printf 'WEB_HOST_PORT=%s\n' "$WEB_HOST_PORT" >> "$APP_DIR/.env"; fi
    info "Existing .env detected; preserving its existing values."
  fi

  API_HOST_PORT="$(sed -n 's/^API_HOST_PORT=//p' "$APP_DIR/.env" | tail -1)"
  WEB_HOST_PORT="$(sed -n 's/^WEB_HOST_PORT=//p' "$APP_DIR/.env" | tail -1)"
  [[ "$API_HOST_PORT" =~ ^[0-9]{1,5}$ && "$WEB_HOST_PORT" =~ ^[0-9]{1,5}$ ]] || die ".env host port settings are invalid."
  local missing=()
  for key in ADMIN_USERNAME ADMIN_PASSWORD SESSION_SECRET; do
    if ! grep -Eq "^'${key}'=" "$APP_DIR/.env" && ! grep -Eq "^${key}=" "$APP_DIR/.env"; then
      missing+=("$key")
    fi
  done
  (("${#missing[@]}" == 0)) || die ".env is missing required settings: ${missing[*]}. Existing file was preserved."
}

validate_compose_config(){
  log "Validating Docker Compose configuration"
  if ! docker compose config -q; then
    warn "Compose validation failed; checking runtime environment file."
    if [[ ! -s "$APP_DIR/.env" ]]; then create_runtime_env; fi
    docker compose config -q || die "Docker Compose configuration is invalid. No containers were started. Run: cd $APP_DIR && docker compose config"
  fi
  info "OK: Docker Compose configuration is valid."
}

install_application(){
  log "Preparing application source"
  if [[ ! -e "$APP_DIR" ]]; then
    git clone --depth 1 --branch "$BRANCH" "$REPO" "$APP_DIR"
  else
    [[ -d "$APP_DIR/.git" ]] || die "Existing application directory is not a Git checkout; no files were changed."
    [[ "$(git -C "$APP_DIR" remote get-url origin 2>/dev/null || true)" == "$REPO" ]] || die "Existing checkout has a different Git remote; no files were changed."
    [[ "$(git -C "$APP_DIR" branch --show-current 2>/dev/null || true)" == "$BRANCH" ]] || die "Existing checkout is on a different branch; no files were changed."
    info "Reusing existing checkout. Local changes and .env will be preserved."
  fi
  cd "$APP_DIR"
  [[ -f docker-compose.yml && -f backend/app/main.py && -f frontend-nginx.conf && -f uninstall-panel.sh ]] || die "Project structure is incomplete; required install or uninstall files are missing."
  install -d -m 755 /var/lib/openx-agent/run /var/lib/openx-agent/instances /etc/openx-agent/instances
  install -d -o root -g 10001 -m 0750 /etc/openx-backpack
  if [[ ! -s /etc/openx-backpack/node-encryption.key ]]; then
    umask 077
    openssl rand 32 > /etc/openx-backpack/node-encryption.key
  fi
  chown root:10001 /etc/openx-backpack/node-encryption.key
  chmod 0640 /etc/openx-backpack/node-encryption.key
  create_runtime_env
  chmod 755 "$APP_DIR/uninstall-panel.sh"
  validate_compose_config
  log "Starting prebuilt panel containers"
  docker compose pull
  docker compose up -d
  local ok=false i
  for i in {1..40}; do
    if curl -fsS "http://127.0.0.1:${API_HOST_PORT}/api/health" -o /tmp/openx-health.json && grep -q '"status":"ok"' /tmp/openx-health.json; then ok=true; break; fi
    sleep 3
  done
  [[ "$ok" == true ]] || { docker compose logs --tail=100; die "API did not become ready within 120 seconds."; }
}

ensure_openx_nginx_include(){
  local conf=/etc/nginx/nginx.conf include_line="    include /etc/nginx/sites-enabled/open-x-panel;"
  # If a pre-existing wildcard already loads this exact site, do not add a duplicate.
  if nginx -T 2>/dev/null | grep -Fq "# configuration file /etc/nginx/sites-enabled/open-x-panel:"; then
    return 0
  fi
  cp -a "$conf" "$conf.openx-backup"
  python3 - "$conf" "$include_line" <<'PY'
import re,sys,tempfile,os
path,line=sys.argv[1],sys.argv[2]
text=open(path,encoding="utf-8").read()
if re.search(r'(?m)^[ \t]*include[ \t]+/etc/nginx/sites-enabled/open-x-panel;[ \t]*$',text):
    raise SystemExit(0)
matches=list(re.finditer(r'(?m)^[ \t]*http[ \t]*\{',text))
if not matches:
    raise SystemExit("Nginx http{} block not found")
m=matches[0]; depth=1; quote=None; esc=False; comment=False; end=None
for i in range(m.end(),len(text)):
    c=text[i]
    if comment:
        if c=="\n": comment=False
        continue
    if quote:
        if esc: esc=False
        elif c=="\\": esc=True
        elif c==quote: quote=None
        continue
    if c=="#": comment=True
    elif c in ("'",'"'): quote=c
    elif c=="{": depth+=1
    elif c=="}":
        depth-=1
        if depth==0: end=i; break
if end is None: raise SystemExit("Unclosed Nginx http{} block")
updated=text[:end]+line+"\n"+text[end:]
fd,tmp=tempfile.mkstemp(prefix=".nginx-openx-",dir=os.path.dirname(path))
with os.fdopen(fd,"w",encoding="utf-8") as f: f.write(updated)
os.chmod(tmp,os.stat(path).st_mode & 0o777)
os.replace(tmp,path)
PY
}

configure_web(){
  log "Configuring Nginx"
  [[ ! -e "$NGINX_SITE" && ! -L "$NGINX_SITE" && ! -e "$NGINX_LINK" && ! -L "$NGINX_LINK" ]] || die "Nginx configuration path is occupied; no existing file will be overwritten."
  cat > "$NGINX_SITE" <<EOF
# Managed by Open X Panel installer
server {
    listen $WEB_PORT;
    server_name $DOMAIN;
    client_max_body_size 10m;
    location / {
        proxy_pass http://127.0.0.1:${WEB_HOST_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_connect_timeout 15s;
        proxy_send_timeout 1000s;
        proxy_read_timeout 1000s;
    }
}
EOF
  ln -sfn "$NGINX_SITE" "$NGINX_LINK"
  if ! ensure_openx_nginx_include || ! nginx -t; then
    [[ -f /etc/nginx/nginx.conf.openx-backup ]] && cp -a /etc/nginx/nginx.conf.openx-backup /etc/nginx/nginx.conf
    rm -f "$NGINX_LINK" "$NGINX_SITE" /etc/nginx/nginx.conf.openx-backup
    die "Nginx validation failed; Open X configuration was rolled back."
  fi
  if ! systemctl reload nginx; then
    [[ -f /etc/nginx/nginx.conf.openx-backup ]] && cp -a /etc/nginx/nginx.conf.openx-backup /etc/nginx/nginx.conf
    rm -f "$NGINX_LINK" "$NGINX_SITE" /etc/nginx/nginx.conf.openx-backup
    nginx -t && systemctl reload nginx || true
    die "Nginx reload failed; Open X configuration was rolled back."
  fi
  rm -f /etc/nginx/nginx.conf.openx-backup
  if [[ "$TLS_AVAILABLE" == true ]]; then
    log "Obtaining HTTPS certificate"
    local args=(--nginx --non-interactive --agree-tos -d "$DOMAIN" --redirect)
    if [[ -n "$EMAIL" ]]; then args+=(--email "$EMAIL"); else args+=(--register-unsafely-without-email); fi
    certbot "${args[@]}"
    nginx -t
    systemctl reload nginx
    curl -fsS --max-time 15 "https://$DOMAIN/api/health" | grep -q '"status":"ok"' || die "HTTPS health check failed."
  else
    warn "HTTPS was not configured because the standard validation ports are unavailable."
    warn "The panel is currently reachable over HTTP only; protect access with a trusted TLS proxy or configure HTTPS separately."
    curl -fsS --max-time 15 "http://127.0.0.1:$WEB_PORT/api/health" | grep -q '"status":"ok"' || die "HTTP health check failed on selected port $WEB_PORT."
  fi
  curl -fsS --max-time 15 "http://127.0.0.1:${WEB_HOST_PORT}/" >/dev/null || die "Internal web server check failed."
  docker compose ps --status running | grep -q openx-panel-api || die "API container is not running."
  docker compose ps --status running | grep -q openx-panel-web || die "Web container is not running."
  if [[ "$TLS_AVAILABLE" == true ]]; then
    openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" </dev/null 2>/dev/null | openssl x509 -noout -checkend 86400 >/dev/null || die "TLS certificate validation failed."
  fi
}

bootstrap(){
  [[ $EUID -eq 0 ]] || die "Run this script as root."
  . /etc/os-release
  [[ "$ID" == ubuntu && ( "$VERSION_ID" == "22.04" || "$VERSION_ID" == "24.04" ) ]] || die "Ubuntu 22.04 and 24.04 are the only supported versions."
  if ! command -v curl >/dev/null 2>&1 || ! command -v openssl >/dev/null 2>&1 || ! command -v ss >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y curl openssl iproute2 ca-certificates
  fi
}

main(){
  printf '\n  Open X Panel V2 - Experimental branch installer\n'
  printf '  Guided setup with server, DNS, and HTTPS checks\n'
  bootstrap
  syscheck
  install_packages
  preflight_network
  ask_settings
  check_dns
  install_application
  configure_web
  log "Final checks"
  if [[ "$TLS_AVAILABLE" == true ]]; then
    printf '\n  Panel: https://%s\n' "$DOMAIN"
  else
    printf '\n  Panel: http://%s:%s\n' "$DOMAIN" "$WEB_PORT"
  fi
  printf '  Admin: %s\n' "$ADMIN_USER"
  if [[ -n "$ADMIN_PASS" ]]; then printf '  Admin password: %s\n' "$ADMIN_PASS"; fi
  printf '  Install directory: %s\n' "$APP_DIR"
  printf '  View logs: cd %s && docker compose logs -f\n' "$APP_DIR"
  printf '\n  BackPack: Add installed nodes from the panel. SSH passwords are stored encrypted.\n'
  printf '  Safe uninstall: bash %s/uninstall-panel.sh\n\n' "$APP_DIR"
}
main "$@"
