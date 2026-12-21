#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

APP_DIR="/opt/open-x-panel"
NGINX_SITE="/etc/nginx/sites-available/open-x-panel"
NGINX_LINK="/etc/nginx/sites-enabled/open-x-panel"
NGINX_MAIN="/etc/nginx/nginx.conf"

[[ $EUID -eq 0 ]] || { echo "با root اجرا کنید."; exit 1; }
[[ -d "$APP_DIR" && -f "$APP_DIR/docker-compose.yml" ]] || { echo "نصب معتبر در $APP_DIR پیدا نشد."; exit 1; }

echo "این عملیات کانتینرهای Open X Panel و فقط تنظیم Nginx متعلق به همین نصب را حذف می‌کند."
echo "فایل‌های برنامه، .env، دیتابیس Docker volume و گواهی TLS حفظ می‌شوند."
read -r -p "برای توقف و حذف تنظیمات وب، عبارت REMOVE-APP را وارد کنید: " CONFIRM
[[ "$CONFIRM" == "REMOVE-APP" ]] || { echo "لغو شد."; exit 0; }
PURGE_DATA=false
read -r -p "برای حذف دائمی دیتابیس Docker، فایل .env و سورس پنل، عبارت PURGE-DATA را وارد کنید؛ در غیر این صورت داده‌ها حفظ می‌شوند: " PURGE_CONFIRM
[[ "$PURGE_CONFIRM" == "PURGE-DATA" ]] && PURGE_DATA=true

if [[ -e "$NGINX_LINK" && ! -L "$NGINX_LINK" ]]; then
  echo "مسیر سایت فعال یک فایل معمولی است؛ برای جلوگیری از حذف فایل نامرتبط عملیات متوقف شد."
  exit 1
fi
if [[ -L "$NGINX_LINK" ]] && [[ "$(readlink -f "$NGINX_LINK")" != "$(readlink -f "$NGINX_SITE")" ]]; then
  echo "پیوند Nginx به فایل دیگری اشاره می‌کند؛ برای جلوگیری از حذف تنظیم نامرتبط عملیات متوقف شد."
  exit 1
fi
if [[ -e "$NGINX_SITE" ]] && ! grep -q '^# Managed by Open X Panel installer$' "$NGINX_SITE"; then
  echo "فایل Nginx نشانگر مالکیت این نصب را ندارد؛ برای امنیت دست‌نخورده باقی می‌ماند."
  exit 1
fi

cd "$APP_DIR"
removed_nginx=false
backup=""
link_backup=""
main_backup=""
had_link=false
had_include=false

if [[ -f "$NGINX_SITE" ]]; then
  backup="$(mktemp)"
  link_backup="$(mktemp)"
  cp -a "$NGINX_SITE" "$backup"
  main_backup="$(mktemp)"
  cp -a "$NGINX_MAIN" "$main_backup"
  if grep -Eq '^[[:space:]]*include[[:space:]]+/etc/nginx/sites-enabled/open-x-panel;[[:space:]]*$' "$NGINX_MAIN"; then
    had_include=true
    python3 - "$NGINX_MAIN" <<'PY'
import re,sys
p=sys.argv[1]
s=open(p,encoding="utf-8").read()
s=re.sub(r'(?m)^[ \t]*include[ \t]+/etc/nginx/sites-enabled/open-x-panel;[ \t]*\n?', '', s)
open(p,"w",encoding="utf-8").write(s)
PY
  fi
  if [[ -L "$NGINX_LINK" ]]; then
    cp -a "$NGINX_LINK" "$link_backup"
    had_link=true
  fi

  rm -f "$NGINX_LINK" "$NGINX_SITE"
  if ! nginx -t; then
    cp -a "$backup" "$NGINX_SITE"
    if [[ "$had_link" == true ]]; then cp -a "$link_backup" "$NGINX_LINK"; fi
    cp -a "$main_backup" "$NGINX_MAIN"
    rm -f "$backup" "$link_backup" "$main_backup"
    echo "آزمون Nginx ناموفق بود؛ تنظیم قبلی بازیابی شد و کانتینرها دست‌نخورده ماندند."
    exit 1
  fi
  if ! systemctl reload nginx; then
    cp -a "$backup" "$NGINX_SITE"
    if [[ "$had_link" == true ]]; then cp -a "$link_backup" "$NGINX_LINK"; fi
    cp -a "$main_backup" "$NGINX_MAIN"
    nginx -t && systemctl reload nginx || true
    rm -f "$backup" "$link_backup" "$main_backup"
    echo "بارگذاری مجدد Nginx ناموفق بود؛ تنظیم قبلی بازیابی شد و کانتینرها دست‌نخورده ماندند."
    exit 1
  fi
  removed_nginx=true
  rm -f "$backup" "$link_backup" "$main_backup"
else
  echo "تنظیم Nginx این نصب پیدا نشد؛ هیچ فایل نامرتبطی حذف نشد."
fi

# Stop containers only after the web-server configuration has passed validation
# and Nginx has reloaded successfully. Keep the named Docker volume intact.
if [[ "$PURGE_DATA" == true ]]; then
  docker compose down --remove-orphans --volumes
  cd /
  rm -rf "$APP_DIR"
  rm -f /etc/openx-backpack/node-encryption.key
  rmdir /etc/openx-backpack 2>/dev/null || true
  echo "دیتابیس Docker، .env، سورس پنل و کلید رمزنگاری پنل حذف شدند."
else
  docker compose down --remove-orphans
  echo "فایل‌های برنامه، .env، دیتابیس Docker و کلید رمزنگاری حفظ شدند."
fi

echo "کانتینرها متوقف شدند."
[[ "$removed_nginx" == true ]] && echo "تنظیم Nginx متعلق به Open X Panel حذف شد."
echo "گواهی‌های TLS و سرویس‌های نامرتبط دست‌نخورده باقی ماندند."
