#!/bin/bash
# نصب agent پنل روی سرور (فقط agent را نصب می‌کند؛ OpenVPN و سرویس‌های دیگر را دست نمی‌زند).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "با کاربر root اجرا کنید."; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
OVPN=/etc/openvpn/server
PANEL=/opt/Open-X-Panel-clean
[ -x "$OVPN/easy-rsa/easyrsa" ] || { echo "easy-rsa پیدا نشد: $OVPN/easy-rsa — OpenVPN با اسکریپت openvpn-install نصب نیست؟"; exit 1; }
command -v python3 >/dev/null || { echo "python3 لازم است."; exit 1; }

install -d -m 755 /opt/openx-agent
install -m 755 "$HERE/openx-agent.py" /opt/openx-agent/openx-agent.py
install -d -m 700 /etc/openx-agent
install -d -m 755 /var/lib/openx-agent /var/lib/openx-agent/run
if [ ! -s /etc/openx-agent/token ]; then
  python3 -c 'import secrets; print(secrets.token_hex(24))' > /etc/openx-agent/token
  chmod 600 /etc/openx-agent/token
fi

cat > /etc/systemd/system/openx-agent.service <<'UNIT'
[Unit]
Description=Open X Panel host agent (OpenVPN helper)
After=network.target

[Service]
ExecStart=/usr/bin/python3 /opt/openx-agent/openx-agent.py
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectHome=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/etc/openvpn/server /var/lib/openx-agent

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now openx-agent
systemctl restart openx-agent

# put the shared token into the panel's .env (value is never printed)
if [ -f "$PANEL/.env" ]; then
  TOKEN="$(cat /etc/openx-agent/token)"
  if grep -q '^AGENT_TOKEN=' "$PANEL/.env"; then
    sed -i "s|^AGENT_TOKEN=.*|AGENT_TOKEN=$TOKEN|" "$PANEL/.env"
  else
    echo "AGENT_TOKEN=$TOKEN" >> "$PANEL/.env"
  fi
  echo "توکن در $PANEL/.env ثبت شد."
fi
sleep 1
systemctl is-active openx-agent
echo "agent نصب شد. سوکت: /var/lib/openx-agent/run/agent.sock"
