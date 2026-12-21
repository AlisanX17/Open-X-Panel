# Open X Panel V2

پنل فارسی مدیریت مشتریان، سرویس‌ها، سفارش‌ها، پرداخت‌ها و سرورهای VPN.

## نصب روی Ubuntu 22.04 / 24.04

پیش از نصب:
- یک رکورد DNS از نوع A برای زیردامنه پنل به IP عمومی همین سرور بسازید.
- پورت‌های ورودی TCP 80 و 443 را در فایروال سرور و ارائه‌دهنده باز کنید.
- حداقل ۱ گیگابایت RAM و ۳ گیگابایت فضای آزاد پیشنهاد می‌شود؛ برای استفاده واقعی منابع بیشتر در نظر بگیرید.
- نصب باید با دسترسی root انجام شود.

```bash
curl -fsSL https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-one-command/install-panel.sh -o install-panel.sh
bash install-panel.sh
```

نصب‌کننده مشابه روند مرحله‌ای Tlkhoon DNS ابتدا سیستم، حافظه، فضای دیسک، IP و پورت‌ها را بررسی می‌کند؛ سپس دامنه، نام کاربری و رمز مدیر را می‌پرسد، DNS را با IP سرور تطبیق می‌دهد، Docker و Nginx را نصب می‌کند، پنل را بالا می‌آورد و HTTPS را با Certbot فعال می‌کند. ایمیل گواهی اختیاری است. با خالی گذاشتن رمز، رمز تصادفی قوی ساخته و در پایان نمایش داده می‌شود. رمزهای دارای کوتیشن و بک‌اسلش نیز هنگام نوشتن فایل Compose به‌صورت literal escape می‌شوند.

اگر پوشه /opt/open-x-panel یا مسیر تنظیم Nginx مخصوص این پنل از قبل وجود داشته باشد، نصب متوقف می‌شود. همچنین اگر دامنه در تنظیمات فعال Nginx دیده شود، نصب برای جلوگیری از تداخل متوقف خواهد شد. هیچ تنظیم Nginx موجودی بازنویسی نمی‌شود.

## نگهداری

- مسیر نصب: /opt/open-x-panel
- گزارش‌ها: cd /opt/open-x-panel && docker compose logs -f
- راه‌اندازی مجدد: cd /opt/open-x-panel && docker compose restart
- حذف محافظه‌کارانه: bash /opt/open-x-panel/uninstall-panel.sh

حذف‌کننده کانتینرها را متوقف می‌کند و فقط فایل Nginx دارای نشانگر اختصاصی همین نصب را حذف می‌کند. اگر آزمون Nginx پس از حذف شکست بخورد، تنظیم قبلی را بازیابی می‌کند. فایل‌های برنامه، .env، گواهی TLS و Docker volume دیتابیس عمداً حفظ می‌شوند. حذف کامل اطلاعات یک عملیات جداگانه و مخرب است و باید فقط پس از تهیه نسخه پشتیبان انجام شود.

## اتصال BackPack

این شاخه دارای API و صفحه مدیریتی BackPack برای ثبت نودها، مشاهده و مدیریت تونل‌ها و اعمال Setup Link ساخته‌شده روی سرور ایران به نود خارج است. تولید Setup Link و ساخت سمت ایران همچنان از منوی رسمی BackPack روی سرور ایران انجام می‌شود. نصب‌کننده یک جفت‌کلید اختصاصی Ed25519 در `/etc/openx-backpack` می‌سازد و کلید عمومی را در پایان نصب نمایش می‌دهد. برای فعال شدن ارتباط، کلید عمومی باید به حساب SSH محدود روی نود اضافه شود و اثرانگشت کلید میزبان نود پس از بررسی مستقل در فایل `/etc/openx-backpack/known_hosts` قرار گیرد. تا تکمیل این دو مرحله، API عمداً اتصال را رد می‌کند.

مقصد SSH از متغیرهای `BACKPACK_HOST`، `BACKPACK_PORT` و `BACKPACK_USERNAME` در فایل `.env` خوانده می‌شود؛ مقدار پیش‌فرض مقصد `host.docker.internal:22222` است و به پل SSH روی میزبان پنل نیاز دارد. کلید خصوصی فقط به‌صورت read-only داخل کانتینر API mount می‌شود. نصب‌کننده هنوز راه‌اندازی خودکار پل SSH و تأیید اثرانگشت نود را انجام نمی‌دهد. برای اعمال Setup Link، ابتدا نود خارج را ثبت و اثرانگشت SSH آن را از مسیر مستقل بررسی کنید؛ سپس از کارت همان نود گزینه «اعمال لینک ایران» را بزنید. این عملیات تنظیمات تونل روی نود خارج را اعمال یا به‌روزرسانی می‌کند.

## شاخه آزمایشی

این دستور از شاخه release/v2.0.0-one-command استفاده می‌کند و تغییری در شاخه main ایجاد نمی‌کند. این نسخه هنوز روی VPS تمیز Ubuntu به‌صورت سرتاسری آزمون نشده است؛ پیش از استفاده روی سرور اصلی، ابتدا آن را روی VPS آزمایشی اجرا کنید.


## Remote OpenVPN node (outside server)

1. Add the outside VPS in **BackPack → Add node** using SSH root credentials. The host-key fingerprint is pinned on first connection; verify it independently.
2. On that node card, choose **Install OpenVPN**. The panel installs a dedicated OpenVPN instance under `/etc/openvpn/server/openx`, a separate Agent service, and an SSH stdio bridge. Existing OpenVPN/BackPack services and their directories are not overwritten.
3. The panel manages remote users and pulls online/usage state over the existing pinned SSH connection. No public Agent management port is opened.
4. Open the selected UDP/TCP VPN port in the provider firewall/security group. The installer adds only its own host iptables rules.
5. To remove the remote VPN, delete its users first, then use **Servers → Remove outside server**. The dedicated Open-X instance is removed; packages and unrelated services remain.

Universal entry points (run as root on either server):

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-one-command/install-one-command.sh)
```

Remove only the Open-X-managed panel or remote VPN instance:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-one-command/install-one-command.sh) --uninstall
```

The installer detects the selected role. The uninstaller detects the panel host or remote VPN host and runs the matching scoped uninstaller.
