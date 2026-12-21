#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Open X Panel + BackPack guided two-server installer.
# Run once on Iran (panel + Iran endpoint), then once on outside (Kharej endpoint).
BP_REF="v2.0.0"
BP_INSTALL_URL="https://raw.githubusercontent.com/AminMGMT/BackPack/${BP_REF}/install.sh"
PANEL_INSTALL_URL="https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-installer/install-panel.sh"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

say(){ printf '\n[Open-X] %s\n' "$*"; }
die(){ printf '\n[ERROR] %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || die "این دستور باید با root اجرا شود."
[[ -d /run/systemd/system ]] || die "systemd روی این سیستم فعال نیست."
[[ -r /etc/os-release ]] || die "تشخیص سیستم‌عامل ممکن نیست."
. /etc/os-release
[[ "$ID" == ubuntu && ( "$VERSION_ID" == "22.04" || "$VERSION_ID" == "24.04" ) ]] || die "فقط Ubuntu 22.04 و 24.04 پشتیبانی می‌شود."
command -v curl >/dev/null 2>&1 || die "curl نصب نیست."
command -v ss >/dev/null 2>&1 || die "iproute2 نصب نیست."
command -v openssl >/dev/null 2>&1 || die "openssl نصب نیست."

RAM_MB="$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)"
FREE_MB="$(df -Pm / | awk 'NR==2 {print $4}')"
say "سیستم: $PRETTY_NAME | RAM: ${RAM_MB}MB | فضای آزاد: ${FREE_MB}MB"
if (( RAM_MB < 1200 )); then
  say "هشدار: RAM کمتر از 1.2GB است؛ ساخت پنل Docker ممکن است به حافظه بیشتری نیاز داشته باشد."
fi
(( FREE_MB >= 3000 )) || die "حداقل 3GB فضای آزاد لازم است."

printf '\nنقش این سرور را انتخاب کن:\n'
printf '1) ایران — نصب پنل Open-X و ساخت سمت ایران تونل\n'
printf '2) خارج — نصب BackPack و اعمال لینک سمت ایران\n'
read -r -p "انتخاب [1/2]: " ROLE

install_backpack(){
  if command -v backpack >/dev/null 2>&1; then
    VERSION="$(backpack version --json 2>/dev/null || backpack version 2>/dev/null || true)"
    if grep -q "$BP_REF" <<<"$VERSION"; then
      say "BackPack $BP_REF از قبل نصب است."
      return
    fi
    die "نسخه دیگری از BackPack نصب است. برای جلوگیری از تغییر تونل‌های موجود، نصب متوقف شد: $VERSION"
  fi
  say "دریافت نصب‌کننده رسمی BackPack $BP_REF"
  curl -fsSL "$BP_INSTALL_URL" -o "$TMP_DIR/backpack-install.sh"
  [[ -s "$TMP_DIR/backpack-install.sh" ]] || die "دریافت نصب‌کننده BackPack ناموفق بود."
  bash "$TMP_DIR/backpack-install.sh" </dev/null
  command -v backpack >/dev/null 2>&1 || die "نصب BackPack کامل نشد."
  VERSION="$(backpack version --json 2>/dev/null || backpack version 2>/dev/null || true)"
  grep -q "$BP_REF" <<<"$VERSION" || die "نسخه نصب‌شده با $BP_REF مطابقت ندارد: $VERSION"
  say "BackPack $BP_REF با موفقیت نصب شد."
}

case "$ROLE" in
  1)
    if command -v nginx >/dev/null 2>&1; then
      if nginx -T 2>/dev/null | awk '/^[[:space:]]*stream[[:space:]]*\\{/ {inside=1} inside && /listen[[:space:]]+443([[:space:];]|$)/ {found=1} END {exit !found}'; then
        die "Nginx روی پورت 443 در بخش stream سرویس دارد. نصب‌کننده فعلی SSL وب را روی همین پورت تنظیم می‌کند؛ برای جلوگیری از قطع سرویس‌های فعلی، نصب پنل روی این سرور متوقف شد. ابتدا باید روش دامنه/SSL سازگار با Stream انتخاب شود."
      fi
    fi
    say "مرحله 1/3: نصب پنل Open-X"
    [[ ! -e /opt/open-x-panel ]] || die "/opt/open-x-panel از قبل وجود دارد؛ نصب پنل برای جلوگیری از بازنویسی متوقف شد."
    [[ ! -e /etc/nginx/sites-available/open-x-panel ]] || die "تنظیم Nginx مربوط به Open-X از قبل وجود دارد."
    curl -fsSL "$PANEL_INSTALL_URL" -o "$TMP_DIR/install-panel.sh"
    [[ -s "$TMP_DIR/install-panel.sh" ]] || die "دریافت نصب‌کننده پنل ناموفق بود."
    bash "$TMP_DIR/install-panel.sh"

    say "مرحله 2/3: نصب BackPack سمت ایران"
    install_backpack

    cat <<'INFO'

پنل Open-X نصب شد. اکنون منوی BackPack باز می‌شود.
در منو این مسیر را انتخاب کن:
  1) Setup Iran
  Reverse
  سپس یک Transport مشترک (برای شروع TCP) انتخاب کن.

پورت تونل باید روی سرور خارج آزاد باشد. پورت‌های مقصد را فقط
برای سرویس‌هایی وارد کن که واقعاً روی سرور ایران گوش می‌دهند.
در پایان Setup Link را کپی کن؛ این لینک برای سرور خارج لازم است.

INFO
    exec backpack
    ;;
  2)
    say "مرحله 1/2: نصب BackPack سمت خارج"
    install_backpack
    printf '\nلینک کامل backpack:// که از سرور ایران گرفتی وارد کن.\n'
    read -r -p "Setup Link: " LINK
    [[ "$LINK" == backpack://* ]] || die "لینک معتبر نیست؛ باید با backpack:// شروع شود."
    say "مرحله 2/2: اعمال تنظیمات سمت خارج"
    backpack link apply "$LINK"
    say "درخواست اعمال تنظیمات اجرا شد. وضعیت تونل را با دستور زیر بررسی کن:"
    printf '  backpack tunnel list\n'
    ;;
  *)
    die "انتخاب نامعتبر است؛ فقط 1 یا 2."
    ;;
esac
