#!/usr/bin/env bash
set -Eeuo pipefail
REPO_URL="https://github.com/AlisanX17/Open-X-Panel.git"
DIR="/opt/Open-X-Panel"
log(){ printf '\n[OpenX] %s\n' "$*"; }
die(){ echo "[ERROR] $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "Run as root."
. /etc/os-release
[[ "${ID:-}" == ubuntu && ( "${VERSION_ID:-}" == 22.04 || "${VERSION_ID:-}" == 24.04 ) ]] || die "Ubuntu 22.04/24.04 only."
command -v systemctl >/dev/null || die "systemd required."
read -r -p "Panel subdomain (e.g. panel.example.com): " DOMAIN
[[ "$DOMAIN" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$ ]] || die "Invalid domain."
read -r -p "Admin username [admin]: " ADMIN_USER
ADMIN_USER="${ADMIN_USER:-admin}"
[[ "$ADMIN_USER" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die "Invalid username."
while :; do read -r -s -p "Admin password (min 14 chars): " ADMIN_PASS; echo; [[ ${#ADMIN_PASS} -ge 14 ]] && break; done
read -r -s -p "Repeat password: " ADMIN_PASS2; echo
[[ "$ADMIN_PASS" == "$ADMIN_PASS2" ]] || die "Passwords do not match."
PUBLIC_IP="$(curl -4fsS --max-time 8 https://api.ipify.org 2>/dev/null || true)"
[[ -n "$PUBLIC_IP" ]] || { read -r -p "Public IPv4 of this server: " PUBLIC_IP; }
printf '\nCreate this DNS record yourself:\nA  %s  ->  %s (DNS only)\n' "$DOMAIN" "$PUBLIC_IP"
read -r -p "Press Enter after creating DNS record: "
log "Waiting for DNS propagation (up to 5 minutes)"
OK=0
for _ in $(seq 1 30); do
  if getent ahostsv4 "$DOMAIN" | awk '{print $1}' | grep -Fxq "$PUBLIC_IP"; then OK=1; break; fi
  sleep 10
done
[[ $OK == 1 ]] || die "DNS does not yet resolve to $PUBLIC_IP."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y ca-certificates curl git openssl nginx certbot python3-certbot-nginx
if ! docker compose version >/dev/null 2>&1; then
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" >/etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker nginx
if [[ -d "$DIR/.git" ]]; then
  git -C "$DIR" fetch origin release/v2.0.0-installer
  git -C "$DIR" checkout -f release/v2.0.0-installer
  git -C "$DIR" reset --hard origin/release/v2.0.0-installer
else
  git clone --depth=1 --branch release/v2.0.0-installer "$REPO_URL" "$DIR"
fi
[[ -f "$DIR/docker-compose.yml" && -f "$DIR/backend/Dockerfile" ]] || die "V2 source tree missing."
install -d -m 755 /var/lib/openx-agent/run /var/lib/openx-agent/instances /etc/openx-agent/instances /etc/openx-backpack /var/lib/pg-node/certs
: > /var/lib/pg-node/certs/ssl_cert.pem
chmod 644 /var/lib/pg-node/certs/ssl_cert.pem
SESSION_SECRET="$(openssl rand -hex 32)"
cat >"$DIR/.env" <<ENV
ADMIN_USERNAME=$ADMIN_USER
ADMIN_PASSWORD=$ADMIN_PASS
SESSION_SECRET=$SESSION_SECRET
COOKIE_SECURE=true
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
TRUST_CF_HEADER=false
PASARGUARD_ENABLED=false
ENV
chmod 600 "$DIR/.env"
unset ADMIN_PASS ADMIN_PASS2 SESSION_SECRET
cd "$DIR"
docker compose config -q
docker compose up -d --build
cat >/etc/nginx/sites-available/openx-panel <<NGINX
server {
 listen 80;
 listen [::]:80;
 server_name $DOMAIN;
 location / {
  proxy_pass http://127.0.0.1:8088;
  proxy_http_version 1.1;
  proxy_set_header Host \$host;
  proxy_set_header X-Real-IP \$remote_addr;
  proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
  proxy_set_header X-Forwarded-Proto \$scheme;
 }
}
NGINX
ln -sfn /etc/nginx/sites-available/openx-panel /etc/nginx/sites-enabled/openx-panel
nginx -t && systemctl reload nginx
certbot --nginx --non-interactive --agree-tos --register-unsafely-without-email -d "$DOMAIN" --redirect || die "TLS issuance failed; check DNS and inbound TCP/80."
for _ in $(seq 1 30); do curl -fsS http://127.0.0.1:8000/api/health && break || sleep 2; done
printf '\nPanel: https://%s\nAdmin user: %s\nPassword: the one entered during setup (not printed).\n' "$DOMAIN" "$ADMIN_USER"
echo "BackPack setup helper: run /opt/Open-X-Panel/setup-backpack.sh after it is added to this branch."
