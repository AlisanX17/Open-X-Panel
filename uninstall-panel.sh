#!/usr/bin/env bash
set -Eeuo pipefail
APP_DIR="/opt/open-x-panel"
[[ $EUID -eq 0 ]] || { echo "با root اجرا کنید."; exit 1; }
[[ -d "$APP_DIR" ]] || { echo "نصب در $APP_DIR پیدا نشد."; exit 1; }
echo "این عملیات کانتینرها و فایل‌های برنامه را حذف می‌کند."
echo "دیتابیس Docker volume، فایل .env و گواهی TLS حفظ می‌شوند."
read -r -p "برای توقف و حذف برنامه، عبارت REMOVE-APP را وارد کنید: " CONFIRM
[[ "$CONFIRM" == "REMOVE-APP" ]] || { echo "لغو شد."; exit 0; }
cd "$APP_DIR"
docker compose down
rm -f /etc/nginx/sites-enabled/open-x-panel /etc/nginx/sites-available/open-x-panel
nginx -t && systemctl reload nginx
echo "برنامه متوقف و فایل‌های Nginx حذف شدند."
echo "داده‌ها و تنظیمات در $APP_DIR و volume با نام openx-data باقی مانده‌اند."
echo "برای حذف کامل داده‌ها، ابتدا از آن‌ها نسخه پشتیبان تهیه کنید؛ این اسکریپت عمداً volume را حذف نمی‌کند."
