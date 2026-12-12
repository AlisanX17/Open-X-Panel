#!/bin/bash
# فعال‌سازی رابط مدیریت OpenVPN (برای دیدن کاربران آنلاین/شمارش حجم) و ccd (برای غیرفعال‌سازی کاربر).
# OpenVPN یک‌بار restart می‌شود و اتصال‌های فعلی چند ثانیه قطع می‌شوند. از server.conf پشتیبان می‌گیرد.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "با کاربر root اجرا کنید."; exit 1; }
CONF=/etc/openvpn/server/server.conf
DIR=/etc/openvpn/server
[ -f "$CONF" ] || { echo "$CONF پیدا نشد."; exit 1; }
cp -a "$CONF" "$CONF.bak-$(date +%Y%m%d-%H%M%S)"
install -d -m 755 "$DIR/ccd"
if [ ! -s "$DIR/mgmt.pw" ]; then
  head -c 32 /dev/urandom | base64 | tr -d '/+=\n' | head -c 32 > "$DIR/mgmt.pw"
fi
chmod 600 "$DIR/mgmt.pw"
grep -q '^management ' "$CONF" || echo "management 127.0.0.1 7505 $DIR/mgmt.pw" >> "$CONF"
grep -q '^client-config-dir ' "$CONF" || echo "client-config-dir $DIR/ccd" >> "$CONF"
BAK="$(ls -t "$CONF".bak-* | head -n1)"
systemctl restart openvpn-server@server || true
sleep 3
if ! systemctl is-active --quiet openvpn-server@server; then
  echo "OpenVPN بالا نیامد؛ تنظیمات قبلی برگردانده می‌شود."
  cp -a "$BAK" "$CONF"; systemctl restart openvpn-server@server; exit 1
fi
echo "openvpn: active"
echo "انجام شد. اگر خطا دیدید: cp $CONF.bak-* $CONF && systemctl restart openvpn-server@server"
