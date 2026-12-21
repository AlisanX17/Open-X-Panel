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

cd "$APP_DIR"
docker compose down --remove-orphans

removed_nginx=false
if [[ -L "$NGINX_LINK" ]] && [[ "$(readlink -f "$NGINX_LINK")" != "$(readlink -f "$NGINX_SITE")" ]]; then
  echo "پیوند Nginx به فایل دیگری اشاره می‌کند؛ برای جلوگیری از حذف تنظیم نامرتبط عملیات متوقف شد."
  exit 1
fi

if [[ -f "$NGINX_SITE" ]] && grep -q '^# Managed by Open X Panel installer
  link_backup="$(mktemp)"
  had_link=false
  if [[ -L "$NGINX_LINK" ]]; then
    cp -a "$NGINX_LINK" "$link_backup"
    had_link=true
  fi
  cp -a "$NGINX_SITE" "$backup"
  rm -f "$NGINX_LINK" "$NGINX_SITE"
  if nginx -t; then
    systemctl reload nginx
    removed_nginx=true
    rm -f "$backup" "$link_backup"
  else
    cp -a "$backup" "$NGINX_SITE"
    if [[ "$had_link" == true ]]; then cp -a "$link_backup" "$NGINX_LINK"; fi
    rm -f "$backup" "$link_backup"
    echo "آزمون Nginx پس از حذف ناموفق بود؛ تنظیم قبلی Open X Panel بازیابی شد."
    exit 1
  fi
else
  echo "فایل Nginx با نشانگر این نصب پیدا نشد؛ هیچ تنظیم Nginx حذف نشد."
fi

echo "کانتینرها متوقف شدند."
if [[ "$removed_nginx" == true ]]; then echo "تنظیم Nginx متعلق به Open X Panel حذف شد."; fi
echo "فایل‌های برنامه و .env در $APP_DIR باقی مانده‌اند."
echo "Docker volume دیتابیس و گواهی TLS عمداً حذف نشده‌اند."
echo "برای حذف کامل اطلاعات، ابتدا نسخه پشتیبان تهیه کنید؛ این اسکریپت volume یا گواهی را پاک نمی‌کند."
 "$NGINX_SITE"; then
  backup="$(mktemp)"
  link_backup="$(mktemp)"
  had_link=false
  if [[ -L "$NGINX_LINK" ]]; then
    cp -a "$NGINX_LINK" "$link_backup"
    had_link=true
  fi
  cp -a "$NGINX_SITE" "$backup"
  rm -f "$NGINX_LINK" "$NGINX_SITE"
  if nginx -t; then
    systemctl reload nginx
    removed_nginx=true
    rm -f "$backup" "$link_backup"
  else
    cp -a "$backup" "$NGINX_SITE"
    if [[ "$had_link" == true ]]; then cp -a "$link_backup" "$NGINX_LINK"; fi
    rm -f "$backup" "$link_backup"
    echo "آزمون Nginx پس از حذف ناموفق بود؛ تنظیم قبلی Open X Panel بازیابی شد."
    exit 1
  fi
else
  echo "فایل Nginx با نشانگر این نصب پیدا نشد؛ هیچ تنظیم Nginx حذف نشد."
fi

echo "کانتینرها متوقف شدند."
if [[ "$removed_nginx" == true ]]; then echo "تنظیم Nginx متعلق به Open X Panel حذف شد."; fi
echo "فایل‌های برنامه و .env در $APP_DIR باقی مانده‌اند."
echo "Docker volume دیتابیس و گواهی TLS عمداً حذف نشده‌اند."
echo "برای حذف کامل اطلاعات، ابتدا نسخه پشتیبان تهیه کنید؛ این اسکریپت volume یا گواهی را پاک نمی‌کند."
