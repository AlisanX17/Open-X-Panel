# نصب و ارتقا — نسخه ۲.۰.۰ (پنل OpenVPN)

> فقط پوشه `/opt/Open-X-Panel`، volume پنل، سرویس جدید `openx-agent` و (در مرحلهٔ آخر) تنظیمات `openvpn-server@server` دست می‌خورند.
> پورت‌های 80/443، Cloudflare Tunnel و سرویس‌های دیگر (Fars Chat، Artemis، X7) تغییری نمی‌کنند.

## معماری
- **پنل** (کانتینر بدون دسترسی root): دیتابیس، کاربران، حجم و زمان، رابط وب.
- **openx-agent** (سرویس کوچک روی خود VPS، فقط کتابخانهٔ استاندارد پایتون): با easy-rsa گواهی می‌سازد/باطل می‌کند، فایل `.ovpn` می‌سازد، اتصال را قطع می‌کند و مصرف را از OpenVPN می‌خواند.
- ارتباط پنل و agent فقط از طریق یک **Unix socket** است (`/var/lib/openx-agent/run/agent.sock`)، نه شبکه، و هر درخواست توکن دارد.

## ۱) پشتیبان‌گیری (الزامی)
```bash
mkdir -p /root/openx-backups && TS=$(date +%Y%m%d-%H%M%S)
tar czf /root/openx-backups/files-$TS.tgz -C /opt Open-X-Panel
docker run --rm -v open-x-panel_openx-data:/data -v /root/openx-backups:/b alpine tar czf /b/data-$TS.tgz -C /data .
cp -a /etc/openvpn/server /root/openx-backups/openvpn-server-$TS
```

## ۲) کپی فایل‌ها
`index.html`، `assets/`، `backend/`، `agent/` و `docs/` را روی `/opt/Open-X-Panel` کپی کنید. فایل‌های `.env`، `docker-compose.yml` و `frontend-nginx.conf` سرور را **با فایل بسته جایگزین نکنید**.

## ۳) نصب agent (OpenVPN را restart نمی‌کند)
```bash
cd /opt/Open-X-Panel/agent && bash install.sh
```
خروجی باید `active` را نشان بدهد. این اسکریپت `AGENT_TOKEN` را خودش در `.env` می‌نویسد (بدون چاپ).

## ۴) اتصال کانتینر پنل به agent
در `docker-compose.yml` سرور، زیر `volumes:` سرویس `openx-api` یک خط اضافه کنید:
```bash
cd /opt/Open-X-Panel
sed -i 's#^\([[:space:]]*\)- openx-data:/data$#&\n\1- /var/lib/openx-agent/run:/agent#' docker-compose.yml
grep -n "agent" docker-compose.yml
```

## ۵) اجرای پنل
```bash
docker compose up -d --build openx-api
docker compose restart openx-web
docker logs --tail=20 openx-panel-api
curl -s http://127.0.0.1:8000/api/health
```
باید نسخه `2.0.0` را ببینید. migration جدید (`003_vpn`) خودکار و با پشتیبان از دیتابیس اعمال می‌شود؛ جدول‌های قدیمی حذف نمی‌شوند.

## ۶) فعال‌سازی مدیریت OpenVPN (⚠ چند ثانیه قطع اتصال)
بدون این مرحله، ساخت کاربر و دانلود کانفیگ کار می‌کند ولی «آنلاین‌ها»، شمارش حجم و قطع کاربر کار نمی‌کند. زمانی اجرا کنید که کاربران وصل نیستند یا قطع چند ثانیه‌ای مهم نیست.
```bash
cd /opt/Open-X-Panel/agent && bash enable-management.sh
```
دو خط به `server.conf` اضافه می‌کند (`management` روی 127.0.0.1 با رمز، و `client-config-dir`)، از فایل پشتیبان می‌گیرد، OpenVPN را restart می‌کند و اگر بالا نیامد تنظیمات قبلی را خودش برمی‌گرداند.

## نکات عملکرد
- مصرف هر ۱۰ ثانیه از OpenVPN خوانده و هر ۱۵ ثانیه محدودیت‌ها اعمال می‌شود؛ پس ممکن است کاربر چند ثانیه بعد از اتمام حجم/زمان هنوز وصل بماند و چند مگابایت بیشتر مصرف کند. ترافیک ثانیه‌های آخرِ پیش از قطع اتصال ممکن است شمرده نشود.
- قطع کامل است (نه کاهش سرعت): کاربر غیرفعال با فایلی در `ccd` رد می‌شود و اتصال فعلی‌اش بسته می‌شود. تمدید، دوباره فعالش می‌کند و **نیازی به فایل `.ovpn` جدید نیست**.
- حذف کاربر، گواهی را باطل می‌کند (CRL). نام کاربری حذف‌شده دوباره قابل استفاده نیست.
- اگر پنل خاموش باشد، محدودیت جدیدی اعمال نمی‌شود (docker آن را خودکار دوباره بالا می‌آورد).
- مصرف فقط تا زمانی که مدیریت OpenVPN فعال است شمرده می‌شود.

## بازگردانی
```bash
cd /opt/Open-X-Panel && docker compose down
docker run --rm -v open-x-panel_openx-data:/data -v /root/openx-backups:/b alpine sh -c "rm -rf /data/* && tar xzf /b/data-<TS>.tgz -C /data"
tar xzf /root/openx-backups/files-<TS>.tgz -C /opt && docker compose up -d --build openx-api
# برگرداندن تنظیمات OpenVPN (در صورت نیاز):
cp /etc/openvpn/server/server.conf.bak-<TS> /etc/openvpn/server/server.conf && systemctl restart openvpn-server@server
# حذف agent: bash /opt/Open-X-Panel/agent/uninstall.sh
```

## فراموشی رمز مدیر
```bash
docker compose exec openx-api python -m app.cli reset-password <username>
```
