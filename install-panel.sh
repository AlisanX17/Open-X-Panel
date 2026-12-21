#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO="https://github.com/AlisanX17/Open-X-Panel.git"
BRANCH="release/v2.0.0-installer"
APP_DIR="/opt/open-x-panel"
NGINX_SITE="/etc/nginx/sites-available/open-x-panel"
NGINX_LINK="/etc/nginx/sites-enabled/open-x-panel"
STEP=0
DOMAIN=""
ADMIN_USER=""
ADMIN_PASS=""
SERVER_IP=""
EMAIL=""

log(){ printf '\n\033[1;36m[ %02d ]\033[0m %s\n' "$((++STEP))" "$*"; }
info(){ printf '      %s\n' "$*"; }
warn(){ printf '\033[1;33m[هشدار]\033[0m %s\n' "$*" >&2; }
die(){ printf '\n\033[1;31m[خطا]\033[0m %s\n' "$*" >&2; exit 1; }
cleanup(){ unset ADMIN_PASS ADMIN_PASS2 SESSION_SECRET 2>/dev/null || true; }
trap cleanup EXIT

syscheck(){
  local os ram disk ip port holder bad=0
  . /etc/os-release
  printf '\n  بررسی اولیه سرور\n'
  if [[ "$ID" == ubuntu && ( "$VERSION_ID" == "22.04" || "$VERSION_ID" == "24.04" ) ]]; then
    info "✓ سیستم عامل: $PRETTY_NAME"
  else
    warn "این نصب‌کننده فقط Ubuntu 22.04 و 24.04 را پشتیبانی می‌کند."
    bad=1
  fi
  [[ -d /run/systemd/system ]] && info "✓ systemd فعال است" || { warn "systemd در دسترس نیست."; bad=1; }
  [[ $EUID -eq 0 ]] && info "✓ دسترسی root" || { warn "اسکریپت باید با root اجرا شود."; bad=1; }
  ram="$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)"
  disk="$(df -Pm / | awk 'NR==2 {print $4}')"
  info "RAM: ${ram} MB"
  info "فضای آزاد ریشه: ${disk} MB"
  (( ram >= 1024 )) || warn "RAM کمتر از ۱ گیگابایت است؛ اجرای پنل ممکن است با کمبود حافظه روبه‌رو شود."
  (( disk >= 3000 )) || warn "کمتر از ۳ گیگابایت فضای آزاد وجود دارد."
  ip="$(curl -4fsS --connect-timeout 5 --max-time 10 https://api.ipify.org 2>/dev/null || true)"
  [[ -n "$ip" ]] && info "IP عمومی: $ip" || { warn "تشخیص IP عمومی ناموفق بود."; bad=1; }
  for port in 80 443 8000 8088; do
    holder="$(ss -Hltn "sport = :$port" 2>/dev/null | head -1 || true)"
    if [[ -n "$holder" ]]; then
      if [[ "$port" == 80 || "$port" == 443 ]]; then
        info "پورت $port در حال استفاده است؛ پس از بررسی Nginx تنظیم می‌شود."
      else
        warn "پورت داخلی $port از قبل اشغال است؛ احتمال تداخل وجود دارد."
        bad=1
      fi
    else info "✓ پورت $port آزاد است"; fi
  done
  [[ $bad -eq 0 ]] || die "بررسی اولیه ناموفق بود؛ قبل از نصب موارد بالا را برطرف کنید."
  SERVER_IP="$ip"
}

ask_settings(){
  printf '\n  تنظیمات پنل\n'
  read -r -p "  دامنه پنل (مثلاً panel.example.com): " DOMAIN
  [[ "$DOMAIN" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] || die "دامنه معتبر نیست."
  [[ ! -e "$APP_DIR" ]] || die "$APP_DIR از قبل وجود دارد؛ نصب متوقف شد."
  [[ ! -e "$NGINX_SITE" && ! -L "$NGINX_SITE" ]] || die "فایل تنظیم Nginx از قبل وجود دارد؛ برای جلوگیری از بازنویسی نصب متوقف شد."
  [[ ! -e "$NGINX_LINK" && ! -L "$NGINX_LINK" ]] || die "پیوند Nginx از قبل وجود دارد؛ برای جلوگیری از تغییر سایت دیگر نصب متوقف شد."
  if command -v nginx >/dev/null 2>&1 && nginx -T 2>/dev/null | grep -Fq "server_name $DOMAIN;"; then
    die "دامنه $DOMAIN در تنظیمات فعلی Nginx استفاده شده است."
  fi
  read -r -p "  ایمیل برای اعلان‌های گواهی (اختیاری، Enter برای رد کردن): " EMAIL
  if [[ -n "$EMAIL" && ! "$EMAIL" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]]; then die "ایمیل معتبر نیست."; fi
  read -r -p "  نام کاربری مدیر [admin]: " ADMIN_USER
  ADMIN_USER="${ADMIN_USER:-admin}"
  [[ "$ADMIN_USER" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die "نام کاربری باید ۳ تا ۳۲ نویسه باشد."
  printf '  رمز مدیر (Enter = ساخت رمز تصادفی قوی): '
  read -r -s ADMIN_PASS; printf '\n'
  if [[ -z "$ADMIN_PASS" ]]; then
    ADMIN_PASS="$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)"
    info "رمز تصادفی ساخته شد؛ در پایان فقط یک‌بار نمایش داده می‌شود."
  else
    [[ ${#ADMIN_PASS} -ge 14 ]] || die "رمز باید حداقل ۱۴ نویسه داشته باشد."
    printf '  تکرار رمز مدیر: '
    read -r -s ADMIN_PASS2; printf '\n'
    [[ "$ADMIN_PASS" == "$ADMIN_PASS2" ]] || die "رمزها یکسان نیستند."
  fi
}

check_dns(){
  log "بررسی انتشار DNS دامنه"
  local resolved="" i
  for i in {1..12}; do
    resolved="$(getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u | tr '\n' ' ' || true)"
    [[ -n "$resolved" ]] && break
    info "رکورد A هنوز پیدا نشده؛ تلاش $i از ۱۲"
    sleep 5
  done
  [[ -n "$resolved" ]] || die "رکورد A دامنه پیدا نشد."
  if ! grep -qw "$SERVER_IP" <<< "$resolved"; then
    die "رکورد A دامنه ($resolved) شامل IP این سرور ($SERVER_IP) نیست. DNS را اصلاح کنید."
  fi
  info "✓ دامنه به IP این سرور اشاره می‌کند: $SERVER_IP"
}

install_packages(){
  log "نصب پیش‌نیازها"
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl gnupg nginx certbot python3-certbot-nginx openssl git openssh-client
  if ! docker compose version >/dev/null 2>&1; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" > /etc/apt/sources.list.d/docker.list
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  fi
  systemctl enable --now docker nginx
  docker compose version
}

install_application(){
  log "دریافت کد شاخه آزمایشی"
  [[ ! -e "$APP_DIR" ]] || die "$APP_DIR از قبل وجود دارد؛ برای جلوگیری از بازنویسی اطلاعات نصب متوقف شد."
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$APP_DIR"
  cd "$APP_DIR"
  [[ -f docker-compose.yml && -f backend/app/main.py && -f frontend-nginx.conf && -f uninstall-panel.sh ]] || die "ساختار پروژه ناقص است؛ فایل‌های اصلی نصب یا حذف پیدا نشدند."
  install -d -m 755 /var/lib/openx-agent/run /var/lib/openx-agent/instances /etc/openx-agent/instances
  install -d -m 700 /etc/openx-backpack
  if [[ ! -s /etc/openx-backpack/id_ed25519 ]]; then
    ssh-keygen -q -t ed25519 -N '' -C 'openx-panel-backpack' -f /etc/openx-backpack/id_ed25519
  fi
  chmod 600 /etc/openx-backpack/id_ed25519
  chmod 644 /etc/openx-backpack/id_ed25519.pub
  touch /etc/openx-backpack/known_hosts
  chmod 600 /etc/openx-backpack/known_hosts
  SESSION_SECRET="$(openssl rand -hex 32)"
  local env_admin_pass
  env_admin_pass=${ADMIN_PASS//\\/\\\\}
  env_admin_pass=${env_admin_pass//\'/\\\'}
  cat > .env <<EOF
ADMIN_USERNAME='$ADMIN_USER'
ADMIN_PASSWORD='$env_admin_pass'
SESSION_SECRET='$SESSION_SECRET'
COOKIE_SECURE=true
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
TRUST_CF_HEADER=false
BACKPACK_HOST=host.docker.internal
BACKPACK_PORT=22222
BACKPACK_USERNAME=openx-backpack
EOF
  chmod 600 .env
  chmod 755 "$APP_DIR/uninstall-panel.sh"
  docker compose config -q
  log "ساخت و اجرای کانتینرها"
  docker compose up -d --build
  local ok=false i
  for i in {1..40}; do
    if curl -fsS http://127.0.0.1:8000/api/health -o /tmp/openx-health.json && grep -q '"status":"ok"' /tmp/openx-health.json; then ok=true; break; fi
    sleep 3
  done
  [[ "$ok" == true ]] || { docker compose logs --tail=100; die "API پس از ۱۲۰ ثانیه آماده نشد."; }
}

configure_web(){
  log "پیکربندی Nginx"
  [[ ! -e "$NGINX_SITE" && ! -L "$NGINX_SITE" && ! -e "$NGINX_LINK" && ! -L "$NGINX_LINK" ]] || die "مسیر تنظیم Nginx اشغال است؛ هیچ فایل موجودی بازنویسی نمی‌شود."
  cat > "$NGINX_SITE" <<EOF
# Managed by Open X Panel installer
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
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
EOF
  ln -sfn "$NGINX_SITE" "$NGINX_LINK"
  nginx -t
  systemctl reload nginx
  log "گرفتن گواهی HTTPS"
  local args=(--nginx --non-interactive --agree-tos -d "$DOMAIN" --redirect)
  if [[ -n "$EMAIL" ]]; then args+=(--email "$EMAIL"); else args+=(--register-unsafely-without-email); fi
  certbot "${args[@]}"
  nginx -t
  systemctl reload nginx
  curl -fsS --max-time 15 "https://$DOMAIN/api/health" | grep -q '"status":"ok"' || die "آزمون HTTPS ناموفق بود."
  curl -fsS --max-time 15 http://127.0.0.1:8088/ >/dev/null || die "آزمون پاسخ وب‌سرور داخلی ناموفق بود."
  docker compose ps --status running | grep -q openx-panel-api || die "کانتینر API در وضعیت running نیست."
  docker compose ps --status running | grep -q openx-panel-web || die "کانتینر وب در وضعیت running نیست."
  openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" </dev/null 2>/dev/null | openssl x509 -noout -checkend 86400 >/dev/null || die "اعتبار گواهی TLS تأیید نشد."
}

bootstrap(){
  [[ $EUID -eq 0 ]] || die "اسکریپت را با root اجرا کنید."
  . /etc/os-release
  [[ "$ID" == ubuntu && ( "$VERSION_ID" == "22.04" || "$VERSION_ID" == "24.04" ) ]] || die "فقط Ubuntu 22.04 و 24.04 پشتیبانی می‌شود."
  if ! command -v curl >/dev/null 2>&1 || ! command -v openssl >/dev/null 2>&1 || ! command -v ss >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y curl openssl iproute2 ca-certificates
  fi
}

main(){
  printf '\n  Open X Panel V2 - نصب‌کننده شاخه آزمایشی\n'
  printf '  نصب مرحله‌ای با بررسی سرور، DNS و HTTPS\n'
  bootstrap
  syscheck
  ask_settings
  check_dns
  install_packages
  install_application
  configure_web
  log "پایان و بررسی نهایی"
  printf '\n  ✓ پنل: https://%s\n' "$DOMAIN"
  printf '  ✓ مدیر: %s\n' "$ADMIN_USER"
  if [[ -n "$ADMIN_PASS" ]]; then printf '  رمز مدیر: %s\n' "$ADMIN_PASS"; fi
  printf '  مسیر نصب: %s\n' "$APP_DIR"
  printf '  مشاهده گزارش: cd %s && docker compose logs -f\n' "$APP_DIR"
  printf '\n  کلید عمومی اختصاصی BackPack:\n'
  cat /etc/openx-backpack/id_ed25519.pub
  printf '\n  برای فعال‌سازی، کلید عمومی را به حساب محدود نود اضافه و کلید میزبان SSH را پس از بررسی مستقل در /etc/openx-backpack/known_hosts ثبت کنید.\n'
  printf '  حذف محافظه‌کارانه: bash %s/uninstall-panel.sh\n\n' "$APP_DIR"
}
main "$@"
