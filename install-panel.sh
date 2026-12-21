#!/usr/bin/env bash
set -Eeuo pipefail

REPO="https://github.com/AlisanX17/Open-X-Panel.git"
BRANCH="release/v2.0.0-installer"
APP_DIR="/opt/open-x-panel"
log(){ printf '\n[Open X Panel] %s\n' "$*"; }
die(){ printf '\n[ERROR] %s\n' "$*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "این اسکریپت را با root اجرا کنید."
. /etc/os-release
[[ "${ID:-}" == ubuntu ]] || die "فعلاً فقط Ubuntu پشتیبانی می‌شود."
[[ "${VERSION_ID:-}" == "22.04" || "${VERSION_ID:-}" == "24.04" ]] || die "Ubuntu 22.04 یا 24.04 لازم است."
command -v curl >/dev/null || { apt-get update; apt-get install -y curl; }

read -r -p "دامنه پنل (مثلاً panel.example.com): " DOMAIN
[[ "$DOMAIN" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] || die "دامنه معتبر نیست."
read -r -p "نام کاربری مدیر [admin]: " ADMIN_USER
ADMIN_USER="${ADMIN_USER:-admin}"
[[ "$ADMIN_USER" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die "نام کاربری نامعتبر است."
read -r -s -p "رمز مدیر (حداقل ۱۴ نویسه): " ADMIN_PASS; echo
[[ ${#ADMIN_PASS} -ge 14 ]] || die "رمز باید حداقل ۱۴ نویسه باشد."
read -r -s -p "تکرار رمز مدیر: " ADMIN_PASS2; echo
[[ "$ADMIN_PASS" == "$ADMIN_PASS2" ]] || die "رمزها یکسان نیستند."

log "بررسی DNS دامنه"
SERVER_IP="$(curl -4fsS --max-time 10 https://api.ipify.org || true)"
[[ -n "$SERVER_IP" ]] || die "IP عمومی سرور تشخیص داده نشد."
for i in {1..30}; do
  DNS_IP="$(getent ahostsv4 "$DOMAIN" | awk 'NR==1{print $1}')"
  [[ -n "$DNS_IP" ]] && break
  log "هنوز DNS برای $DOMAIN منتشر نشده؛ ۱۰ ثانیه دیگر بررسی می‌شود."
  sleep 10
done
[[ -n "${DNS_IP:-}" ]] || die "رکورد A دامنه پیدا نشد."
[[ "$DNS_IP" == "$SERVER_IP" ]] || die "رکورد A به $DNS_IP اشاره می‌کند اما IP این سرور $SERVER_IP است. DNS را اصلاح کنید."

log "نصب Docker، Nginx و Certbot"
apt-get update
apt-get install -y ca-certificates curl gnupg nginx certbot python3-certbot-nginx openssl git
if ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker nginx

if [[ -e "$APP_DIR" ]]; then
  die "$APP_DIR از قبل وجود دارد؛ برای جلوگیری از بازنویسی داده‌ها نصب متوقف شد."
fi
log "دریافت نسخه آزمایشی V2"
git clone --depth 1 --branch "$BRANCH" "$REPO" "$APP_DIR"
cd "$APP_DIR"
[[ -f docker-compose.yml && -f backend/app/main.py && -f frontend-nginx.conf ]] || die "ساختار پروژه ناقص است."

SESSION_SECRET="$(openssl rand -hex 32)"
cat > .env <<EOF
ADMIN_USERNAME=$ADMIN_USER
ADMIN_PASSWORD=$ADMIN_PASS
SESSION_SECRET=$SESSION_SECRET
COOKIE_SECURE=true
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
TRUST_CF_HEADER=false
EOF
chmod 600 .env
unset ADMIN_PASS ADMIN_PASS2 SESSION_SECRET

install -d -m 755 /var/lib/openx-agent/run /var/lib/openx-agent/instances /etc/openx-agent/instances /etc/openx-backpack
chmod 755 "$APP_DIR/uninstall-panel.sh"

log "ساخت و اجرای پنل"
docker compose config -q
docker compose up -d --build
HEALTH_OK=false
for i in {1..40}; do
  if curl -fsS http://127.0.0.1:8000/api/health -o /tmp/openx-health.json && grep -q '"status":"ok"' /tmp/openx-health.json; then HEALTH_OK=true; break; fi
  sleep 3
done
[[ "$HEALTH_OK" == true ]] || { docker compose logs --tail=100; die "API بالا نیامد؛ گزارش بالا را بررسی کنید."; }

log "تنظیم Nginx"
cat > "/etc/nginx/sites-available/open-x-panel" <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    client_max_body_size 10m;
    location / {
        proxy_pass http://127.0.0.1:8088;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
ln -sfn /etc/nginx/sites-available/open-x-panel /etc/nginx/sites-enabled/open-x-panel
nginx -t
systemctl reload nginx
log "دریافت گواهی HTTPS"
certbot --nginx --non-interactive --agree-tos --register-unsafely-without-email -d "$DOMAIN" --redirect
nginx -t
systemctl reload nginx
curl -fsS "https://$DOMAIN/api/health" | grep -q '"status":"ok"' || die "آزمون HTTPS موفق نبود."
log "نصب پنل تمام شد: https://$DOMAIN"
echo "نام کاربری مدیر: $ADMIN_USER"
echo "رمز همان رمزی است که هنگام نصب وارد کردید."
echo "مسیر نصب: $APP_DIR"
echo "BackPack هنوز در این نصب‌کننده پیکربندی خودکار نشده است؛ آن را به‌عنوان قابلیت آماده در نظر نگیرید."
