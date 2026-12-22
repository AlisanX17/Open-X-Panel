# Open X Panel V2

پنل فارسی مدیریت مشتریان، سرویس‌ها، سفارش‌ها، پرداخت‌ها و سرورهای VPN.

## نصب Native روی Ubuntu 22.04 / 24.04

بدون Docker: Backend، Agent و BackPack با systemd و Frontend با Nginx.

```bash
curl -fsSL https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-one-command/install.sh | sudo bash
```

راهنمای کامل: [docs/DEPLOY.md](docs/DEPLOY.md) · امنیت: [docs/SECURITY.md](docs/SECURITY.md)

## وضعیت آزمون

منطق نصب‌کننده با دستورهای شبیه‌سازی‌شده آزمون شده است (`tests/installer`). هنوز روی دو VPS واقعی با
BackPack، systemd، Nginx و Certbot واقعی اجرا نشده است.

## Remote OpenVPN node (exit server)

1. Add the exit VPS in **BackPack → Add node** using SSH root credentials. The host-key fingerprint is pinned on first connection; verify it independently.
2. On that node card, choose **Install OpenVPN**. The panel installs a dedicated OpenVPN instance under `/etc/openvpn/server/openx`, a separate Agent service, and an SSH stdio bridge. Existing OpenVPN/BackPack services and their directories are not overwritten.
3. The panel manages remote users and pulls online/usage state over the existing pinned SSH connection. No public Agent management port is opened.
4. Open the selected UDP/TCP VPN port in the provider firewall/security group. The installer adds only its own host iptables rules.
5. To remove the remote VPN, delete its users first, then use **Servers → Remove exit server**. The dedicated Open-X instance is removed; packages and unrelated services remain.

