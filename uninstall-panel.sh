#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

APP_DIR="/opt/open-x-panel"
NGINX_SITE="/etc/nginx/sites-available/open-x-panel"
NGINX_LINK="/etc/nginx/sites-enabled/open-x-panel"

[[ $EUID -eq 0 ]] || { echo "با root اجرا کنید."; exit 1; }
[[ -d "$APP_DIR" && -f "$APP_DIR/docker-compose.yml" ]] || { echo "نصب معتبر در $APP_DIR پیدا نشد."; exit 1; }

echo "این عملیات کانتینرهای Open X Panel و فقط تنظیم Nginx متعلق به همین نصب را حذف می‌کند."
echo "فایل‌های برنامه، .env، دیتابیس Docker volume و گواهی TLS حفظ می‌شوند."
read -r -p "برای توقف و حذف تنظیمات وب، عبارت REMOVE-APP را وارد کنید: " CONFIRM
[[ "$CONFIRM" == "REMOVE-APP" ]] || { echo "لغو شد."; exit 0; }

if [[ -L "$NGINX_LINK" ]] && [[ "$(readlink -f "$NGINX_LINK")" != "$(readlink -f "$NGINX_SITE")" ]]; then
  echo "پیوند Nginx به فایل دیگری اشاره می‌کند؛ برای جلوگیری از حذف تنظیم نامرتبط عملیات متوقف شد."
  exit 1
fi
if [[ -e "$NGINX_SITE" ]] && ! grep -q '^# Managed by Open X Panel installer$' "$NGINX_SITE"; then
  echo "فایل Nginx نشانگر مالکیت این نصب را ندارد؛ برای امنیت دست‌نخورده باقی می‌ماند."
  exit 1
fi

cd "$APP_DIR"
docker compose down --remove-orphans

removed_nginx=false
if [[ -f "$NGINX_SITE" ]]; then
  backup="$(mktemp)"
  link_backup="$(mktemp)"
  had_link=false
  cp -a "$NGINX_SITE" "$backup"
  if [[ -L "$NGINX_LINK" ]]; then
    cp -a "$NGINX_LINK" "$link_backup"
    had_link=true
  fi
  rm -f "$NGINX_LINK" "$NGINX_SITE"
  if nginx -t; then
    systemctl reload nginx
    removed_nginx=true
    rm -f "$backup" "$link_backup"
  else
    cp -a "$backup" "$NGINX_SITE"
    if [[ "$had_link" == true ]]; then cp -a "$link_backup" "$NGINX_LINK"; fi
    rm -f "$backup" "$link_backup"
    echo "آزمون Nginx پس از حذف ناموفق بود؛ تنظیم قبلی بازیابی شد."
    exit 1
  fi
else
  echo "تنظیم Nginx این نصب پیدا نشد؛ هیچ فایل نامرتبطی حذف نشد."
fi

echo "کانتینرها متوقف شدند."
[[ "$removed_nginx" == true ]] && echo "تنظیم Nginx متعلق به Open X Panel حذف شد."
echo "فایل‌های برنامه و .env در $APP_DIR باقی مانده‌اند."
echo "Docker volume دیتابیس و گواهی TLS عمداً حذف نشده‌اند."
