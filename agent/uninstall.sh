#!/bin/bash
set -e
systemctl disable --now openx-agent 2>/dev/null || true
rm -f /etc/systemd/system/openx-agent.service; systemctl daemon-reload
rm -rf /opt/openx-agent
echo "agent حذف شد. داده‌های /var/lib/openx-agent و توکن /etc/openx-agent دست‌نخورده ماندند."
