# نصب و نگهداری (Native، بدون Docker)

Ubuntu 22.04 یا 24.04 و دسترسی root لازم است. دامنهٔ پنل باید به Relay اشاره کند.

## نصب

یک اسکریپت برای هر دو سرور:

```bash
curl -fsSL https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/main/install.sh | sudo bash
```

نقش را انتخاب کنید: `1` = relay (ورودی کاربران و میزبان پنل)، `2` = exit (انتهای تونل).
**اول exit را نصب کنید**، چون token آنجا ساخته می‌شود.

### exit (گزینه ۲)

می‌پرسد: IPهای Relay و Exit، BBR، حالت `reverse` یا `direct`، transport، پورت تونل و پورت‌های سرویس‌ها (مثل `8443,2096`). دامنه و HTTPS پنل روی Exit لازم نیست. در پایان **Pairing Token** چاپ می‌شود.

| حالت | جهت اتصال | Transport |
|---|---|---|
| reverse | exit به relay | tcp tcpmux stealth pck ws wsmux kcp quic udp xdi |
| direct | relay به exit | pck (پیشنهادی) · xdi · sni |

`wss` و `wssmux` گواهی اختصاصی لازم دارند و در نصب‌کننده نیستند؛ از منوی `backpack` ساخته می‌شوند.
در `xdi`/`sni` حالت direct، سرویس exit باید روی `0.0.0.0` یا `10.10.0.2` گوش دهد.
پورت‌ها TCP هستند؛ UDP forwarding را در صورت نیاز از منوی BackPack فعال کنید.

### relay (گزینه ۱)

IP هر دو سرور و توکن را می‌گیرد؛ حالت، Transport و پورت‌ها از توکن خوانده می‌شوند. سپس تونل ساخته و
**با عبور واقعی داده تا سرور exit و برگشت** آزمایش می‌شود. اگر پاسخی نیاید، نصب برگردانده می‌شود.
بعد دامنهٔ Relay، BBR، پورت HTTPS پنل، مدیر پنل و TLS.

روی Relay، TCP 80 برای اعتبارسنجی HTTP-01 و پورت HTTPS انتخاب‌شده برای پنل لازم است. در reverse پورت تونل روی Relay و در direct پورت تونل روی Exit باید باز باشد؛ پورت‌های سرویس نیز روی Relay باز شوند. انتخاب پورت HTTPS پنل جای ورودی TCP 80 را نمی‌گیرد.

## نگهداری

| کار | دستور |
|---|---|
| وضعیت | `systemctl status openx-panel openx-probe openx-tunnel` |
| لاگ | `journalctl -u openx-panel -f` |
| توکن جدید (روی exit) | `bash /opt/openx/current/install.sh token` |
| بازیابی رمز مدیر | `openx-cli reset-password <username>` |
| به‌روزرسانی / تغییر تنظیم | اجرای دوباره `install.sh` از سورس جدید |
| حذف (داده حفظ می‌شود) | `bash /opt/openx/current/uninstall.sh` |
| حذف کامل | `bash /opt/openx/current/uninstall.sh --purge` |

مسیرها: کد `/opt/openx/current`، دیتابیس `/var/lib/openx/panel`، اسرار `/etc/openx`.
اگر تنها آدرس قابل دسترس PyPI یک mirror است، `PIP_INDEX_URL` را تنظیم کنید.

## دستورهای دیگر با curl

```bash
URL=https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/main/install.sh
curl -fsSL $URL | sudo bash -s -- token        # توکن جدید روی exit
curl -fsSL $URL | sudo bash -s -- --uninstall  # حذف
```

## Rollback

هر خطا فایل‌ها، سرویس‌ها، قوانین UFW، تنظیم Nginx، تنظیم تونل و دیتابیس را به وضعیت قبل برمی‌گرداند.
بسته‌های apt و گواهی‌های صادرشده باقی می‌مانند.

## مهاجرت از نصب Docker

نصب relay، دیتابیس volume قدیمی، کلید رمزنگاری و رمزهای `/opt/open-x-panel/.env` را کپی می‌کند
و سایت Nginx قدیمی را غیرفعال می‌کند. کانتینرها و داده قدیمی حذف نمی‌شوند. پیش از مهاجرت کانتینرها را متوقف کنید.

## اجرای غیرتعاملی

هر پرسش با متغیر `OPENX_<NAME>` پاسخ داده می‌شود (مثلاً `OPENX_DOMAIN`)، همراه `OPENX_NONINTERACTIVE=1`.
توکن: `OPENX_TOKEN_FILE=/root/token`.

## BackPack

اگر BackPack از قبل روی سرور باشد، در اولین نصب Open X **خودش و تونل‌هایش حذف** و v2.0.0 جایگزین می‌شود.
تنظیمات قبلی در `/var/lib/openx/backpack-old-*` نگه داشته می‌شود. حذف فقط بعد از دانلود و بررسی موفق نسخه جدید انجام می‌شود.

نسخه v2.0.0 مستقیم از ریلیز رسمی با بررسی SHA-256 نصب می‌شود. نصب آفلاین: آرشیو و `SHA256SUMS` را در یک پوشه بگذارید و `BACKPACK_ASSETS=/path` را تنظیم کنید.
